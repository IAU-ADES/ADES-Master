"""AdesDocument.to_xml() and to_psv(): writing in memory (#103 step 5)"""

import pathlib
from concurrent.futures import ThreadPoolExecutor

import pytest
from lxml import etree

import ades
from ades import psvwriter
from golden_cases import GOLDEN_DIR, golden_output_name, read_output
from test_validator import READABLE, name_of

INPUT_DIR = pathlib.Path(__file__).resolve().parent / "input"
OBS = INPUT_DIR / "obs_v2022.xml"

# What to_psv() refuses: the line, and the tag of the record
PSV_REFUSALS = {"standaloneResidual.xml": (3, "opticalResidual"), "unknown_record.xml": (42, "bogus")}
# to_psv() writes these, but xmltopsv fails on their comments, or on their
# text with more than one "."
BEYOND_XMLTOPSV = {"obsResidual.xml", "obs_ref_28chars.xml", "trksub_8char.xml",
                   "trksub_9chars.xml"}


def golden(converter, path):
    return GOLDEN_DIR / golden_output_name(
        "{}/{}".format(converter, path.relative_to(INPUT_DIR).as_posix()))


def content(doc):
    """Every record's type, non-empty fields and context, and every context"""
    def context(c):
        return c and [(s.tag, (s.text or "").strip(), [(f.tag, (f.text or "").strip()) for f in s])
                      for s in c.element]
    return ([(r.type, {k: v.strip() for k, v in r.fields.items() if v.strip()}, context(r.context))
             for r in doc.records()], [context(c) for c in doc.contexts()], doc.version)


def canonical(tree):
    parser = etree.XMLParser(remove_blank_text=True)
    return etree.tostring(etree.fromstring(etree.tostring(tree), parser), method="c14n")


# ----------------------------------------------------------------------
# the text of the command-line tools, and round trips


@pytest.mark.parametrize("path", READABLE, ids=name_of)
def test_to_psv(path):
    doc = ades.read(path)
    before = etree.tostring(doc.tree)
    if path.name in PSV_REFUSALS:
        with pytest.raises(ades.AdesError) as excinfo:
            doc.to_psv()
        line, tag = PSV_REFUSALS[path.name]
        assert str(excinfo.value) == (
            "line {}: cannot write PSV: PSV has no format for <{}> records".format(line, tag))
        return
    psv = doc.to_psv()
    if path.suffix == ".xml":
        assert golden("xmltopsv", path).exists() == (path.name not in BEYOND_XMLTOPSV)
        if path.name not in BEYOND_XMLTOPSV:
            assert psv.encode("utf-8") == read_output(golden("xmltopsv", path))
    assert content(ades.read(psv)) == content(doc)
    assert etree.tostring(doc.tree) == before  # writing does not change the document


@pytest.mark.parametrize("path", READABLE, ids=name_of)
def test_to_xml(path):
    doc = ades.read(path)
    xml = doc.to_xml()
    if path.suffix == ".psv" and path.name != "bom.psv":  # psvtoxml refuses a byte-order mark
        assert xml.encode("utf-8") == read_output(golden("psvtoxml", path))
    again = ades.read(xml)
    assert canonical(again.tree) == canonical(doc.tree)
    assert again.to_xml() == xml


def test_values_are_written_whole():
    """a value with a comment in it, and text with several "."  The test
    looks at the PSV itself: read() could have the same defect."""
    text = OBS.read_text(encoding="utf-8")
    commented = text.replace("<ra>325.589699<", "<ra>325.5<!-- note -->89699<")
    commented = commented.replace("<mpcCode>T12<", "<mpcCode>T<!-- note -->12<")
    psv = ades.read(commented).to_psv()
    assert "325.589699" in psv and "! mpcCode T12\n" in psv
    assert psv == ades.read(text).to_psv()
    assert "Ann. Dearborn Obs. 4, 11, 9" in ades.read(INPUT_DIR / "obs_ref_28chars.xml").to_psv()


def test_numeric_fields():
    numeric = psvwriter.numeric_fields()
    assert {"ra", "dec", "mag", "rmsRA", "nStars", "deltaRA", "delay"} <= numeric
    assert not {"ref", "trkSub", "permID", "provID", "remarks", "obsTime", "stn"} & numeric


# ----------------------------------------------------------------------
# to_psv() refuses what PSV cannot hold


@pytest.mark.parametrize("path, change, message", [
    (".//ra", lambda e: e.addnext(etree.Element("ra")), "<optical> names the field ra twice"),
    (".//remarks", lambda e: etree.SubElement(e, "mine"), "elements inside <remarks>"),
    (".//ra", lambda e: e.set("unit", "deg"), "the attribute unit of <ra>"),
    (".//obsData", lambda e: e.set("note", "x"), "the attribute note of <obsData>"),
    (".", lambda e: e.set("note", "x"), "the attribute note of <ades>"),
    (".//remarks", lambda e: setattr(e, "text", "a | b"), 'a "|" in <remarks>'),
    (".//remarks", lambda e: setattr(e, "text", "a\nb"), "a line break in <remarks>"),
    (".//submitter/name", lambda e: setattr(e, "text", "a\r\nb"), "a line break in <name>"),
    (".", lambda e: e.attrib.clear(), "the <ades> element has no version"),
    (".//obsData", lambda e: e.clear(), "an obsBlock with no records"),
])
def test_refusals(path, change, message):
    doc = ades.read(OBS)
    change(doc.tree.find(path))
    with pytest.raises(ades.AdesError) as excinfo:
        doc.to_psv()
    assert message in excinfo.value.message
    assert excinfo.value.line is not None


def test_what_is_not_refused():
    doc = ades.read(OBS)
    etree.SubElement(next(doc.records()).element, "localUse")  # empty, so nothing is lost
    doc.tree.find(".//observatory/name").text = "A | B"  # in a context, "|" is only text
    assert "! name A | B\n" in doc.to_psv()


# ----------------------------------------------------------------------
# changes to a document


def test_changes_are_written():
    doc = ades.read(OBS)
    record = next(doc.records())
    record.element.find("mag").text = "19.8750"
    assert record["mag"] != "19.8750"  # a Record does not follow changes
    for text in (doc.to_xml(), doc.to_psv()):
        assert next(ades.read(text).records())["mag"].strip() == "19.8750"


def test_updated_follows_added_and_removed_records():
    doc = ades.read(INPUT_DIR / "319.psv")
    first, second, third, *_ = records = [r.element for r in doc.records()]
    assert doc.source_of(third).record == 3
    added = etree.fromstring(etree.tostring(first))
    first.getparent().append(added)
    first.getparent().remove(second)

    updated = doc.updated()
    assert updated.source_of(third).record == 2
    assert updated.source_of(added).record == len(records)
    assert updated.source_of(added).line == doc.source_of(first.getparent()).line
    assert ades.validate_document(updated, "general").ok
    assert content(ades.read(updated.to_psv())) == content(updated)


# ----------------------------------------------------------------------
# threads


def test_parallel_writing():
    names = ["obs_v2022.xml", "319.xml", "obs.xml", "trksub_sub.xml", "319.psv", "2023MQ5.psv"]

    def write(name):
        doc = ades.read(INPUT_DIR / name)
        return doc.to_psv(), doc.to_xml()

    expected = [write(name) for name in names]
    with ThreadPoolExecutor(8) as pool:
        assert list(pool.map(write, names * 20)) == expected * 20
