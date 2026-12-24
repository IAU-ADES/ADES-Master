"""Read ADES XML or PSV in memory: doc = ades.read(source).

read() converts PSV into the same XML tree that psvtoxml writes, so it
reads both formats in the same way.  It does not check that the
observations are valid ADES.  See doc/python-api.md.
"""

from __future__ import annotations

import codecs
import datetime
import decimal
import io
import math
import os
import re
import types
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, Dict, Iterator, List, NamedTuple, Optional, Tuple, Union

from lxml import etree

from ades._time import parse_time
from ades._xmltext import has_fields, own_text
from ades.errors import AdesError
from ades.fields import DESIGNATION_FIELDS, POSITION_FIELDS
from ades.psvwriter import PSVWriter

__all__ = ["read", "AdesDocument", "Record", "ObsContext", "Source", "ObjectId", "RECORD_TYPES"]

# The record types in adesmaster.xml (a test checks that they agree)
RECORD_TYPES = ("optical", "offset", "occultation", "radar")
RESIDUAL_TYPES = ("opticalResidual", "radarResidual")

# UTF-32 first: its little-endian mark starts with the UTF-16 mark
_BOMS = (
    (codecs.BOM_UTF32_LE, "utf-32"),
    (codecs.BOM_UTF32_BE, "utf-32"),
    (codecs.BOM_UTF16_LE, "utf-16"),
    (codecs.BOM_UTF16_BE, "utf-16"),
)


@dataclass(frozen=True)
class Source:
    """Where something is in the file that was read.

    line: its line in the file.
    record: the position of its record in the file (1 is the first), or None.
    header_line: for a PSV record, the line of its keyword header.
    """

    format: str
    line: Optional[int]
    record: Optional[int] = None
    header_line: Optional[int] = None

    def __str__(self) -> str:
        line = "line {}".format(self.line) if self.line is not None else "unknown line"
        if self.format == "xml" and self.record is not None:
            return "record {}, {}".format(self.record, line)
        return line


class ObjectId(NamedTuple):
    """A designation, and the name of its field (permID, provID or artSat)."""

    field: str
    value: str


class ObsContext:
    """The obsContext of an obsBlock.

    Its sections (observatory, observers, ...) hold fields (mpcCode,
    name, ...), sometimes the same field more than once.
    """

    def __init__(self, element, source: Source):
        self.element = element
        self.source = source

    def sections(self) -> List[str]:
        """The sections present, in file order."""
        return [child.tag for child in self.element.iterchildren("*")]

    def get(self, section: str, field: Optional[str] = None) -> Optional[str]:
        """The first value that get_all() finds, or None."""
        return next(iter(self.get_all(section, field)), None)

    def get_all(self, section: str, field: Optional[str] = None) -> List[str]:
        """Every value of a field, in file order: get_all("observers", "name").
        Without field, the text of the section itself (fundingSource)."""
        path = section if field is None else section + "/" + field
        return [own_text(element) for element in self.element.iterfind(path)]

    def __repr__(self) -> str:
        return "<ObsContext {} at {}>".format(self.sections(), self.source)


def _decimal(text: str) -> decimal.Decimal:
    if not re.fullmatch(r"[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?", text, re.ASCII):
        raise ValueError("not a number")
    try:
        return decimal.Decimal(text)
    except decimal.InvalidOperation:
        raise ValueError("a number with too large an exponent") from None


def _float(text: str) -> float:
    exact, value = _decimal(text), float(text)
    if math.isinf(value):
        raise ValueError("too large for a float")
    if value == 0 and exact != 0:
        raise ValueError("too small for a float: it would read as zero")
    return value


def _int(text: str) -> int:
    if not re.fullmatch(r"[+-]?\d+", text, re.ASCII):
        raise ValueError("not an integer")
    return int(text)  # ValueError if it has more digits than Python allows


