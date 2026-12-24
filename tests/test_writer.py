"""AdesDocument.to_xml() and to_psv(): writing in memory (#103 step 5)"""

import pathlib
from concurrent.futures import ThreadPoolExecutor

import pytest
from lxml import etree

import ades
from ades import psvwriter, xmltopsv
from golden_cases import GOLDEN_DIR, golden_output_name, read_output

TESTS_DIR = pathlib.Path(__file__).resolve().parent
INPUT_DIR = TESTS_DIR / "input"
BAD_DIR = INPUT_DIR / "bad"

XML_INPUTS = sorted(INPUT_DIR.glob("*.xml")) + sorted(BAD_DIR.glob("*.xml"))
PSV_INPUTS = sorted(INPUT_DIR.glob("*.psv")) + sorted(BAD_DIR.glob("*.psv"))
UNREADABLE = {"doctype.xml", "empty.xml", "empty.psv", "fail_headers.psv",
              "too_many_fields.psv", "dup_field.psv"}

# What to_psv() refuses, with the line of the element that caused it
PSV_REFUSALS = {
    "standaloneResidual.xml": (3, "there is no PSV format for <opticalResidual> outside an obsBlock"),
    "unknown_record.xml": (42, "Cannot have tag bogus in obsData"),
}
# Files where to_psv() succeeds and xmltopsv fails.  to_psv() leaves out XML
# comments, and aligns only number fields on their ".".  (xmltopsv refuses
# text with more than one ".", in a ref or a trkSub.)
BEYOND_XMLTOPSV = {"obsResidual.xml", "obs_ref_28chars.xml", "trksub_8char.xml",
                   "trksub_9chars.xml"}


def readable(paths):
    return [p for p in paths if p.name not in UNREADABLE]


def case(converter, path):
    return GOLDEN_DIR / golden_output_name("{}/{}".format(
        converter, path.relative_to(INPUT_DIR).as_posix()))


def context_of(record):
    if record.context is None:
        return None
    return [(s.tag, (s.text or "").strip(), [(f.tag, (f.text or "").strip()) for f in s])
            for s in record.context.element]


def fields_of(doc):
    """every record's non-empty fields (PSV keeps these), with its context.
    PSV also keeps which context belongs to each record."""
    return [(r.type, {k: v.strip() for k, v in r.fields.items() if v.strip()}, context_of(r))
            for r in doc.records()]


def contexts_of(doc):
    return [[(s.tag, (s.text or "").strip(), [(f.tag, (f.text or "").strip()) for f in s])
             for s in c.element] for c in doc.contexts()]


# ----------------------------------------------------------------------
# the same text as the command-line tools


@pytest.mark.parametrize("path", [p for p in readable(XML_INPUTS)
                                  if p.name not in PSV_REFUSALS and p.name not in BEYOND_XMLTOPSV],
                         ids=lambda p: p.name)
def test_to_psv_is_what_xmltopsv_writes(path):
    assert ades.read(path).to_psv().encode("utf-8") == read_output(case("xmltopsv", path))


@pytest.mark.parametrize("path", readable(PSV_INPUTS), ids=lambda p: p.name)
def test_to_xml_is_what_psvtoxml_writes(path):
    golden = case("psvtoxml", path)
    if not golden.exists():
        pytest.skip("psvtoxml refuses what read() accepts: a byte-order mark")
    assert ades.read(path).to_xml().encode("utf-8") == read_output(golden)


def test_every_xml_input_is_covered():
    names = {p.name for p in readable(XML_INPUTS)}
    assert set(PSV_REFUSALS) | BEYOND_XMLTOPSV <= names
    for name in BEYOND_XMLTOPSV:
        assert "error" in __import__("golden_cases").load_json(
            GOLDEN_DIR / "conversions.json")["xmltopsv/" + name]


@pytest.mark.parametrize("name", sorted(PSV_REFUSALS))
def test_to_psv_refusals(name):
    path = INPUT_DIR / name if (INPUT_DIR / name).exists() else BAD_DIR / name
    with pytest.raises(ades.AdesError) as excinfo:
        ades.read(path).to_psv()
    line, message = PSV_REFUSALS[name]
    assert excinfo.value.line == line
    assert excinfo.value.message == "cannot write PSV: " + message


# ----------------------------------------------------------------------
# round trips


