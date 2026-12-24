"""ades.read(): the in-memory reader (#103 step 2)"""

import pathlib

import pytest
from lxml import etree

import ades
from ades import psvtoxml

TESTS_DIR = pathlib.Path(__file__).resolve().parent
INPUT_DIR = TESTS_DIR / "input"
BAD_DIR = INPUT_DIR / "bad"

PSV_FILES = ["319.psv", "2023MQ5.psv", "pass_headers.psv"]
XML_FILES = sorted(p.name for p in INPUT_DIR.glob("*.xml"))

PSV_HEAD = "# version=2022\n# observatory\n! mpcCode F51\n"
PSV_FIELDS = "permID|mode|stn|obsTime|ra|dec|astCat\n"
PSV_ROW = "433|CCD|F51|2023-07-06T00:17:43.77Z|215.1|-10.2|Gaia2\n"


def lines_of(path):
    return path.read_text(encoding="utf-8-sig").splitlines()


# ----------------------------------------------------------------------
# the tree


@pytest.mark.parametrize("name", PSV_FILES)
def test_psv_tree_is_what_psvtoxml_writes(name, tmp_path):
    out = tmp_path / "out.xml"
    psvtoxml.psvtoxml(str(INPUT_DIR / name), str(out))
    doc = ades.read(INPUT_DIR / name)
    written = etree.tostring(
        doc.tree, pretty_print=True, xml_declaration=True, encoding="UTF-8"
    )
    assert written == out.read_bytes()
    assert doc.format == "psv"


@pytest.mark.parametrize("name", XML_FILES)
def test_xml_records_are_the_record_elements(name):
    doc = ades.read(INPUT_DIR / name)
    root = doc.tree.getroot()
    expected = root.xpath(
        "obsBlock/obsData/* | *[not(self::obsBlock or self::opticalResidual"
        " or self::radarResidual)]"
    )
    assert [r.element for r in doc.records()] == expected
    assert doc.format == "xml"
    assert doc.version == root.get("version")


def test_str_bytes_and_path_read_the_same():
    path = INPUT_DIR / "319.psv"
    from_path = ades.read(path)
    from_bytes = ades.read(path.read_bytes())
    from_str = ades.read(path.read_text(encoding="utf-8"))
    for doc in (from_bytes, from_str):
        assert etree.tostring(doc.tree) == etree.tostring(from_path.tree)
        assert [r.source for r in doc.records()] == [
            r.source for r in from_path.records()
        ]


def test_reading_twice_gives_the_same_tree():
    first = ades.read(INPUT_DIR / "2023MQ5.psv")
    second = ades.read(INPUT_DIR / "2023MQ5.psv")
    assert etree.tostring(first.tree) == etree.tostring(second.tree)


# ----------------------------------------------------------------------
# records and contexts


def test_record_fields_are_the_strings_written():
    doc = ades.read(PSV_HEAD + PSV_FIELDS + PSV_ROW)
    (record,) = doc.records()
    assert record.type == "optical"
    assert dict(record.fields) == {
        "permID": "433",
        "mode": "CCD",
        "stn": "F51",
        "obsTime": "2023-07-06T00:17:43.77Z",
        "ra": "215.1",
        "dec": "-10.2",
        "astCat": "Gaia2",
    }
    assert record["ra"] == "215.1"
    assert record.get("mag") is None
    assert "mag" not in record
    with pytest.raises(TypeError):
        record.fields["ra"] = "0"


def test_record_types():
    doc = ades.read(INPUT_DIR / "319.psv")
    assert {r.type for r in doc.records()} == {"occultation"}
    for record in doc.records():
        assert record.type in ades.reader.RECORD_TYPES


def test_unknown_record_is_returned_not_skipped():
    doc = ades.read(BAD_DIR / "unknown_record.xml")
    assert [r.type for r in doc.records()][:1] == ["bogus"]