class Record:
    """One observation record, or one stand-alone residual.

    type: the name of its element, for example "optical".
    fields: each field name and its value, a string as written.  A field
        that holds other elements (localUse) is not here: use element.  If
        an XML record has a field twice, this is the first value.
    context: its ObsContext, or None.
    source: its Source.
    element: its lxml element.  A change to it does not change fields.

    No method here checks that the record is valid ADES: validation does.
    The get_ methods below return None for a field that is absent or
    empty.  They raise AdesError, with the line, for a value they cannot
    convert.
    """

    __slots__ = ("type", "fields", "context", "source", "element")

    def __init__(self, element, context: Optional[ObsContext], source: Source):
        self.element = element
        self.type = element.tag
        self.context = context
        self.source = source
        fields: Dict[str, str] = {}
        for child in element.iterchildren("*"):
            if not has_fields(child):
                fields.setdefault(child.tag, own_text(child))
        self.fields = types.MappingProxyType(fields)

    def get(self, name: str, default: Optional[str] = None) -> Optional[str]:
        """The value of a field, or default if the record does not have it."""
        return self.fields.get(name, default)

    def __getitem__(self, name: str) -> str:
        return self.fields[name]

    def __contains__(self, name: str) -> bool:
        return name in self.fields

    def _value(self, name: str) -> Optional[str]:
        return self.fields.get(name, "").strip() or None

    def designation(self) -> Optional[ObjectId]:
        """The designation of the object: the first of permID, provID and
        artSat that the record has, or None.

        An unidentified tracklet has only a trkSub.  That is unique only
        inside one submission, so designation() does not return it.
        """
        for name in DESIGNATION_FIELDS:
            value = self._value(name)
            if value is not None:
                return ObjectId(name, value)
        return None

    def _position(self):
        for kind, pair in POSITION_FIELDS.get(self.type, ()):
            if all(self._value(name) is not None for name in pair):
                return kind, pair
        return None, None

    def position_kind(self) -> Optional[str]:
        """"absolute" (ra, dec), "offset" (deltaRA, deltaDec or dist, pa), or None."""
        return self._position()[0]

    def position_fields(self) -> Optional[Tuple[str, str]]:
        """The two fields that give the measured position: ("ra", "dec"),
        ("deltaRA", "deltaDec") or ("dist", "pa").  None for a radar record,
        or if one of the two is missing."""
        return self._position()[1]

    def _convert(self, name: str, convert):
        value = self._value(name)
        if value is None:
            return None
        try:
            return convert(value)
        except ValueError as e:
            where = "record {}".format(self.source.record) if self.source.record else self.type
            raise AdesError("{} of {}: {!r} is {}".format(name, where, value, e),
                            line=self.source.line) from None

    def get_float(self, name: str) -> Optional[float]:
        """A field as a finite float.  get_decimal() keeps every digit."""
        return self._convert(name, _float)

    def get_decimal(self, name: str) -> Optional[decimal.Decimal]:
        """A field as a Decimal, with every written digit."""
        return self._convert(name, _decimal)

    def get_int(self, name: str) -> Optional[int]:
        """A field as an int."""
        return self._convert(name, _int)

    def get_time(self, name: str = "obsTime") -> Optional[datetime.datetime]:
        """A time as a UTC datetime.  A datetime cannot hold a leap second,
        or a fraction finer than a microsecond: these raise AdesError."""
        return self._convert(name, parse_time)

    def obs80_lines(self, low_precision: bool = False) -> List[str]:
        """The one or two obs80 lines of this record.  See AdesDocument.to_obs80()."""
        from ades.obs80writer import Obs80Writer

        writer = Obs80Writer(strict=True, low_precision=low_precision)
        return _written(writer, writer.writeRecord, self.element, "obs80",
                        lambda _: self.source.line)

    def __repr__(self) -> str:
        return "<Record {} at {}>".format(self.type, self.source)


def _written(writer, write, element, format: str, line_of) -> List[str]:
    """The lines that write(element, emit) emits.  An error becomes an
    AdesError with the line of the element that caused it."""
    lines: List[str] = []
    try:
        write(element, lines.append)
    except RuntimeError as e:
        raise AdesError("cannot write {}: {}".format(format, e),
                        line=line_of(writer.element)) from e
    return lines