@pytest.mark.parametrize("path", readable(PSV_INPUTS), ids=lambda p: p.name)
def test_psv_round_trip_keeps_every_value(path):
    doc = ades.read(path)
    again = ades.read(doc.to_psv())
    assert fields_of(again) == fields_of(doc)
    assert contexts_of(again) == contexts_of(doc)
    assert again.version == doc.version


@pytest.mark.parametrize("path", [p for p in readable(XML_INPUTS) if p.name not in PSV_REFUSALS],
                         ids=lambda p: p.name)
def test_xml_to_psv_keeps_every_value(path):
    doc = ades.read(path)
    again = ades.read(doc.to_psv())
    assert fields_of(again) == fields_of(doc)
    assert contexts_of(again) == contexts_of(doc)


@pytest.mark.parametrize("path", readable(XML_INPUTS + PSV_INPUTS), ids=lambda p: p.name)
def test_to_xml_round_trip_is_the_same_tree(path):
    """the same tree, apart from the indentation to_xml() adds"""
    doc = ades.read(path)
    text = doc.to_xml()
    again = ades.read(text)

    def canonical(tree):
        parser = etree.XMLParser(remove_blank_text=True)
        return etree.tostring(etree.fromstring(etree.tostring(tree), parser), method="c14n")

    assert canonical(again.tree) == canonical(doc.tree)
    assert again.to_xml() == text  # writing it again gives the same text


def test_to_xml_keeps_comments_and_to_psv_leaves_them_out():
    doc = ades.read(INPUT_DIR / "obsResidual.xml")
    assert "<!-- optional -->" in doc.to_xml()
    stripped = etree.fromstring(doc.to_xml().encode())
    for comment in stripped.xpath("//comment()"):
        comment.getparent().remove(comment)
    assert ades.read(etree.tostring(stripped)).to_psv() == doc.to_psv()


# ----------------------------------------------------------------------
# writing a changed tree


def test_changes_are_written():
    doc = ades.read(INPUT_DIR / "obs_v2022.xml")
    first = next(doc.records())
    first.element.find("mag").text = "19.875"
    first.element.find("remarks").text = "checked"
    assert "<mag>19.875</mag>" in doc.to_xml()
    psv = doc.to_psv()
    header, row = [line for line in psv.splitlines() if line[:1] not in "#!"][:2]
    assert header.split("|")[-1].strip() == "remarks"
    assert "19.875" in row and row.endswith("checked")
    (again,) = [r for r in ades.read(psv).records()][:1]
    assert (again["mag"].strip(), again["remarks"].strip()) == ("19.875", "checked")


def test_text_and_line_endings():
    psv = ades.read(INPUT_DIR / "obs_v2022.xml").to_psv()
    xml = ades.read(INPUT_DIR / "319.psv").to_xml()
    for text in (psv, xml):
        assert isinstance(text, str) and text.endswith("\n") and "\r" not in text
    assert psv.startswith("# version=2022\n")
    assert xml.startswith("<?xml version='1.0' encoding='UTF-8'?>\n<ades")


# ----------------------------------------------------------------------
# xmltopsv, now a wrapper around PSVWriter, with no state in globals


def test_xmltopsv_is_no_longer_serialized(tmp_path):
    assert not hasattr(xmltopsv.xmltopsv, "__wrapped__")
    assert not [name for name in vars(xmltopsv) if name in (
        "dataDicts", "headerInfo", "headerDict", "psvList")]
    # encodedout is kept only for the old functions (see
    # tests/test_legacy_names.py).  xmltopsv() does not use it.
    xmltopsv.xmltopsv(str(INPUT_DIR / "obs.xml"), str(tmp_path / "obs.psv"))
    assert xmltopsv.encodedout is None


def test_concurrent_writing():
    names = ["obs_v2022.xml", "319.xml", "obs.xml", "trksub_sub.xml", "319.psv", "2023MQ5.psv"]
    docs = {name: ades.read(INPUT_DIR / name) for name in names}
    expected = {name: (doc.to_psv(), doc.to_xml()) for name, doc in docs.items()}

    def write(n):
        name = names[n % len(names)]
        doc = ades.read(INPUT_DIR / name)
        return name, doc.to_psv(), doc.to_xml()

    with ThreadPoolExecutor(8) as pool:
        for name, psv, xml in pool.map(write, range(120)):
            assert (psv, xml) == expected[name]