def test_records_share_their_block_context():
    doc = ades.read(INPUT_DIR / "2023MQ5.psv")
    records = list(doc.records())
    assert len(records) > 1
    assert all(r.context is records[0].context for r in records)
    (context,) = doc.contexts()
    assert context.element is records[0].context.element


def test_context_fields():
    doc = ades.read(INPUT_DIR / "obs_v2022.xml")
    (context,) = doc.contexts()
    assert context.get("observatory", "mpcCode") == "T12"
    assert context.get_all("observers", "name") == ["D. Hung"]
    assert context.get("observatory", "nonesuch") is None
    assert context.get("nonesuch") is None
    assert context.sections()[0] == "observatory"


def test_context_names_keep_their_order():
    doc = ades.read(INPUT_DIR / "319.psv")
    (context,) = doc.contexts()
    names = context.get_all("measurers", "name")
    assert names[:3] == ["D. Herald", "N. Carlson", "E. Frappa"]


def test_records_outside_an_obsblock_have_no_context():
    doc = ades.read("# version=2022\n" + PSV_FIELDS + PSV_ROW + PSV_ROW)
    records = list(doc.records())
    assert [r.type for r in records] == ["optical", "optical"]
    assert all(r.context is None for r in records)
    assert list(doc.contexts()) == []


def test_several_blocks():
    second = "# observatory\n! mpcCode 568\n" + PSV_FIELDS + PSV_ROW
    doc = ades.read(PSV_HEAD + PSV_FIELDS + PSV_ROW + PSV_ROW + second)
    records = list(doc.records())
    assert [r.context.get("observatory", "mpcCode") for r in records] == [
        "F51",
        "F51",
        "568",
    ]
    assert len(list(doc.contexts())) == 2


# ----------------------------------------------------------------------
# sources


@pytest.mark.parametrize("name", PSV_FILES)
def test_psv_record_source_is_its_data_row(name):
    lines = lines_of(INPUT_DIR / name)
    for record in ades.read(INPUT_DIR / name).records():
        row = lines[record.source.line - 1]
        assert record["obsTime"] in row
        assert str(record.source) == "line {}".format(record.source.line)


@pytest.mark.parametrize("name", XML_FILES)
def test_xml_record_source_is_its_element(name):
    lines = lines_of(INPUT_DIR / name)
    for number, record in enumerate(ades.read(INPUT_DIR / name).records(), 1):
        assert "<" + record.type in lines[record.source.line - 1]
        assert record.source.record == number
        assert str(record.source) == "record {}, line {}".format(
            number, record.source.line
        )


def test_psv_sources_of_every_element():
    text = PSV_HEAD + PSV_FIELDS + PSV_ROW + PSV_ROW
    doc = ades.read(text)
    root = doc.tree.getroot()
    assert doc.source_of(root).line == 1
    assert doc.source_of(root.find("obsBlock/obsContext/observatory/mpcCode")).line == 3
    second = list(doc.records())[1]
    assert doc.source_of(second.element.find("ra")) == ades.Source("psv", 6, 2, 4)
    assert list(doc.contexts())[0].source.line == 2


def test_psv_lines_past_65535():
    """lxml keeps element line numbers in 16 bits; the reader does not"""
    doc = ades.read(PSV_HEAD + PSV_FIELDS + PSV_ROW * 70000)
    *_, last = doc.records()
    assert last.source.line == 70004


def test_blank_lines_count():
    doc = ades.read("\n\n" + PSV_HEAD + "\n" + PSV_FIELDS + "\n" + PSV_ROW)
    (record,) = doc.records()
    assert record.source.line == 9


# ----------------------------------------------------------------------
# formats and encodings


def test_format_detection():
    assert ades.read(INPUT_DIR / "obs.xml").format == "xml"
    assert ades.read(INPUT_DIR / "2023MQ5.psv").format == "psv"
    assert ades.read(b'  \n<ades version="2022"/>').format == "xml"