class AdesDocument:
    """An ADES document read into memory.

    tree: the lxml ElementTree.  For PSV, the one psvtoxml writes.
    format: "xml" or "psv".
    version: the version that the file declares.

    To change a document, change its tree with lxml, then call updated().
    """

    def __init__(self, tree, format: str, sources: Optional[dict] = None):
        self.tree = tree
        self.format = format
        self.version: Optional[str] = tree.getroot().get("version")
        # from PSVParser: element -> (line, header line).  None for XML
        self._sources = sources
        self._record_numbers: Optional[dict] = None

    def _record_elements(self) -> Iterator[Tuple[object, object]]:
        """(record, its obsBlock or None) for each observation record"""
        for child in self.tree.getroot().iterchildren("*"):
            if child.tag == "obsBlock":
                for element in child.iterfind("obsData/*"):
                    yield element, child
            elif child.tag not in RESIDUAL_TYPES:
                yield child, None

    def _lines(self, element) -> Tuple[Optional[int], Optional[int]]:
        """(line, header line) of element, or of its nearest ancestor that has them"""
        while element is not None:
            if self._sources is None:
                if element.sourceline is not None:
                    return element.sourceline, None
            elif element in self._sources:
                return self._sources[element]
            element = element.getparent()
        return None, None

    def source_of(self, element) -> Source:
        """Where an element of tree came from in the file that was read."""
        if self._record_numbers is None:
            self._record_numbers = {
                record: n for n, (record, _) in enumerate(self._record_elements(), 1)}
        line, header_line = self._lines(element)
        while element is not None and element not in self._record_numbers:
            element = element.getparent()
        return Source(self.format, line, self._record_numbers.get(element), header_line)

    def records(self) -> Iterator[Record]:
        """Every observation record, in file order."""
        block = context = None
        for number, (element, parent) in enumerate(self._record_elements(), 1):
            if parent is not block:
                block, context = parent, self._context(parent)
            line, header_line = self._lines(element)
            yield Record(element, context, Source(self.format, line, number, header_line))

    def residuals(self) -> Iterator[Record]:
        """Every stand-alone residual, in file order.  These are not
        observations, so records() leaves them out."""
        for element in self.tree.getroot().iterchildren(*RESIDUAL_TYPES):
            yield Record(element, None, Source(self.format, self._lines(element)[0]))

    def contexts(self) -> Iterator[ObsContext]:
        """The obsContext of each obsBlock, in file order."""
        for block in self.tree.getroot().iterchildren("obsBlock"):
            context = self._context(block)
            if context is not None:
                yield context

    def _context(self, block) -> Optional[ObsContext]:
        element = block.find("obsContext") if block is not None else None
        if element is None:
            return None
        return ObsContext(element, Source(self.format, self._lines(element)[0]))

    def updated(self) -> AdesDocument:
        """A new document for the tree as it is now, after changes to it.

        Its version and record numbers match the changed tree.  An element
        added to the tree has the line of the nearest element above it that
        was read.
        """
        return AdesDocument(self.tree, self.format, self._sources)

    def to_xml(self) -> str:
        """The document as ADES XML text, as psvtoxml writes it.  Encode it as UTF-8."""
        return etree.tostring(self.tree, pretty_print=True, xml_declaration=True,
                              encoding="UTF-8").decode("utf-8")

    def to_psv(self) -> str:
        """The document as ADES PSV text, in the layout of xmltopsv.

        It leaves out XML comments.  It raises AdesError, with the line,
        for anything else that PSV cannot hold: see PSVWriter.
        """
        writer = PSVWriter(strict=True)
        return self._text(writer, "PSV")

    def _text(self, writer, format: str) -> str:
        lines = _written(writer, writer.write, self.tree.getroot(), format,
                         lambda element: self._lines(element)[0])
        return "".join(line + "\n" for line in lines)

    def to_obs80(self, header: bool = True, low_precision: bool = False) -> str:
        """The document as MPC 80-column lines, as xmltompc80col writes them.

        obs80 has no column for many ADES fields: it leaves these out.  It
        raises AdesError, with the line, for a record that obs80 cannot
        hold.  header=False is xmltompc80col --noHeader, and
        low_precision=True is --lowPrec.
        """
        # imported here: python -m ades.packUtil warns if it is already imported
        from ades.obs80writer import Obs80Writer

        writer = Obs80Writer(strict=True, header=header, low_precision=low_precision)
        return self._text(writer, "obs80")

    def __repr__(self) -> str:
        return "<AdesDocument {} version={!r}>".format(self.format, self.version)


