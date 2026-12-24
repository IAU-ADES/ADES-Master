"""ades.read(): the in-memory reader (#103 step 2)"""

import io
import os
import pathlib
from concurrent.futures import ThreadPoolExecutor

import pytest
from lxml import etree

import ades
from ades import adesutility, psvtoxml

INPUT_DIR = pathlib.Path(__file__).resolve().parent / "input"
BAD_DIR = INPUT_DIR / "bad"

PSV_FILES = ["319.psv", "2023MQ5.psv", "pass_headers.psv"]
XML_FILES = sorted(p.name for p in INPUT_DIR.glob("*.xml"))

VERSION = "# version=2022\n"
HEAD = VERSION + "# observatory\n! mpcCode F51\n"
FIELDS = "permID|mode|stn|obsTime|ra|dec|astCat\n"
ROW = "433|CCD|F51|2023-07-06T00:17:43.77Z|215.1|-10.2|Gaia2\n"


def text_of(name):
    return (INPUT_DIR / name).read_text(encoding="utf-8")


def records(source, **kwargs):
    return list(ades.read(source, **kwargs).records())


def tree(source, **kwargs):
    return etree.tostring(ades.read(source, **kwargs).tree)


def error(source, **kwargs):
    with pytest.raises(ades.AdesError) as excinfo:
        ades.read(source, **kwargs)
    return excinfo.value


# ----------------------------------------------------------------------
# the tree, records and contexts


@pytest.mark.parametrize("name", PSV_FILES)
def test_psv_tree_is_what_psvtoxml_writes(name, tmp_path):
    out = tmp_path / "out.xml"
    psvtoxml.psvtoxml(str(INPUT_DIR / name), str(out))
    doc = ades.read(INPUT_DIR / name)
    assert doc.format == "psv"
    assert out.read_bytes() == etree.tostring(
        doc.tree, pretty_print=True, xml_declaration=True, encoding="UTF-8")


@pytest.mark.parametrize("name", XML_FILES)
def test_xml_records_and_their_sources(name):
    doc = ades.read(INPUT_DIR / name)
    root = doc.tree.getroot()
    found = list(doc.records())
    assert (doc.format, doc.version) == ("xml", root.get("version"))
    assert [r.element for r in found] == root.xpath(
        "obsBlock/obsData/* | *[not(self::obsBlock or self::opticalResidual"
        " or self::radarResidual)]")
    lines = text_of(name).splitlines()
    for number, record in enumerate(found, 1):
        line = record.source.line
        assert "<" + record.type in lines[line - 1]
        assert record.source == ades.Source("xml", line, number)
        assert str(record.source) == "record {}, line {}".format(number, line)


def test_record_fields_are_the_strings_written():
    (record,) = records(HEAD + FIELDS + ROW)
    assert dict(record.fields) == dict(zip(FIELDS.strip().split("|"), ROW.strip().split("|")))
    assert record["ra"] == "215.1"
    assert record.get("mag") is None
    assert "mag" not in record
    with pytest.raises(TypeError):
        record.fields["ra"] = "0"


def test_context_fields():
    (context,) = ades.read(INPUT_DIR / "obs_v2022.xml").contexts()
    assert context.sections()[0] == "observatory"
    assert context.get("observatory", "mpcCode") == "T12"
    assert context.get("observatory", "nonesuch") is None
    assert context.get("nonesuch") is None
    (context,) = ades.read(INPUT_DIR / "319.psv").contexts()
    assert context.get_all("measurers", "name")[:3] == ["D. Herald", "N. Carlson", "E. Frappa"]


def test_records_share_the_context_of_their_block():
    doc = ades.read(HEAD + FIELDS + ROW + ROW + "# observatory\n! mpcCode 568\n" + FIELDS + ROW)
    first, second, third = (r.context for r in doc.records())
    assert first is second
    assert [c.get("observatory", "mpcCode") for c in (first, third)] == ["F51", "568"]
    assert [c.element for c in doc.contexts()] == [first.element, third.element]


