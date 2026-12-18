"""Read ADES XML or PSV in memory.

    doc = ades.read(source)          # str, bytes or a path
    for record in doc.records():
        record.type                  # "optical", "offset", "occultation", "radar"
        record.fields["obsTime"]     # field values, as strings
        record.context.get("observatory", "mpcCode")
        record.source                # where it is in the file: "line 12"

PSV is converted into the same XML tree that psvtoxml writes, so both
formats are read the same way.  The reader checks only what it needs to
build that tree; whether the observations are valid ADES is left to
validation.
"""

from __future__ import annotations

import io
import os
import types
from dataclasses import dataclass
from typing import Dict, Iterator, List, Optional, Union

from lxml import etree

from ades.errors import AdesError

__all__ = ["read", "AdesDocument", "Record", "ObsContext", "Source", "RECORD_TYPES"]

#: The observation record types ADES defines.
RECORD_TYPES = ("optical", "offset", "occultation", "radar")

# Children of <ades> that are not observation records: obsBlock holds
# records, and the stand-alone residuals refer to records elsewhere.
_NOT_RECORDS = ("obsBlock", "opticalResidual", "radarResidual")

_FORMATS = ("xml", "psv")

_BOMS = (
    (b"\xef\xbb\xbf", "utf-8"),
    (b"\xff\xfe", "utf-16"),
    (b"\xfe\xff", "utf-16"),
)


@dataclass(frozen=True)
class Source:
    """Where something is in the file that was read.

    line is the 1-based line of the file; record is the 1-based position
    of the observation record in the file, or None for anything that is
    not part of one.
    """

    format: str
    line: Optional[int]
    record: Optional[int] = None

    def __str__(self) -> str:
        line = "line {}".format(self.line) if self.line is not None else "unknown line"
        if self.format == "xml" and self.record is not None:
            return "record {}, {}".format(self.record, line)
        return line


class ObsContext:
    """The obsContext of an obsBlock: observatory, submitter, telescope...

    Each section (observatory, observers, ...) holds fields (mpcCode,
    name, ...), and some hold the same field more than once, such as the
    names of the observers.
    """

    def __init__(self, element, source: Source):
        self.element = element
        self.source = source

    def sections(self) -> List[str]:
        """The sections present, in file order."""
        return [child.tag for child in self.element if isinstance(child.tag, str)]

    def get(self, section: str, field: Optional[str] = None) -> Optional[str]:
        """The text of the first field of a section, or None if absent.

        With no field, the text of the section itself (fundingSource is a
        section with text and no fields).
        """
        values = self.get_all(section, field)
        return values[0] if values else None

    def get_all(self, section: str, field: Optional[str] = None) -> List[str]:
        """The texts of every such field, in file order: get_all("observers", "name")."""
        values = []
        for part in self.element.iterchildren(section):
            if field is None:
                values.append(part.text or "")
            else:
                values.extend(child.text or "" for child in part.iterchildren(field))
        return values

    def __repr__(self) -> str:
        return "<ObsContext {} at {}>".format(self.sections(), self.source)


class Record:
    """One observation record, of a type in RECORD_TYPES.

    A record of an unknown type is still returned, with its tag as its
    type, so that nothing in the file is skipped; validation rejects it.

    fields maps each field name to its value as written, a string: the
    reader converts nothing.  A field written twice keeps its first
    value (validation rejects the file).  A field holding other elements,
    which ADES allows only in localUse, is not in fields: use element.
    """

    __slots__ = ("type", "fields", "context", "source", "element")

    def __init__(self, element, context: Optional[ObsContext], source: Source):
        self.element = element
        self.type = element.tag
        self.context = context
        self.source = source
        fields: Dict[str, str] = {}
        for child in element:
            if not isinstance(child.tag, str) or len(child):
                continue  # a comment, or a field holding other elements
            fields.setdefault(child.tag, child.text or "")
        self.fields = types.MappingProxyType(fields)

    def get(self, name: str, default: Optional[str] = None) -> Optional[str]:
        """The value of a field, or default if the record does not have it."""
        return self.fields.get(name, default)

    def __getitem__(self, name: str) -> str:
        return self.fields[name]

    def __contains__(self, name: str) -> bool:
        return name in self.fields

    def __repr__(self) -> str:
        return "<Record {} at {}>".format(self.type, self.source)