def test_writer_reports_the_element_it_failed_on():
    doc = ades.read(BAD_DIR / "unknown_record.xml")
    writer = psvwriter.PSVWriter()
    with pytest.raises(RuntimeError):
        writer.write(doc.tree.getroot(), lambda line: None)
    assert writer.element.tag == "bogus"


def test_beyond_xmltopsv_text_with_several_points():
    """text fields with several "." (a ref, an obsSubID) are written.
    to_psv() does not treat them as numbers."""
    doc = ades.read(INPUT_DIR / "obs_ref_28chars.xml")
    again = ades.read(doc.to_psv())
    assert "Ann. Dearborn Obs. 4, 11, 9" in [r.get("ref", "").strip() for r in again.records()]
    doc = ades.read(INPUT_DIR / "trksub_8char.xml")
    assert "c4d.410843.40.276" in [r.get("obsSubID", "").strip()
                                    for r in ades.read(doc.to_psv()).records()]


def test_numeric_fields_come_from_the_master():
    from ades import adesutility

    numeric = psvwriter.numeric_fields(adesutility.adesmaster)
    assert {"ra", "dec", "mag", "rmsRA", "nStars", "deltaRA", "delay"} <= numeric
    assert not {"ref", "trkSub", "permID", "provID", "remarks", "obsTime", "stn"} & numeric


# ----------------------------------------------------------------------
# nothing lost silently: what PSV cannot hold is refused


def first_record(doc):
    return next(doc.records()).element


def refusal(change, name="obs_v2022.xml"):
    doc = ades.read(INPUT_DIR / name)
    change(doc)
    with pytest.raises(ades.AdesError) as excinfo:
        doc.to_psv()
    assert excinfo.value.message.startswith("cannot write PSV: ")
    return excinfo.value


def test_duplicate_field_is_refused():
    def change(doc):
        ra = first_record(doc).find("ra")
        twin = etree.Element("ra")
        twin.text = "124.567"
        ra.addnext(twin)
    error = refusal(change)
    assert error.message.endswith("<optical> names the field ra twice; PSV keeps one value")
    assert error.line == ades.read(INPUT_DIR / "obs_v2022.xml").records().__next__().source.line


def test_local_use_content_is_refused_and_empty_local_use_is_not():
    def change(doc):
        local = etree.SubElement(first_record(doc), "localUse")
        etree.SubElement(local, "mine").text = "42"
    assert "no place for the elements inside <localUse>" in refusal(change).message
    doc = ades.read(INPUT_DIR / "obs_v2022.xml")
    etree.SubElement(first_record(doc), "localUse")
    doc.to_psv()  # it is empty, so nothing is lost


def test_attributes_are_refused():
    def on_field(doc):
        first_record(doc).find("ra").set("unit", "deg")
    assert "the attribute unit of <ra>" in refusal(on_field).message

    def on_root(doc):
        doc.tree.getroot().set("note", "x")
    assert "the attribute note of <ades>" in refusal(on_root).message


@pytest.mark.parametrize("text, reason", [
    ("Checked | acceptable", 'a "|" in <remarks> would split the PSV field'),
    ("line one\nline two", "a line break in <remarks> would break the PSV line"),
    ("line one\r\nline two", "a line break in <remarks> would break the PSV line"),
])
def test_values_psv_cannot_delimit_are_refused(text, reason):
    def change(doc):
        first_record(doc).find("remarks").text = text
    assert refusal(change).message.endswith(reason)


def test_context_values():
    def line_break(doc):
        doc.tree.getroot().find("obsBlock/obsContext/submitter/name").text = "A\nB"
    assert refusal(line_break).message.endswith(
        "a line break in <name> would break the PSV line")
    doc = ades.read(INPUT_DIR / "obs_v2022.xml")  # a "|" is allowed in a context line
    doc.tree.getroot().find("obsBlock/obsContext/observatory/name").text = "A | B"
    again = ades.read(doc.to_psv())
    assert again.tree.getroot().find("obsBlock/obsContext/observatory/name").text == "A | B"


def test_missing_version_is_refused():
    def change(doc):
        del doc.tree.getroot().attrib["version"]
    error = refusal(change)
    assert error.message == "cannot write PSV: the <ades> element has no version"


def test_empty_obs_block_is_refused():
    def change(doc):
        data = doc.tree.getroot().find("obsBlock/obsData")
        for record in list(data):
            data.remove(record)
    assert "an obsBlock with no records" in refusal(change).message