# Every record type: type, line, header line, mpcCode of its context, some fields
MIXED_PSV = """# version=2022
# observatory
! mpcCode F51
permID|mode|stn|obsTime|ra|dec|astCat
433|CCD|F51|2023-07-06T00:17:43.77Z|215.1|-10.2|Gaia2
# observatory
! mpcCode 568
permID|mode|stn|obsTime|obsCenter|deltaRA|deltaDec
433|CCD|568|2023-07-07T01:00:00Z|Jupiter|12.5|-3.25
# observatory
! mpcCode 275
permID|mode|stn|obsTime|raStar|decStar|astCat
319|OCC|275|2010-10-22T12:22:12.59Z|42.1|5.9|Gaia2
permID|trx|rcv|obsTime|frq|delay|rmsDelay|com
101955|-14|-14|2018-11-01T12:00:00Z|8560|1234.5678|0.25|1
"""
MIXED_EXPECTED = [
    ("optical", 5, 4, "F51", {"ra": "215.1", "dec": "-10.2"}),
    ("offset", 9, 8, "568", {"obsCenter": "Jupiter", "deltaRA": "12.5", "deltaDec": "-3.25"}),
    ("occultation", 13, 12, "275", {"raStar": "42.1", "mode": "OCC"}),
    ("radar", 15, 14, None, {"trx": "-14", "frq": "8560", "delay": "1234.5678"}),
]


def test_every_record_type_psv():
    assert [
        (r.type, r.source.line, r.source.header_line,
         r.context and r.context.get("observatory", "mpcCode"),
         {name: r[name] for name in expected[-1]})
        for r, expected in zip(records(MIXED_PSV), MIXED_EXPECTED)
    ] == MIXED_EXPECTED


def test_every_record_type_xml():
    doc = ades.read("""<ades version="2022">
<obsBlock><obsContext/><obsData>
<optical><permID>433</permID></optical>
<offset><obsCenter>Jupiter</obsCenter></offset>
<occultation><raStar>42.1</raStar></occultation>
</obsData></obsBlock>
<radar><frq>8560</frq></radar>
<opticalResidual><orbID>X</orbID></opticalResidual>
<bogus/>
</ades>""")
    assert [(r.type, r.source.line, r.source.record, r.context is None) for r in doc.records()] == [
        ("optical", 3, 1, False), ("offset", 4, 2, False), ("occultation", 5, 3, False),
        ("radar", 7, 4, True), ("bogus", 9, 5, True)]
    assert [(r.type, r.source.line) for r in doc.residuals()] == [("opticalResidual", 8)]


def test_record_types_agree_with_adesmaster():
    assert tuple(adesutility.getAdesTables()[0]["obsData"]) == ades.reader.RECORD_TYPES


def test_xml_field_twice_keeps_both_in_the_tree():
    (record,) = records('<ades version="2022"><optical><ra>1.0</ra><ra>2.0</ra></optical></ades>')
    assert record["ra"] == "1.0"
    assert [e.text for e in record.element.findall("ra")] == ["1.0", "2.0"]


@pytest.mark.parametrize("value", [
    "325.5<!-- note -->89699", "325.5<?pi x?>89699", "<!-- a -->325.589699<!-- b -->"])
def test_values_continue_after_a_comment(value):
    text = text_of("obs_v2022.xml")
    assert text.count("<ra>325.589699</ra>") == 1
    commented = text.replace("<ra>325.589699</ra>", "<ra>" + value + "</ra>")
    commented = commented.replace("<mpcCode>T12<", "<mpcCode>T<!-- note -->12<")
    record, plain = records(commented)[0], records(text)[0]
    assert dict(record.fields) == dict(plain.fields)
    assert record.context.get("observatory", "mpcCode") == "T12"


# ----------------------------------------------------------------------
# sources in PSV


@pytest.mark.parametrize("name", PSV_FILES)
def test_psv_record_source_is_its_data_row(name):
    lines = text_of(name).splitlines()
    for record in records(INPUT_DIR / name):
        assert record["obsTime"] in lines[record.source.line - 1]
        assert str(record.source) == "line {}".format(record.source.line)


def test_psv_sources_of_every_element():
    doc = ades.read(HEAD + FIELDS + ROW + ROW)
    root = doc.tree.getroot()
    assert doc.source_of(root).line == 1
    assert doc.source_of(root.find("obsBlock/obsContext/observatory/mpcCode")).line == 3
    assert next(doc.contexts()).source.line == 2
    second = list(doc.records())[1]
    assert doc.source_of(second.element.find("ra")) == ades.Source("psv", 6, 2, 4)


