"""Read ADES XML or PSV in memory.

    doc = ades.read(source)          # str, bytes or a path
    for record in doc.records():
        record.type                  # "optical", "offset", "occultation", "radar"
        record.fields["obsTime"]     # field values, as strings
        record.context.get("observatory", "mpcCode")
        record.source                # where it is in the file: "line 12"

PSV is converted into the same XML tree that psvtoxml writes, so both
formats are read the same way.  The reader checks only what it needs to
build that tree without losing anything the file says; whether the
observations are valid ADES is left to validation.  See doc/python-api.md.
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
from typing import BinaryIO, Dict, Iterator, List, NamedTuple, Optional, Tuple, Union

from lxml import etree

from ades._xmltext import has_fields, own_text
from ades.errors import AdesError

__all__ = ["read", "AdesDocument", "Record", "ObsContext", "Source", "ObjectId", "RECORD_TYPES"]

#: The observation record types ADES defines: the children of obsData in
#: adesmaster.xml (a test checks that they agree).
RECORD_TYPES = ("optical", "offset", "occultation", "radar")

_FORMATS = ("xml", "psv")

# UTF-32 first: its little-endian mark starts with UTF-16's
_BOMS = (
    (codecs.BOM_UTF32_LE, "utf-32"),
    (codecs.BOM_UTF32_BE, "utf-32"),
    (codecs.BOM_UTF8, "utf-8-sig"),
    (codecs.BOM_UTF16_LE, "utf-16"),
    (codecs.BOM_UTF16_BE, "utf-16"),
)

_BLANK = " \t\r\n\ufeff"


def _finite_float(text: str) -> float:
    value = float(text)  # every text _NUMBER matches; nan and inf do not
    if math.isinf(value):
        raise ValueError("too large for a float")
    if value == 0 and _decimal(text) != 0:
        raise ValueError("too small for a float: it would read as zero")
    return value


def _decimal(text: str) -> decimal.Decimal:
    try:
        return decimal.Decimal(text)
    except decimal.InvalidOperation:  # an exponent beyond what Decimal holds
        raise ValueError("a number with too large an exponent") from None


def _ades_tables():
    from ades import adesutility

    allowed = adesutility.getAdesTables()[0]
    records = set(allowed["obsData"])
    # children of <ades> other than obsBlock and the observation records:
    # the stand-alone residuals
    residuals = tuple(t for t in allowed["ades"] if t != "obsBlock" and t not in records)
    return records, residuals


@dataclass(frozen=True)
class Source:
    """Where something is in the file that was read.

    line is the 1-based line of the file.  record is the 1-based position
    of the observation record in the file, or None for anything that is
    not part of one.  header_line, for a PSV record, is the line of the
    keyword header naming its fields.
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
    """An identifier in a record, and the field it is in (permID, provID, artSat, trkSub)."""

    field: str
    value: str


# ASCII digits only: \d would also match other scripts' digits
_NUMBER = re.compile(r"^[+-]?([0-9]+\.?[0-9]*|\.[0-9]+)([eE][+-]?[0-9]+)?$")
_INTEGER = re.compile(r"^[+-]?[0-9]+$")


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
                values.append(own_text(part))
            else:
                values.extend(own_text(child) for child in part.iterchildren(field))
        return values

    def __repr__(self) -> str:
        return "<ObsContext {} at {}>".format(self.sections(), self.source)