def test_format_argument_skips_detection():
    with pytest.raises(ades.AdesError):
        ades.read(INPUT_DIR / "obs.xml", format="psv")
    with pytest.raises(ValueError):
        ades.read(INPUT_DIR / "obs.xml", format="json")


@pytest.mark.parametrize("name", ["bom.psv", "bom.xml"])
def test_byte_order_mark_is_accepted(name):
    """unlike psvtoxml, which rejects a PSV file starting with one"""
    doc = ades.read(BAD_DIR / name)
    assert len(list(doc.records())) > 0
    as_str = ades.read((BAD_DIR / name).read_bytes().decode("utf-8"))
    assert etree.tostring(as_str.tree) == etree.tostring(doc.tree)


def test_encoding_argument():
    text = PSV_HEAD + "# observers\n! name J. Pérez\n" + PSV_FIELDS + PSV_ROW
    data = text.encode("latin-1")
    with pytest.raises(ades.AdesError) as excinfo:
        ades.read(data)
    assert excinfo.value.line == 5
    (context,) = ades.read(data, encoding="latin-1").contexts()
    assert context.get("observers", "name") == "J. Pérez"


def test_utf16_with_byte_order_mark():
    data = (INPUT_DIR / "2023MQ5.psv").read_text(encoding="utf-8").encode("utf-16")
    assert len(list(ades.read(data).records())) == 2


def test_xml_declared_encoding_is_honoured():
    text = (INPUT_DIR / "obs.xml").read_text(encoding="utf-8")
    text = text.replace("encoding='UTF-8'", "encoding='ISO-8859-1'", 1)
    assert "ISO-8859-1" in text
    doc = ades.read(text.encode("latin-1"))
    assert len(list(doc.records())) > 0
    # a str is already decoded, so its declaration is ignored
    assert len(list(ades.read(text).records())) > 0


# ----------------------------------------------------------------------
# errors


def test_doctype_is_refused():
    with pytest.raises(ades.AdesError) as excinfo:
        ades.read(BAD_DIR / "doctype.xml")
    assert "DOCTYPE" in str(excinfo.value)
    assert excinfo.value.line == 2


def test_external_entity_is_not_read(tmp_path):
    secret = tmp_path / "secret.txt"
    secret.write_text("SECRET")
    xml = (
        '<?xml version="1.0"?>\n'
        '<!DOCTYPE ades [<!ENTITY s SYSTEM "{}">]>\n'
        '<ades version="2022"><optical><stn>&s;</stn></optical></ades>'
    ).format(secret.as_uri())
    with pytest.raises(ades.AdesError) as excinfo:
        ades.read(xml)
    assert "SECRET" not in str(excinfo.value)


def test_root_must_be_ades():
    with pytest.raises(ades.AdesError) as excinfo:
        ades.read('<?xml version="1.0"?>\n<notades/>')
    assert "<notades>" in str(excinfo.value)
    assert excinfo.value.line == 2


def test_malformed_xml_names_its_line():
    with pytest.raises(ades.AdesError) as excinfo:
        ades.read('<ades version="2022">\n<optical>\n</ades>')
    assert excinfo.value.line == 3
    assert "not well-formed" in str(excinfo.value)


@pytest.mark.parametrize("name", ["empty.psv", "empty.xml"])
def test_empty_document(name):
    with pytest.raises(ades.AdesError, match="empty"):
        ades.read(BAD_DIR / name)


def test_whitespace_only_document():
    with pytest.raises(ades.AdesError, match="empty"):
        ades.read(" \n\t\n")


def test_psv_errors_name_their_line():
    with pytest.raises(ades.AdesError) as excinfo:
        ades.read(BAD_DIR / "too_many_fields.psv")
    assert excinfo.value.line == 20
    assert "Record Mismatch" in excinfo.value.message


