"""The old internal names still work, as wrappers around the new parser and
writers, and give the same results (issue #103)."""

import io

import pytest
from lxml import etree

from ades import adesutility, psvtoxml, valutility, xmltompc80col, xmltopsv
from ades import valall, valgeneral, validate, valsubmit
from golden_cases import INPUT_DIR


@pytest.mark.parametrize("name", ["2023MQ5.psv", "319.psv", "pass_headers.psv"])
def test_parsePSV_gives_the_same_tree_as_PSVParser(name):
    """firstLine = True starts a new file"""
    lines = (INPUT_DIR / name).read_text(encoding="utf-8").splitlines()
    parser = psvtoxml.PSVParser()
    psvtoxml.firstLine = True
    for line in lines:
        parser.feed(line)
        psvtoxml.parsePSV(line)
        assert psvtoxml.firstLine is False
        assert (psvtoxml.state, psvtoxml.headerVals, psvtoxml.lineNumber) == (
            parser.state, parser.headerVals, parser.lineNumber)
    assert etree.tostring(psvtoxml.stack.takeTreeAndClear()) == etree.tostring(parser.finish())


def test_validators_keep_their_imports():
    assert valsubmit.validate_xslt is valutility.validate_xslt
    assert valgeneral.validate_xslt is valutility.validate_xslt
    assert valall.validate_xslts is valutility.validate_xslts
    assert validate.validate_schema is valutility.validate_schema
    for module in (valsubmit, valgeneral, valall, validate):
        assert module.validate_xml_declaration is valutility.validate_xml_declaration


@pytest.mark.parametrize("name", ["obs.xml", "obs_v2022.xml", "319.xml"])
def test_xmltopsv_functions_print_what_xmltopsv_writes(name, tmp_path, monkeypatch):
    out = tmp_path / "out.psv"
    xmltopsv.xmltopsv(str(INPUT_DIR / name), str(out))
    monkeypatch.setattr(xmltopsv, "encodedout", io.StringIO())
    xmltopsv.processAdesElement(adesutility.readXML(str(INPUT_DIR / name)).getroot())
    assert xmltopsv.encodedout.getvalue() == out.read_text(encoding="utf-8")


def test_xmltopsv_keeps_its_tables():
    allowed, required, formats = adesutility.getAdesTables()
    assert (xmltopsv.allowedElementDict, xmltopsv.requiredElementDict, xmltopsv.psvFormatDict) == (
        allowed, required, formats)
    assert (xmltopsv.allowedObsDataSet, xmltopsv.allowedObsBlockSet, xmltopsv.allowedAdesSet) == (
        set(allowed["obsData"]), set(allowed["obsBlock"]), set(allowed["ades"]))


@pytest.mark.parametrize("name", ["obs.xml", "obs_v2022.xml", "band_conversions.xml"])
@pytest.mark.parametrize("noHeader", [False, True])
def test_xmltompc80col_functions_print_what_xmltompc80col_writes(
        name, noHeader, tmp_path, monkeypatch):
    monkeypatch.setattr(xmltompc80col, "noHeader", noHeader)
    out = tmp_path / "out.obs"
    xmltompc80col.xmltompc80col(str(INPUT_DIR / name), mpcfile=str(out))
    monkeypatch.setattr(xmltompc80col, "encodedout", io.StringIO(), raising=False)
    allowed = adesutility.getAdesTables()[0]
    xmltompc80col.processAdesElement(
        adesutility.readXML(str(INPUT_DIR / name)).getroot(),
        *(xmltompc80col.setFromElementDictList(e, allowed) for e in ("obsData", "ades", "obsBlock")))
    assert xmltompc80col.encodedout.getvalue() == out.read_text(encoding="utf-8")