class Record:
    """One observation record, or one stand-alone residual.

    type is the record's element name: one of RECORD_TYPES for an
    observation.  A record of an unknown type is still returned, with its
    tag as its type, so that nothing in the file is skipped; validation
    rejects it.

    fields maps each field name to its value as written, a string: the
    reader converts nothing.  If an XML record has a field twice, fields
    holds the first and element holds both (validation rejects the file);
    a PSV header naming a field twice is refused by read().  A field
    holding other elements, which ADES allows only in localUse, is not in
    fields: use element.

    A Record is a snapshot taken when it is created: changing element
    does not change fields.

    designation(), position_kind() and position_fields() say
    what a record observed and how, from the rules of adesmaster.xml.
    get_float(), get_int(), get_decimal() and get_time() convert a value on
    request.  None of them checks that the record is valid ADES: that is
    validation's job.
    """

    __slots__ = ("type", "fields", "context", "source", "element")

    def __init__(self, element, context: Optional[ObsContext], source: Source):
        self.element = element
        self.type = element.tag
        self.context = context
        self.source = source
        fields: Dict[str, str] = {}
        for child in element:
            if not isinstance(child.tag, str) or has_fields(child):
                continue  # a comment, or a field holding other elements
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
        value = self.fields.get(name)
        if value is None or value.strip() == "":
            return None
        return value.strip()

    # ------------------------------------------------------------------
    # what the record observed, and how

    def designation(self) -> Optional[ObjectId]:
        """The designation of the object observed, and the field it is in.

        permID, then provID, then artSat (adesmaster.xml's MPCID group), or
        None.  A designation names the same object in any file.

        An unidentified tracklet has none: its trkSub, record.get("trkSub"),
        is chosen by the observer and unique only within its submission, so
        it is no key across files.  designation() does not check that the
        record has what its type requires: a radar record needs one, an
        optical record a designation or a trkSub.
        """
        from ades.fields import DESIGNATION_FIELDS

        for name in DESIGNATION_FIELDS:
            value = self._value(name)
            if value is not None:
                return ObjectId(name, value)
        return None

    def _position(self) -> Optional[Tuple[str, Tuple[str, str]]]:
        from ades.fields import POSITION_FIELDS

        for kind, pair in POSITION_FIELDS.get(self.type, ()):
            if all(self._value(name) is not None for name in pair):
                return kind, pair
        return None

    def position_fields(self) -> Optional[Tuple[str, str]]:
        """The pair of fields giving the record's measured position.

        By record type, as ADES defines them: ("ra", "dec") for an optical
        record; ("deltaRA", "deltaDec") or ("dist", "pa") for the offset of
        an offset record (from obsCenter) or an occultation record (from
        the star at raStar, decStar).  None for any other record type, such
        as radar, whatever fields it has, and for a record with only half
        of its pair, which validation rejects.  See doc/python-api.md for
        units: ra, dec and pa are degrees; deltaRA, deltaDec and dist
        arcseconds.
        """
        found = self._position()
        return None if found is None else found[1]

    def position_kind(self) -> Optional[str]:
        """"absolute" (ra/dec), "offset" (deltaRA/deltaDec or dist/pa), or None,
        as position_fields() finds them."""
        found = self._position()
        return None if found is None else found[0]

    # ------------------------------------------------------------------
    # typed values, on request

    def _invalid(self, name: str, value: str, reason: str) -> AdesError:
        where = "record {}".format(self.source.record) if self.source.record else self.type
        return AdesError("{} of {}: {!r} is {}".format(name, where, value, reason),
                         line=self.source.line)

    def _convert(self, name: str, pattern, what: str, convert):
        """None if absent or empty; convert(value) if it reads as what;
        AdesError, with the record's line, otherwise"""
        value = self._value(name)
        if value is None:
            return None
        if pattern is not None and not pattern.match(value):
            raise self._invalid(name, value, what)
        try:
            return convert(value)
        except (ValueError, ArithmeticError) as e:
            raise self._invalid(name, value, str(e)) from None

    def get_float(self, name: str) -> Optional[float]:
        """A field as a finite float; None if absent or empty.

        Raises AdesError, with the record's line, for a value that is not a
        decimal number of ASCII digits (nan and inf included), and for one
        a float cannot hold: too large (1e309), or too small to be told
        from zero (1e-400).  get_decimal() keeps every digit.
        """
        return self._convert(name, _NUMBER, "not a number", _finite_float)

    def get_decimal(self, name: str) -> Optional[decimal.Decimal]:
        """A field as a Decimal, keeping every digit written; None if absent or empty."""
        return self._convert(name, _NUMBER, "not a number", _decimal)

    def get_int(self, name: str) -> Optional[int]:
        """A field as an int; None if absent or empty.  AdesError if not an integer."""
        return self._convert(name, _INTEGER, "not an integer", int)

    def get_time(self, name: str = "obsTime") -> Optional[datetime.datetime]:
        """A time field as an aware UTC datetime; None if absent or empty.

        24:00:00 is midnight at the end of the day.  Raises AdesError for a
        value that is not an ADES time, and for one a datetime cannot hold
        exactly: a leap second (23:59:60), or a fraction finer than a
        microsecond.  get() returns the text whatever it is.
        """
        from ades._time import parse_time

        return self._convert(name, None, "not an ADES time", parse_time)

    def obs80_lines(self, low_precision: bool = False) -> List[str]:
        """The MPC 80-column (obs80) lines of this record, as xmltompc80col writes them.

        One line, or two for a radar record, and for an optical record from
        a roving observer or a satellite (sys WGS84, ICRF_AU or ICRF_KM).
        obs80 holds only some of ADES, so the lines leave out the fields it
        has no column for.  low_precision=True is xmltompc80col --lowPrec.

        Raises AdesError, with the record's line, for an offset or residual
        record, which obs80 has no format for, for a record missing a field
        obs80 needs, and for a value obs80 cannot hold.
        """
        from ades import obs80writer

        fields = {name: value.strip() for name, value in self.fields.items() if value.strip()}
        try:
            if self.type in ("optical", "occultation"):
                p = _obs80_precisions(low_precision)
                return obs80writer.opticalLines(fields, p["precTime"], p["precRA"], p["precDec"])
            if self.type == "radar":
                return obs80writer.radarLines(fields)
            raise RuntimeError("obs80 has no format for <{}> records".format(self.type))
        except KeyError as e:
            raise AdesError("cannot write obs80: " + obs80writer._missing(self.type, fields, e),
                            line=self.source.line) from e
        except (RuntimeError, ValueError, IndexError, TypeError) as e:
            raise AdesError("cannot write obs80: " + str(e), line=self.source.line) from e

    def __repr__(self) -> str:
        return "<Record {} at {}>".format(self.type, self.source)


