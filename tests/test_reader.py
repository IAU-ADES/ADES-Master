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
    assert doc.source_of(second.element.find("ra")) == ades.Source("psv", 6, 2)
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
    """callers catching RuntimeError, as before AdesError, keep working"""
    with pytest.raises(RuntimeError):
        ades.read(BAD_DIR / "too_many_fields.psv")