def test_psv_unknown_header_field():
    with pytest.raises(ades.AdesError) as excinfo:
        ades.read(INPUT_DIR / "fail_headers.psv")
    assert "unrecognized header field" in str(excinfo.value)
    assert excinfo.value.line is not None


def test_a_file_name_as_str_gets_a_hint():
    name = str(INPUT_DIR / "319.psv")
    with pytest.raises(ades.AdesError, match="pathlib.Path"):
        ades.read(name)


def test_bad_source_type():
    with pytest.raises(TypeError):
        ades.read(42)


def test_errors_are_runtime_errors():
    """code that catches RuntimeError, as before AdesError, still works"""
    with pytest.raises(RuntimeError):
        ades.read(BAD_DIR / "too_many_fields.psv")


# ----------------------------------------------------------------------
# review of #107: no data in the file is lost when the tree is built


def test_psv_field_named_twice_is_refused():
    """dict(zip(header, row)) would keep the second value and hide the first"""
    text = PSV_HEAD + "permID|mode|stn|obsTime|ra|dec|astCat|ra\n" + PSV_ROW.rstrip() + "|999.9\n"
    with pytest.raises(ades.AdesError) as excinfo:
        ades.read(text)
    assert excinfo.value.line == 4
    assert "more than once: ra" in excinfo.value.message


@pytest.mark.parametrize(
    "text, line",
    [
        (PSV_HEAD + PSV_FIELDS + PSV_ROW + PSV_FIELDS, 6),
        (PSV_HEAD + PSV_FIELDS, 4),
        ("# version=2022\n" + PSV_FIELDS, 2),
    ],
    ids=["after-data", "in-block", "outside-block"],
)
def test_psv_keyword_header_without_data_is_refused(text, line):
    with pytest.raises(ades.AdesError) as excinfo:
        ades.read(text)
    assert excinfo.value.line == line
    assert "no data rows" in excinfo.value.message


def test_psv_version_only():
    """an empty document of a known version: read() accepts it, and validation checks it"""
    doc = ades.read("# version=2022\n")
    assert doc.version == "2022"
    assert list(doc.records()) == []


def test_psv_context_without_data_is_kept():
    """kept in the tree, where validation sees the obsBlock has no obsData"""
    doc = ades.read(PSV_HEAD)
    assert list(doc.records()) == []
    (context,) = doc.contexts()
    assert context.get("observatory", "mpcCode") == "F51"
    assert doc.tree.getroot().find("obsBlock/obsData") is None


def test_psv_short_row_leaves_trailing_fields_absent():
    """fewer values than the header names: the missing fields are absent,
    as empty values are (current behaviour, kept)"""
    (record,) = ades.read(PSV_HEAD + PSV_FIELDS + "433|CCD|F51|2023-07-06T00:17:43.77Z\n").records()
    assert set(record.fields) == {"permID", "mode", "stn", "obsTime"}


def test_xml_field_twice_keeps_both_in_the_tree():
    xml = (
        '<ades version="2022"><obsBlock><obsContext/><obsData>'
        "<optical><stn>F51</stn><ra>1.0</ra><ra>2.0</ra></optical>"
        "</obsData></obsBlock></ades>"
    )
    (record,) = ades.read(xml).records()
    assert record["ra"] == "1.0"
    assert [e.text for e in record.element.findall("ra")] == ["1.0", "2.0"]


@pytest.mark.parametrize(
    "line, message",
    [
        ("#", "'#' line has no element name"),
        ("!", "'!' line has no element name"),
        ("# 123bad", "Invalid tag name"),
        ("! name A\x01B", "XML compatible"),
    ],
)
def test_psv_malformed_lines(line, message):
    with pytest.raises(ades.AdesError) as excinfo:
        ades.read(PSV_HEAD + line + "\n")
    assert excinfo.value.line == 4
    assert message in excinfo.value.message