class AdesDocument:
    """An ADES document read into memory: its tree, and views of it.

    tree is the lxml ElementTree, the same one psvtoxml would write for a
    PSV file.  format is "xml" or "psv", and version the version the file
    declares.

    To change a document, change its tree with lxml.  records(),
    contexts(), to_xml() and to_psv() read the tree as it is when called,
    but each Record is a snapshot of its element when it was made, and
    record numbers are counted once, when first needed.  After adding or
    removing records, call updated() for a document whose record numbers
    and sources follow the tree.
    """

    def __init__(self, tree, format: str, source_lines: Optional[dict] = None,
                 header_lines: Optional[dict] = None):
        self.tree = tree
        self.format = format
        self.version: Optional[str] = tree.getroot().get("version")
        # PSV: element -> PSV line, for the elements PSVParser recorded; a
        # record's fields take its line.  XML uses each element's sourceline.
        self._source_lines = source_lines
        self._header_lines = header_lines or {}
        self._record_numbers: Optional[dict] = None

    def _record_elements(self) -> Iterator[Tuple[object, object]]:
        record_types, residuals = _ades_tables()
        for child in self.tree.getroot():
            if not isinstance(child.tag, str):
                continue
            if child.tag == "obsBlock":
                for data in child.iterchildren("obsData"):
                    for element in data:
                        if isinstance(element.tag, str):
                            yield element, child
            elif child.tag not in residuals:
                yield child, None

    def _line(self, element) -> Optional[int]:
        """the line element came from, or for an element added to the tree,
        the line of its nearest ancestor that was read"""
        if self._source_lines is None:
            while element is not None and element.sourceline is None:
                element = element.getparent()
            return element.sourceline if element is not None else None
        while element is not None:
            line = self._source_lines.get(element)
            if line is not None:
                return line
            element = element.getparent()
        return None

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

    def _header_line(self, element) -> Optional[int]:
        while element is not None:
            if element in self._header_lines:
                return self._header_lines[element]
            element = element.getparent()
        return None

    def source_of(self, element) -> Source:
        """Where an element of tree came from in the file that was read."""
        return Source(self.format, self._line(element), self._record_number(element),
                      self._header_line(element))

    def records(self) -> Iterator[Record]:
        """Every observation record, in file order."""
        contexts = {}
        for number, (element, block) in enumerate(self._record_elements(), 1):
            context = None
            if block is not None:
                if block not in contexts:
                    contexts[block] = self._context(block)
                context = contexts[block]
            source = Source(self.format, self._line(element), number,
                            self._header_lines.get(element))
            yield Record(element, context, source)

    def residuals(self) -> Iterator[Record]:
        """Every stand-alone residual (opticalResidual, radarResidual), in file order.

        These are not observations: they refer to observations reported
        elsewhere, so records() leaves them out.
        """
        _, residuals = _ades_tables()
        for element in self.tree.getroot():
            if element.tag in residuals:
                yield Record(element, None, Source(self.format, self._line(element)))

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

    def updated(self) -> "AdesDocument":
        """A new document for the tree as it is now, after changes to it.

        Its record numbers, and the record each issue and source names,
        follow the tree now; validate it with ades.validate_document(doc.updated()).  It
        shares this document's tree and format, and the source lines of the
        elements that were read; its version is the tree's now.  An element added to
        the tree has no line of its own: its source is the line of the
        nearest element that was read (a new field, its record's line).
        """
        return AdesDocument(self.tree, self.format, self._source_lines, self._header_lines)

    # ------------------------------------------------------------------
    # writing

    def to_xml(self) -> str:
        """The document as ADES XML text, as psvtoxml writes it.

        Indented, with an XML declaration naming UTF-8: encode it as UTF-8
        to write a file.  The tree is written as it is now.
        """
        from ades.xmlutility import serializeXML

        return serializeXML(self.tree, encoding="UTF-8").decode("utf-8")

    def to_psv(self) -> str:
        """The document as ADES PSV text, in xmltopsv's layout.

        Nothing is lost silently.  XML comments, which are not data, are
        left out (xmltopsv fails on them).  Anything else PSV cannot hold
        raises AdesError, with the line of the element concerned in the
        file that was read, where xmltopsv drops or garbles it:

        - a record type with no PSV format (the stand-alone residuals), an
          unknown one, or record types mixed in one obsData;
        - a field named twice in a record, a field holding other elements
          (localUse with content), an attribute, or an obsBlock with no
          records;
        - a value PSV cannot delimit: "|" in a field, or a line break;
        - an <ades> element with no version;
        - a value its column cannot hold, such as text in a number field.

        Columns are aligned on the decimal point for fields whose type in
        adesmaster.xml is a number; xmltopsv also does so for a text field
        whose first value has a ".", and then refuses text without one.
        """
        from ades.psvwriter import PSVWriter

        writer = PSVWriter(strict=True)
        for child in self.tree.getroot():
            if isinstance(child.tag, str) and child.tag != "obsBlock" \
                    and child.tag in writer.allowedAdesSet \
                    and child.tag not in writer.psvFormatDict:
                raise AdesError("cannot write PSV: there is no PSV format for <{}> "
                                "outside an obsBlock".format(child.tag),
                                line=self._line(child))
        lines: List[str] = []
        try:
            writer.write(self.tree.getroot(), lines.append)
        except RuntimeError as e:
            element = writer.element
            raise AdesError("cannot write PSV: " + str(e),
                            line=self._line(element) if element is not None else None) from e
        return "\n".join(lines) + "\n"

    def to_obs80(self, header: bool = True, low_precision: bool = False) -> str:
        """The document as MPC 80-column (obs80) lines, as xmltompc80col writes them.

        obs80 holds only some of ADES, so the lines leave out the fields it
        has no column for.  header=False leaves out the COD, CON, OBS, MEA,
        TEL and COM lines made from each obsContext (xmltompc80col
        --noHeader).  low_precision=True writes the time, ra and dec of
        records that give no precTime, precRA or precDec to lower
        precision (xmltompc80col --lowPrec).

        Raises AdesError, with the line of the record concerned, for a
        record obs80 cannot hold: an offset or residual record, which
        xmltompc80col reports on standard output and leaves out; a record
        missing a field obs80 needs; or a value it cannot write, such as a
        designation it cannot pack.  record.obs80_lines() gives the lines
        of one record.
        """
        from ades.obs80writer import Obs80Writer

        writer = Obs80Writer(strict=True, header=header, **_obs80_precisions(low_precision))
        lines: List[str] = []
        try:
            writer.write(self.tree.getroot(), lines.append)
        except RuntimeError as e:
            element = writer.element
            raise AdesError("cannot write obs80: " + str(e),
                            line=self._line(element) if element is not None else None) from e
        return "\n".join(lines) + "\n" if lines else ""

    def __repr__(self) -> str:
        return "<AdesDocument {} version={!r}>".format(self.format, self.version)