class AdesDocument:
    """An ADES document read into memory.

    tree is the lxml ElementTree, the same one psvtoxml would write for a
    PSV file.  format is "xml" or "psv", and version the version the file
    declares.
    """

    def __init__(self, tree, format: str, source_lines: Optional[dict] = None):
        self.tree = tree
        self.format = format
        self.version: Optional[str] = tree.getroot().get("version")
        # PSV: element -> PSV line.  XML uses each element's sourceline.
        self._source_lines = source_lines
        self._record_numbers: Optional[dict] = None

    def _record_elements(self) -> Iterator:
        root = self.tree.getroot()
        for child in root:
            if not isinstance(child.tag, str):
                continue
            if child.tag == "obsBlock":
                for data in child.iterchildren("obsData"):
                    for element in data:
                        if isinstance(element.tag, str):
                            yield element, child
            elif child.tag not in _NOT_RECORDS:
                yield child, None

    def _line(self, element) -> Optional[int]:
        if self._source_lines is not None:
            return self._source_lines.get(element)
        return element.sourceline

    def _record_number(self, element) -> Optional[int]:
        if self._record_numbers is None:
            self._record_numbers = {
                record: number
                for number, (record, _) in enumerate(self._record_elements(), 1)
            }
        while element is not None:
            if element in self._record_numbers:
                return self._record_numbers[element]
            element = element.getparent()
        return None

    def source_of(self, element) -> Source:
        """Where an element of tree came from in the file that was read."""
        return Source(self.format, self._line(element), self._record_number(element))

    def records(self) -> Iterator[Record]:
        """Every observation record, in file order."""
        contexts = {}
        for number, (element, block) in enumerate(self._record_elements(), 1):
            context = None
            if block is not None:
                if block not in contexts:
                    contexts[block] = self._context(block)
                context = contexts[block]
            yield Record(element, context, Source(self.format, self._line(element), number))

    def contexts(self) -> Iterator[ObsContext]:
        """The obsContext of each obsBlock, in file order."""
        for block in self.tree.getroot().iterchildren("obsBlock"):
            context = self._context(block)
            if context is not None:
                yield context

    def _context(self, block) -> Optional[ObsContext]:
        element = block.find("obsContext")
        if element is None:
            return None
        return ObsContext(element, Source(self.format, self._line(element)))

    def __repr__(self) -> str:
        return "<AdesDocument {} version={!r}>".format(self.format, self.version)


def read(
    source: Union[str, bytes, os.PathLike],
    *,
    format: Optional[str] = None,
    encoding: Optional[str] = None,
) -> AdesDocument:
    """Read an ADES document from memory or from a file.

    source: the document as str or bytes, or the path of a file as an
        os.PathLike such as pathlib.Path.  A str is always the document
        itself, never a file name.
    format: "xml" or "psv"; None detects it: XML if the first character
        that is not blank is "<", otherwise PSV.
    encoding: of bytes and files.  None means UTF-8, with or without a
        byte-order mark; an XML file may also declare its own encoding.

    XML is parsed without loading DTDs, expanding entities or using the
    network, and a document with a DOCTYPE is refused: ADES has no use
    for one.

    Raises AdesError, with the line where possible, when no ADES tree can
    be built from source.  Whether the tree is valid ADES is left to
    validation.
    """
    if format is not None and format not in _FORMATS:
        raise ValueError("format must be one of {}, not {!r}".format(_FORMATS, format))

    if isinstance(source, os.PathLike):
        with open(source, "rb") as f:
            source = f.read()
    elif not isinstance(source, (str, bytes)):
        raise TypeError(
            "source must be str, bytes or os.PathLike, not " + type(source).__name__
        )

    if _is_blank(source, encoding):
        raise AdesError("the document is empty")
    if format is None:
        format = _detect_format(source, encoding)
    if format == "xml":
        return _read_xml(source, encoding)
    return _read_psv(source, encoding)