def test_valid_invalid_valid_in_one_process():
    good = INPUT_DIR / "2023MQ5.psv"
    first = etree.tostring(ades.read(good).tree)
    with pytest.raises(ades.AdesError):
        ades.read(INPUT_DIR / "fail_headers.psv")
    with pytest.raises(ades.AdesError):
        ades.read(BAD_DIR / "doctype.xml")
    assert etree.tostring(ades.read(good).tree) == first


def test_concurrent_reads():
    from concurrent.futures import ThreadPoolExecutor

    names = ["2023MQ5.psv", "319.psv", "obs_v2022.xml", "319.xml"]
    expected = {name: etree.tostring(ades.read(INPUT_DIR / name).tree) for name in names}

    def read_one(n):
        name = names[n % len(names)]
        doc = ades.read(INPUT_DIR / name)
        return name, etree.tostring(doc.tree), [r.source for r in doc.records()]

    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(read_one, range(80)))
    for name, tree, sources in results:
        assert tree == expected[name]
        assert sources == [r.source for r in ades.read(INPUT_DIR / name).records()]


# ----------------------------------------------------------------------
# hand-written documents with every record type, and what read() must find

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
    records = list(ades.read(MIXED_PSV).records())
    assert len(records) == len(MIXED_EXPECTED)
    for record, (rtype, line, header, mpc_code, fields) in zip(records, MIXED_EXPECTED):
        assert record.type == rtype
        assert record.source.line == line
        assert record.source.header_line == header
        if mpc_code is None:
            assert record.context is None
        else:
            assert record.context.get("observatory", "mpcCode") == mpc_code
        for name, value in fields.items():
            assert record[name] == value


def test_every_record_type_xml():
    xml = """<?xml version="1.0" encoding="UTF-8"?>
<ades version="2022">
  <obsBlock>
    <obsContext><observatory><mpcCode>F51</mpcCode></observatory></obsContext>
    <obsData>
      <optical><permID>433</permID><ra>215.1</ra></optical>
      <offset><permID>433</permID><obsCenter>Jupiter</obsCenter></offset>
      <occultation><permID>319</permID><raStar>42.1</raStar></occultation>
    </obsData>
  </obsBlock>
  <radar><permID>101955</permID><frq>8560</frq></radar>
  <opticalResidual><orbID>X</orbID></opticalResidual>
</ades>
"""
    doc = ades.read(xml)
    records = list(doc.records())
    assert [(r.type, r.source.line, r.source.record) for r in records] == [
        ("optical", 6, 1),
        ("offset", 7, 2),
        ("occultation", 8, 3),
        ("radar", 11, 4),
    ]
    assert [r.context is None for r in records] == [False, False, False, True]
    assert records[1]["obsCenter"] == "Jupiter"
    assert [(r.type, r.source.line) for r in doc.residuals()] == [("opticalResidual", 12)]


def test_record_types_agree_with_adesmaster():
    from ades import adesutility

    allowed = adesutility.getAdesTables()[0]
    assert tuple(allowed["obsData"]) == ades.reader.RECORD_TYPES


def test_residuals_are_not_records():
    doc = ades.read(INPUT_DIR / "standaloneResidual.xml")
    assert list(doc.records()) == []
    residuals = list(doc.residuals())
    assert residuals and {r.type for r in residuals} <= {"opticalResidual", "radarResidual"}


# ----------------------------------------------------------------------
# encodings and detection


def test_long_leading_whitespace():
    xml = '<ades version="2022"/>'
    assert ades.read(" " * 70000 + xml).format == "xml"
    assert ades.read((" \n" * 40000 + xml).encode()).format == "xml"


@pytest.mark.parametrize("codec", ["utf-32", "utf-32-le", "utf-32-be"])
def test_utf32(codec):
    text = (INPUT_DIR / "2023MQ5.psv").read_text(encoding="utf-8")
    data = text.encode(codec)
    if codec == "utf-32":  # with a byte-order mark: detected
        doc = ades.read(data)
    else:  # without one, the encoding must be given
        doc = ades.read(data, encoding=codec)
    assert len(list(doc.records())) == 2