def _obs80_precisions(low_precision: bool) -> Dict[str, str]:
    from ades import obs80writer as w

    if low_precision:
        return {"precTime": w.LOW_PREC_TIME, "precRA": w.LOW_PREC_RA, "precDec": w.LOW_PREC_DEC}
    return {"precTime": w.PREC_TIME, "precRA": w.PREC_RA, "precDec": w.PREC_DEC}


def read(
    source: Union[str, bytes, os.PathLike, BinaryIO],
    *,
    format: Optional[str] = None,
    encoding: Optional[str] = None,
) -> AdesDocument:
    """Read an ADES document from memory or from a file.

    source: the document as str or bytes; the path of a file as an
        os.PathLike such as pathlib.Path; or a binary file object, anything
        whose read() returns bytes, such as an upload a web framework
        hands over or a file opened with "rb".  It is read to its end.  A
        str is always the document itself, never a file name.
    format: "xml" or "psv"; None detects it from the first character that
        is not blank: "<" for XML, "#" for PSV (whose first line is
        "# version=...").  Anything else is refused: pass format.
    encoding: of bytes and files.  None means UTF-8, or UTF-16 or UTF-32
        with a byte-order mark; an XML file may also declare its own
        encoding.  Nothing is guessed: pass encoding for anything else.

    XML is parsed without loading DTDs, expanding entities or using the
    network, and a document with a DOCTYPE is refused: ADES has no use
    for one.

    PSV that would lose data on its way into the tree is refused: a field
    named twice in a keyword header, or a keyword header with no data
    rows.

    Raises AdesError, with the line where possible, when the document
    cannot be read without losing part of it.  Success does not mean the
    document is valid ADES: that is for validation.
    """
    if format is not None and format not in _FORMATS:
        raise ValueError("format must be one of {}, not {!r}".format(_FORMATS, format))

    if isinstance(source, os.PathLike):
        with open(source, "rb") as f:
            source = f.read()
    elif not isinstance(source, (str, bytes)) and callable(getattr(source, "read", None)):
        data = source.read()
        if isinstance(data, str):
            raise TypeError(
                "source is a text file object; open the file in binary mode ('rb'), "
                "so that read() can tell its encoding"
            )
        if not isinstance(data, (bytes, bytearray, memoryview)):
            raise TypeError(
                "source.read() must return bytes, not " + type(data).__name__
            )
        source = bytes(data)
    elif not isinstance(source, (str, bytes)):
        raise TypeError(
            "source must be str, bytes, os.PathLike or a binary file object, not "
            + type(source).__name__
        )

    first = _first_character(source, encoding)
    if first is None:
        raise AdesError("the document is empty")
    if format is None:
        if first == "<":
            format = "xml"
        elif first == "#":
            format = "psv"
        else:
            message = (
                "cannot tell whether the document is XML or PSV: it starts with {!r}, "
                "not '<' or '#'; pass format, or encoding if it is not UTF-8"
            ).format(first)
            raise AdesError(_with_file_hint(message, source))
    if format == "xml":
        return _read_xml(source, encoding)
    return _read_psv(source, encoding)