def test_psv_header_lines_and_blank_lines():
    found = records("\n" + HEAD + FIELDS + ROW + "\n" + ROW + FIELDS + ROW)
    assert [(r.source.line, r.source.header_line) for r in found] == [(6, 5), (8, 5), (10, 9)]


def test_psv_lines_past_65535():
    """lxml keeps element line numbers in 16 bits; the reader does not"""
    assert records(HEAD + FIELDS + ROW * 70000)[-1].source.line == 70004


# ----------------------------------------------------------------------
# kinds of source, formats and encodings


@pytest.mark.parametrize("name", ["319.psv", "obs_v2022.xml"])
def test_every_kind_of_source_reads_the_same(name):
    path = INPUT_DIR / name
    expected = tree(path)
    with open(path, "rb") as f:
        assert tree(f) == expected
    for source in (path.read_bytes(), text_of(name), io.BytesIO(path.read_bytes())):
        assert tree(source) == expected


class OddFile:
    def read(self):
        return 42


@pytest.mark.parametrize("source, message", [
    (io.StringIO(VERSION), "binary mode"), (OddFile(), "not int"), (42, "not int")])
def test_wrong_source_types(source, message):
    with pytest.raises(TypeError, match=message):
        ades.read(source)


def test_a_str_is_never_a_file_name(monkeypatch):
    def fail(*args, **kwargs):
        raise AssertionError("read() looked at the filesystem")

    monkeypatch.setattr(os.path, "isfile", fail)
    monkeypatch.setattr(os.path, "exists", fail)
    assert "pathlib.Path" in str(error(str(INPUT_DIR / "319.psv")))


def test_format_argument_and_detection():
    xml = '<ades version="2022"/>'
    assert ades.read(" " * 70000 + xml).format == "xml"
    assert ades.read((" \n" * 40000 + xml).encode()).format == "xml"
    assert error(xml, format="psv").line == 1
    assert "cannot tell whether" in str(error("permID|mode\n"))
    assert error("permID|mode\n", format="psv").line == 1
    with pytest.raises(ValueError):
        ades.read(xml, format="json")


@pytest.mark.parametrize("name", ["bom.psv", "bom.xml"])
def test_utf8_byte_order_mark_is_accepted(name):
    """unlike psvtoxml, which refuses a PSV file that starts with one"""
    data = (BAD_DIR / name).read_bytes()
    assert records(data)
    assert tree(data.decode("utf-8")) == tree(data)


@pytest.mark.parametrize("encoding, codec", [
    (None, "utf-8"), (None, "utf-16"), (None, "utf-32"),  # the last two write a byte-order mark
    ("utf-16-le", "utf-16-le"), ("utf-32-be", "utf-32-be"), ("latin-1", "latin-1"),
    ("iso8859-1", "latin-1"), ("utf-16le", "utf-16-le"), ("utf-8-sig", "utf-8-sig"),
    ("cp1252", "cp1252"),
])
def test_encodings(encoding, codec):
    psv = HEAD + "# observers\n! name J. Pérez\n" + FIELDS + ROW
    xml = ('<?xml version="1.0" encoding="{}"?><ades version="2022"><obsBlock><obsContext><observers>'
           "<name>J. Pérez</name></observers></obsContext></obsBlock></ades>").format(codec)
    for text in (psv, xml):
        (context,) = ades.read(text.encode(codec), encoding=encoding).contexts()
        assert context.get("observers", "name") == "J. Pérez"


def test_xml_declared_encoding():
    xml = "<?xml version='1.0' encoding='ISO-8859-1'?><ades version='2022'><x><n>é</n></x></ades>"
    for source in (xml, xml.encode("latin-1")):  # a str is already decoded
        assert records(source)[0]["n"] == "é"


def test_unicode_values_are_kept_exactly():
    names = ["Ł. Wiśniewski", "宮本 武", "Zoë O\u2019Brien"]
    text = HEAD + "# observers\n" + "".join("! name " + n + "\n" for n in names) + FIELDS + ROW
    for source in (text, text.encode("utf-8"), text.encode("utf-16")):
        assert next(ades.read(source).contexts()).get_all("observers", "name") == names