def test_utf32_xml():
    data = (INPUT_DIR / "obs.xml").read_text(encoding="utf-8").replace(
        "encoding='UTF-8'", "encoding='UTF-32'"
    ).encode("utf-32")
    doc = ades.read(data)
    assert doc.format == "xml"
    assert len(list(doc.records())) > 0


def test_undetectable_format_is_refused():
    with pytest.raises(ades.AdesError, match="cannot tell whether"):
        ades.read("permID|mode\n")
    # with format given, the PSV parser says what is wrong
    with pytest.raises(ades.AdesError) as excinfo:
        ades.read("permID|mode\n", format="psv")
    assert excinfo.value.line == 1


def test_unicode_values_are_kept_exactly():
    names = ["J. Pérez", "Ł. Wiśniewski", "宮本 武", "Zoë O\u2019Brien"]
    text = PSV_HEAD + "# observers\n" + "".join("! name " + n + "\n" for n in names)
    text += PSV_FIELDS + PSV_ROW
    for source in (text, text.encode("utf-8"), text.encode("utf-16")):
        (context,) = ades.read(source).contexts()
        assert context.get_all("observers", "name") == names


def test_decode_error_line_in_utf16():
    data = (PSV_HEAD + PSV_FIELDS).encode("utf-16") + b"\x00\xd8\x00\x00"
    with pytest.raises(ades.AdesError) as excinfo:
        ades.read(data)
    assert excinfo.value.line == 5


def test_doctype_line_in_utf16():
    text = (BAD_DIR / "doctype.xml").read_text(encoding="utf-8").replace("UTF-8", "UTF-16")
    with pytest.raises(ades.AdesError) as excinfo:
        ades.read(text.encode("utf-16"))
    assert excinfo.value.line == 2


def test_no_filesystem_lookup_for_a_str(tmp_path, monkeypatch):
    """a str is the document: read() never checks whether it names a file"""
    import os

    def fail(*args, **kwargs):
        raise AssertionError("read() looked at the filesystem")

    monkeypatch.setattr(os.path, "isfile", fail)
    monkeypatch.setattr(os.path, "exists", fail)
    with pytest.raises(ades.AdesError, match="pathlib.Path"):
        ades.read("observations.psv")


# ----------------------------------------------------------------------
# sources


def test_keyword_header_lines():
    text = PSV_HEAD + PSV_FIELDS + PSV_ROW + PSV_ROW + PSV_FIELDS + PSV_ROW
    records = list(ades.read(text).records())
    assert [(r.source.line, r.source.header_line) for r in records] == [
        (5, 4), (6, 4), (8, 7)
    ]


def test_xml_sources_have_no_header_line():
    for record in ades.read(INPUT_DIR / "obs.xml").records():
        assert record.source.header_line is None


def test_source_map_holds_records_not_fields():
    """one entry per record and context line, not one per field"""
    doc = ades.read(PSV_HEAD + PSV_FIELDS + PSV_ROW * 100)
    assert len(doc._source_lines) < 110
    last = list(doc.records())[-1]
    assert doc.source_of(last.element.find("astCat")).line == 104


# ----------------------------------------------------------------------
# binary file objects, and libxml2's limits


def test_read_binary_file_objects(tmp_path):
    import io
    for name in ("319.psv", "obs_v2022.xml"):
        path = INPUT_DIR / name
        expected = ades.read(path)
        with open(path, "rb") as f:
            from_file = ades.read(f)
        from_stream = ades.read(io.BytesIO(path.read_bytes()))
        for doc in (from_file, from_stream):
            assert doc.format == expected.format
            assert [r.fields for r in doc.records()] == [r.fields for r in expected.records()]
    utf16 = tmp_path / "utf16.psv"
    utf16.write_bytes((INPUT_DIR / "319.psv").read_text().encode("utf-16-le"))
    with open(utf16, "rb") as f:
        assert ades.read(f, encoding="utf-16-le").format == "psv"