def _with_file_hint(message: str, source: Union[str, bytes]) -> str:
    """Add a hint for a file name passed as a str"""
    if isinstance(source, str) and "\n" not in source.strip():
        message += "; to read a file, pass a path such as pathlib.Path(...)"
    return message


def _encoding_of(data: bytes, encoding: Optional[str]) -> str:
    if encoding is not None:
        return encoding
    for bom, bom_encoding in _BOMS:
        if data.startswith(bom):
            return bom_encoding
    return "utf-8"


def _first_character(source: Union[str, bytes], encoding: Optional[str]) -> Optional[str]:
    """The first character that is not blank, or None if there is none.

    Bytes are decoded only as far as that character.
    """
    if isinstance(source, str):
        text = source.lstrip(_BLANK)
        return text[0] if text else None
    decoder = codecs.getincrementaldecoder(_encoding_of(source, encoding))(errors="replace")
    chunk = 65536
    for start in range(0, len(source), chunk):
        text = decoder.decode(source[start:start + chunk]).lstrip(_BLANK)
        if text:
            return text[0]
    text = decoder.decode(b"", final=True).lstrip(_BLANK)
    return text[0] if text else None


def _line_after(text: str) -> int:
    """The line number of the character that follows text"""
    return text.replace("\r\n", "\n").replace("\r", "\n").count("\n") + 1


