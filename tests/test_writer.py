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

# What to_psv() refuses, with the line of the element concerned
PSV_REFUSALS = {
    "standaloneResidual.xml": (3, "there is no PSV format for <opticalResidual> outside an obsBlock"),
    "unknown_record.xml": (42, "Cannot have tag bogus in obsData"),
    # known defect, as in xmltopsv: a text value with a "." taken for a number
    "obs_ref_28chars.xml": (42, "Illegal string Ann. Dearborn Obs. 4, 11, 9 for decimal value"),
    "trksub_8char.xml": (45, "Illegal string c4d.410843.40.276 for decimal value"),
    "trksub_9chars.xml": (45, "Illegal string c4d.410843.40.276 for decimal value"),
}
# Where to_psv() succeeds and xmltopsv does not: it leaves out XML comments
COMMENTS = {"obsResidual.xml"}


def readable(paths):
    return [p for p in paths if p.name not in UNREADABLE]


def case(converter, path):
    return GOLDEN_DIR / golden_output_name("{}/{}".format(
        converter, path.relative_to(INPUT_DIR).as_posix()))


def fields_of(doc):
    """every record's non-empty fields, which PSV keeps"""
    return [(r.type, {k: v.strip() for k, v in r.fields.items() if v.strip()})
            for r in doc.records()]


def contexts_of(doc):
    return [[(s.tag, (s.text or "").strip(), [(f.tag, (f.text or "").strip()) for f in s])
             for s in c.element] for c in doc.contexts()]


# ----------------------------------------------------------------------
# the same text as the command-line tools


@pytest.mark.parametrize("path", [p for p in readable(XML_INPUTS)
                                  if p.name not in PSV_REFUSALS and p.name not in COMMENTS],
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
    assert set(PSV_REFUSALS) | COMMENTS <= names
    for name in COMMENTS:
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
    assert again.to_xml() == text  # writing is a fixed point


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
    remarks = etree.SubElement(first.element, "remarks")
    remarks.text = "checked"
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


def test_xmltopsv_is_no_longer_serialized():
    assert not hasattr(xmltopsv.xmltopsv, "__wrapped__")
    assert not [name for name in vars(xmltopsv) if name in (
        "dataDicts", "headerInfo", "headerDict", "psvList", "encodedout")]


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