def _is_blank(source: Union[str, bytes], encoding: Optional[str]) -> bool:
    if isinstance(source, bytes):
        if source.strip(b" \t\r\n"):
            # a UTF-16 document without a byte-order mark would need decoding
            source = _decode(source, encoding, errors="replace")
        else:
            return True
    return not source.lstrip("\ufeff \t\r\n")


def _detect_format(source: Union[str, bytes], encoding: Optional[str]) -> str:
    head = source[:4096]
    if isinstance(head, bytes):
        head = _decode(head, encoding, errors="replace")
    return "xml" if head.lstrip("\ufeff \t\r\n").startswith("<") else "psv"


def _decode(data: bytes, encoding: Optional[str], errors: str = "strict") -> str:
    if encoding is None:
        encoding = "utf-8"
        for bom, bom_encoding in _BOMS:
            if data.startswith(bom):
                encoding = bom_encoding
                break
    text = data.decode(encoding, errors)
    return text[1:] if text.startswith("\ufeff") else text


def _read_psv(source: Union[str, bytes], encoding: Optional[str]) -> AdesDocument:
    if isinstance(source, bytes):
        try:
            text = _decode(source, encoding)
        except UnicodeDecodeError as e:
            raise AdesError(
                "cannot decode PSV as {}: {}".format(encoding or "UTF-8", e.reason),
                line=source[: e.start].count(b"\n") + 1,
            ) from None
    else:
        text = source[1:] if source.startswith("\ufeff") else source

    # imported here, not at the top: `import ades` imports this module, and
    # `python -m ades.psvtoxml` warns if ades.psvtoxml is already imported
    from ades.psvtoxml import PSVParser

    source_lines: dict = {}
    parser = PSVParser(sourceMap=source_lines)
    # read lines the way psvtoxml does, from a file opened in text mode
    try:
        for line in io.StringIO(text, newline=None):
            parser.feed(line[:-1] if line.endswith("\n") else line)
        tree = parser.finish()
    except AdesError as e:
        if isinstance(source, str) and _looks_like_a_file_name(source):
            e.message += "; to read a file, pass a path such as pathlib.Path({!r})".format(
                source
            )
            e.args = (e.message,)
        raise
    return AdesDocument(tree, "psv", source_lines)


def _looks_like_a_file_name(text: str) -> bool:
    return "\n" not in text and len(text) < 4096 and os.path.isfile(text)


def _read_xml(source: Union[str, bytes], encoding: Optional[str]) -> AdesDocument:
    if isinstance(source, str):
        data = source.encode("utf-8")
        encoding = "utf-8"
    else:
        data = source
    parser = etree.XMLParser(
        encoding=encoding,
        resolve_entities=False,
        load_dtd=False,
        no_network=True,
        huge_tree=False,
        remove_comments=False,
    )
    try:
        root = etree.fromstring(data, parser)
    except etree.XMLSyntaxError as e:
        raise AdesError("XML is not well-formed: " + e.msg, line=e.lineno or None) from None

    tree = root.getroottree()
    if tree.docinfo.doctype or tree.docinfo.internalDTD is not None:
        raise AdesError("XML with a DOCTYPE is not accepted: ADES does not use one",
                        line=_line_of(data, b"<!DOCTYPE"))
    if root.tag != "ades":
        raise AdesError("the root element is <{}>, not <ades>".format(root.tag),
                        line=root.sourceline)
    return AdesDocument(tree, "xml")


def _line_of(data: bytes, text: bytes) -> Optional[int]:
    position = data.find(text)
    return data[:position].count(b"\n") + 1 if position >= 0 else None