def _read_psv(source: Union[str, bytes], encoding: Optional[str]) -> AdesDocument:
    if isinstance(source, bytes):
        codec = _encoding_of(source, encoding)
        try:
            text = source.decode(codec)
        except UnicodeDecodeError as e:
            before = source[: e.start].decode(codec, errors="replace")
            raise AdesError(
                "cannot decode PSV as {}: {}".format(encoding or "UTF-8", e.reason),
                line=_line_after(before),
            ) from None
    else:
        text = source
    text = text.lstrip("\ufeff")

    # imported here, not at the top: `import ades` imports this module, and
    # `python -m ades.psvtoxml` warns if ades.psvtoxml is already imported
    from ades.psvtoxml import PSVParser

    source_lines: dict = {}
    header_lines: dict = {}
    parser = PSVParser(sourceMap=source_lines, headerLines=header_lines, strict=True)
    # read lines the way psvtoxml does, from a file opened in text mode
    try:
        for line in io.StringIO(text, newline=None):
            parser.feed(line[:-1] if line.endswith("\n") else line)
        tree = parser.finish()
    except AdesError as e:
        if e.line == 1:
            e.message = _with_file_hint(e.message, source)
            e.args = (e.message,)
        raise
    return AdesDocument(tree, "psv", source_lines, header_lines)


def _read_xml(source: Union[str, bytes], encoding: Optional[str]) -> AdesDocument:
    if isinstance(source, str):
        data = source.encode("utf-8")
        encoding = "utf-8"
    elif encoding is not None:
        # decode with Python's codecs, which know more names for an encoding
        # than libxml2 does ("latin-1", "utf-16-le", "utf-8-sig"), as for PSV
        try:
            text = source.decode(encoding)
        except UnicodeDecodeError as e:
            before = source[: e.start].decode(encoding, errors="replace")
            raise AdesError("cannot decode XML as {}: {}".format(encoding, e.reason),
                            line=_line_after(before)) from None
        data = text.lstrip("\ufeff").encode("utf-8")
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
                        line=_doctype_line(data, tree.docinfo.encoding))
    if root.tag != "ades":
        raise AdesError("the root element is <{}>, not <ades>".format(root.tag),
                        line=root.sourceline)
    return AdesDocument(tree, "xml")


def _doctype_line(data: bytes, encoding: Optional[str]) -> Optional[int]:
    try:
        text = data.decode(encoding or "utf-8", errors="replace")
    except LookupError:
        return None
    position = text.find("<!DOCTYPE")
    if position < 0:
        return None
    return _line_after(text[:position])