def read(
    source: Union[str, bytes, os.PathLike, BinaryIO],
    *,
    format: Optional[str] = None,
    encoding: Optional[str] = None,
) -> AdesDocument:
    """Read an ADES document from memory or from a file.

    source: the document as str or bytes, a path such as pathlib.Path, or
        a file object opened in binary mode.  A str is always the document
        itself, never a file name.
    format: "xml" or "psv".  With None, the first character decides: "<"
        means XML and "#" means PSV.
    encoding: the encoding of bytes and files.  With None, it is UTF-8,
        what the byte-order mark says, or what an XML file declares.

    Raises AdesError, with the line where possible, if it cannot read the
    document without losing part of it.  It also refuses XML with a
    DOCTYPE.  It does not check that the document is valid ADES.
    """
    if format not in (None, "xml", "psv"):
        raise ValueError("format must be 'xml' or 'psv', not {!r}".format(format))
    if isinstance(source, os.PathLike):
        source = Path(source).read_bytes()
    elif hasattr(source, "read"):
        source = source.read()
        if isinstance(source, str):
            raise TypeError("source is a text file object; open the file in binary mode ('rb')")
    if not isinstance(source, (str, bytes)):
        raise TypeError("source must be str, bytes, os.PathLike or a binary file object, not "
                        + type(source).__name__)

    codec = encoding or "utf-8"
    if isinstance(source, str):
        text = source
    else:
        if encoding is None:
            codec = next((name for bom, name in _BOMS if source.startswith(bom)), codec)
        text = source.decode(codec, errors="replace")
    start = text.lstrip(" \t\r\n\ufeff")[:1]
    if not start:
        raise AdesError("the document is empty")
    if format is None:
        format = {"<": "xml", "#": "psv"}.get(start)
    if format is None:
        message = ("cannot tell whether the document is XML or PSV: it starts with {!r}, "
                   "not '<' or '#'; pass format, or encoding if it is not UTF-8").format(start)
        if "\n" not in text.strip():
            message += "; to read a file, pass a path such as pathlib.Path(...)"
        raise AdesError(message)

    if isinstance(source, bytes) and (format == "psv" or encoding is not None):
        try:
            text = source.decode(codec)
        except UnicodeDecodeError as e:
            raise AdesError("cannot decode {} as {}: {}".format(format.upper(), codec, e.reason),
                            line=_line_after(source[:e.start].decode(codec, "replace"))) from None
        source = text
    if format == "psv":
        return _read_psv(text.lstrip("\ufeff"))
    return _read_xml(source, text)


def _line_after(text: str) -> int:
    """The line number of the character that follows text"""
    return len(re.findall(r"\r\n?|\n", text)) + 1


def _read_psv(text: str) -> AdesDocument:
    # imported here: python -m ades.psvtoxml warns if it is already imported
    from ades.psvtoxml import FIRST_DATA_STATE, FIRST_OBSDATA_STATE, PSVParser

    sources: dict = {}
    parser = PSVParser(sources)
    for line in io.StringIO(text, newline=None):  # lines as psvtoxml reads them
        parser.feed(line.rstrip("\n"))
    if parser.state in (FIRST_DATA_STATE, FIRST_OBSDATA_STATE):
        raise AdesError("keyword header has no data rows", line=parser.headerLine)
    return AdesDocument(parser.finish(), "psv", sources)


def _read_xml(source: Union[str, bytes], text: str) -> AdesDocument:
    """source: a str that is decoded, or bytes in the encoding that the XML
    declares.  text: the same document, to find the line of a DOCTYPE"""
    encoding = None
    if isinstance(source, str):
        source, encoding = source.lstrip("\ufeff").encode("utf-8"), "utf-8"
    parser = etree.XMLParser(encoding=encoding, resolve_entities=False, load_dtd=False,
                             no_network=True, huge_tree=False)
    try:
        root = etree.fromstring(source, parser)
    except etree.XMLSyntaxError as e:
        raise AdesError("XML is not well-formed: " + e.msg, line=e.lineno or None) from None
    tree = root.getroottree()
    if tree.docinfo.doctype or tree.docinfo.internalDTD is not None:
        raise AdesError("XML with a DOCTYPE is not accepted: ADES does not use one",
                        line=_line_after(text.partition("<!DOCTYPE")[0]))
    if root.tag != "ades":
        raise AdesError("the root element is <{}>, not <ades>".format(root.tag),
                        line=root.sourceline)
    return AdesDocument(tree, "xml")