def test_read_refuses_text_file_objects_and_other_reads():
    import io
    with open(INPUT_DIR / "319.psv") as f:
        with pytest.raises(TypeError, match="binary mode"):
            ades.read(f)
    with pytest.raises(TypeError, match="binary mode"):
        ades.read(io.StringIO("# version=2022\n"))

    class Odd:
        def read(self):
            return 42

    with pytest.raises(TypeError, match="must return bytes, not int"):
        ades.read(Odd())
    with pytest.raises(TypeError, match="binary file object, not int"):
        ades.read(42)


def test_libxml2_limits_apply():
    """every libxml2 has the nesting limit.  Some builds do not have the
    10 MB text limit (lxml's wheels for Windows do not), so this test does
    not check it"""
    with pytest.raises(ades.AdesError, match="Excessive depth"):
        ades.read("<ades version='2022'>" + "<a>" * 300 + "</a>" * 300 + "</ades>")


# ----------------------------------------------------------------------
# a value with a comment in it: its text continues after the comment


COMMENTED = {
    "<ra>325.589699</ra>": "<ra>325.5<!-- note -->89699</ra>",
    "<mpcCode>T12</mpcCode>": "<mpcCode>T<!-- note -->12</mpcCode>",
    "<obsTime>2023-06-15T13:44:30.18Z</obsTime>":
        "<obsTime>2023-06-15T13:44<?pi x?>:30.18Z</obsTime>",
}


def commented_xml():
    text = (INPUT_DIR / "obs_v2022.xml").read_text(encoding="utf-8")
    for plain, commented in COMMENTED.items():
        assert text.count(plain) == 1
        text = text.replace(plain, commented)
    return text


def test_values_continue_after_a_comment():
    doc = ades.read(commented_xml())
    record = next(doc.records())
    assert record["ra"] == "325.589699"
    assert record["obsTime"] == "2023-06-15T13:44:30.18Z"
    assert record.context.get("observatory", "mpcCode") == "T12"
    # the same values as the file without comments
    plain = next(ades.read(INPUT_DIR / "obs_v2022.xml").records())
    assert dict(record.fields) == dict(plain.fields)


def test_a_comment_does_not_make_a_field_hold_elements():
    text = commented_xml().replace("<ra>325.5<!-- note -->89699</ra>",
                                   "<ra><!-- before -->325.589699<!-- after --></ra>")
    assert next(ades.read(text).records())["ra"] == "325.589699"


# ----------------------------------------------------------------------
# an encoding named for XML as for PSV: Python's names, not only libxml2's


@pytest.mark.parametrize("encoding, codec", [
    ("latin-1", "latin-1"), ("iso8859-1", "latin-1"), ("utf-16-le", "utf-16-le"),
    ("utf-16le", "utf-16-le"), ("utf-8-sig", "utf-8-sig"), ("cp1252", "cp1252"),
])
def test_xml_encoding_names(encoding, codec):
    text = (INPUT_DIR / "obs_v2022.xml").read_text(encoding="utf-8")
    text = text.replace("<name>", "<name>Pérez ", 1)
    doc = ades.read(text.encode(codec), encoding=encoding)
    assert "Pérez" in (doc.tree.getroot().find(".//name").text)
    assert len(list(doc.records())) == len(list(ades.read(text).records()))


def test_xml_decode_error_has_its_line():
    data = b"<?xml version='1.0'?>\n<ades version='2022'>\n<x>\xff</x></ades>"
    with pytest.raises(ades.AdesError) as excinfo:
        ades.read(data, encoding="utf-8")
    assert excinfo.value.line == 3
    assert excinfo.value.message.startswith("cannot decode XML as utf-8")