# ----------------------------------------------------------------------
# errors


@pytest.mark.parametrize("source, line, message", [
    # XML
    ('<?xml version="1.0"?>\n<notades/>', 2, "<notades>"),
    ('<ades version="2022">\n<optical>\n</ades>', 3, "not well-formed"),
    (BAD_DIR / "doctype.xml", 2, "DOCTYPE"),
    ('<?xml version="1.0" encoding="UTF-16"?>\n<!DOCTYPE ades>\n<ades/>'.encode("utf-16"),
     2, "DOCTYPE"),
    # empty
    (BAD_DIR / "empty.psv", None, "empty"),
    (BAD_DIR / "empty.xml", None, "empty"),
    (" \n\t\n", None, "empty"),
    # PSV
    (BAD_DIR / "too_many_fields.psv", 20, "Record Mismatch"),
    (HEAD + "stn|nonesuch\nF51|1\n", 4, "unrecognized header field"),
    (HEAD + FIELDS.rstrip() + "|ra\n" + ROW.rstrip() + "|999.9\n", 4, "more than once: ra"),
    (HEAD + FIELDS + ROW + FIELDS, 6, "no data rows"),
    (HEAD + FIELDS, 4, "no data rows"),
    (VERSION + FIELDS, 2, "no data rows"),
    (HEAD + "#\n", 4, "'#' line has no element name"),
    (HEAD + "!\n", 4, "'!' line has no element name"),
    (HEAD + "# 123bad\n", 4, "Invalid tag name"),
    (HEAD + "! name A\x01B\n", 4, "XML compatible"),
    # decoding
    ((HEAD + "! name Pérez\n").encode("latin-1"), 4, "cannot decode PSV as utf-8"),
    ((HEAD + FIELDS).encode("utf-16") + b"\x00\xd8\x00\x00", 5, "cannot decode PSV as utf-16"),
])
def test_errors_have_their_line(source, line, message):
    e = error(source)
    assert message in e.message
    assert e.line == line
    assert isinstance(e, RuntimeError)  # as before AdesError


def test_xml_decode_error_has_its_line():
    e = error(b"<?xml version='1.0'?>\n<ades version='2022'>\n<x>\xff</x></ades>", encoding="utf-8")
    assert e.line == 3
    assert e.message.startswith("cannot decode XML as utf-8")


def test_external_entity_is_not_read(tmp_path):
    secret = tmp_path / "secret.txt"
    secret.write_text("SECRET")
    e = error('<!DOCTYPE ades [<!ENTITY s SYSTEM "{}">]>\n<ades version="2022"><optical><stn>&s;'
              "</stn></optical></ades>".format(secret.as_uri()))
    assert "SECRET" not in str(e)


def test_libxml2_limits_apply():
    """The nesting limit.  Some builds, such as lxml's for Windows, have no
    10 MB text limit, so this test does not check it."""
    assert "Excessive depth" in str(
        error("<ades version='2022'>" + "<a>" * 300 + "</a>" * 300 + "</ades>"))


# ----------------------------------------------------------------------
# incomplete PSV that read() accepts, for validation to report


def test_psv_without_records():
    assert ades.read(VERSION).version == "2022"
    assert records(VERSION) == []
    doc = ades.read(HEAD)
    assert list(doc.records()) == []
    assert next(doc.contexts()).get("observatory", "mpcCode") == "F51"
    assert doc.tree.find("obsBlock/obsData") is None


def test_psv_short_row_leaves_trailing_fields_absent():
    (record,) = records(HEAD + FIELDS + "433|CCD|F51|2023-07-06T00:17:43.77Z\n")
    assert set(record.fields) == {"permID", "mode", "stn", "obsTime"}


# ----------------------------------------------------------------------
# repeated and parallel calls


def test_repeated_and_parallel_reads():
    names = ["2023MQ5.psv", "319.psv", "obs_v2022.xml", "319.xml"]

    def read_one(name):
        return tree(INPUT_DIR / name), [r.source for r in records(INPUT_DIR / name)]

    expected = [read_one(name) for name in names]
    error(INPUT_DIR / "fail_headers.psv")  # a failed read leaves nothing behind
    with ThreadPoolExecutor(8) as pool:
        assert list(pool.map(read_one, names * 10)) == expected * 10