def test_xmltopsv_keeps_its_behaviour_for_all_of_these(tmp_path):
    """the command-line converter is not strict: as before, it drops or garbles"""
    doc = ades.read(INPUT_DIR / "obs_v2022.xml")
    ra = first_record(doc).find("ra")
    twin = etree.Element("ra")
    twin.text = "124.567"
    ra.addnext(twin)
    source = tmp_path / "dup.xml"
    source.write_text(doc.to_xml())
    xmltopsv.xmltopsv(str(source), str(tmp_path / "out.psv"))
    assert "124.567" in (tmp_path / "out.psv").read_text()  # the last value only


# ----------------------------------------------------------------------
# values, contexts and documents


def test_high_precision_values_are_kept_as_written():
    doc = ades.read(INPUT_DIR / "obs_v2022.xml")
    record = first_record(doc)
    record.find("ra").text = "215.123456789"
    record.find("mag").text = "22.4500"
    (again, *_) = ades.read(doc.to_psv()).records()
    assert (again["ra"].strip(), again["mag"].strip()) == ("215.123456789", "22.4500")


def test_records_keep_their_contexts_across_blocks():
    text = (INPUT_DIR / "319.psv").read_text()
    doc = ades.read(text)
    for again in (ades.read(doc.to_psv()), ades.read(doc.to_xml()),
                  ades.read(ades.read(doc.to_xml()).to_psv())):
        assert fields_of(again) == fields_of(doc)


def test_writing_does_not_change_the_document():
    for path in (INPUT_DIR / "obsResidual.xml", INPUT_DIR / "319.psv"):
        doc = ades.read(path)
        before = etree.tostring(doc.tree, method="c14n")
        first = doc.to_psv(), doc.to_xml()
        assert (doc.to_psv(), doc.to_xml()) == first
        assert etree.tostring(doc.tree, method="c14n") == before


def test_updated_follows_added_and_removed_records():
    doc = ades.read(INPUT_DIR / "319.psv")
    records = list(doc.records())
    assert doc.source_of(records[2].element).record == 3  # counted now, the first time it is needed
    data = records[0].element.getparent()
    data.remove(records[1].element)
    added = etree.fromstring(etree.tostring(records[0].element))
    added.find("obsTime").text = "2023-09-20T00:00:00Z"
    data.append(added)
    assert doc.source_of(records[2].element).record == 3  # not counted again
    assert doc.source_of(added).record is None
    updated = doc.updated()
    assert updated.source_of(records[2].element).record == 2
    assert updated.source_of(added).record == len(records)
    assert [r.source.record for r in updated.records()] == list(range(1, len(records) + 1))
    assert list(updated.records())[-1]["obsTime"] == "2023-09-20T00:00:00Z"
    assert list(updated.records())[-1].source.line is not None  # its block's line
    assert fields_of(ades.read(updated.to_psv())) == fields_of(updated)
    assert ades.validate_document(updated, "general").ok


def test_a_record_is_a_snapshot_and_records_are_not():
    doc = ades.read(INPUT_DIR / "obs_v2022.xml")
    record = next(doc.records())
    record.element.find("mag").text = "19.875"
    assert record["mag"] != "19.875"
    assert next(doc.records())["mag"] == "19.875"


# ----------------------------------------------------------------------
# a value with a comment in it is written whole


def test_a_value_with_a_comment_is_written_whole():
    """325.5<!-- note -->89699 is 325.589699.  The test compares with the
    exact value, not through the reader, which might have the same defect."""
    text = (INPUT_DIR / "obs_v2022.xml").read_text(encoding="utf-8")
    text = text.replace("<ra>325.589699</ra>", "<ra>325.5<!-- note -->89699</ra>")
    text = text.replace("<mpcCode>T12</mpcCode>", "<mpcCode>T<!-- note -->12</mpcCode>")
    psv = ades.read(text).to_psv()
    assert "325.5 " not in psv and "325.589699" in psv
    assert "! mpcCode T12" in psv.splitlines()
    plain = ades.read(INPUT_DIR / "obs_v2022.xml").to_psv()
    assert psv == plain


def test_obs_data_attributes_are_refused():
    def change(doc):
        doc.tree.getroot().find("obsBlock/obsData").set("example", "important")
    assert "the attribute example of <obsData>" in refusal(change).message
