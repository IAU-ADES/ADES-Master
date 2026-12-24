"""The converters' old internal functions and variables still work.

The conversion state moved from module variables into parser and writer
objects (issue #103).  We keep the old names as thin wrappers around those
objects, so code that uses them still works.  These tests check that the
old names give the same results as the new code.
"""

from pathlib import Path

from lxml import etree

from ades import psvtoxml, valutility
from ades import valall, valgeneral, validate, valsubmit

INPUT = Path(__file__).parent / "input"


def _psv_lines(name):
    return (INPUT / name).read_text(encoding="utf-8").splitlines()


def _new_tree(lines):
    parser = psvtoxml.PSVParser()
    for line in lines:
        parser.feed(line)
    return etree.tostring(parser.finish())


def _old_tree(lines):
    psvtoxml.firstLine = True
    for line in lines:
        psvtoxml.parsePSV(line)
    return etree.tostring(psvtoxml.stack.takeTreeAndClear())


def test_parsePSV_gives_the_same_tree_as_PSVParser():
    for name in ("2023MQ5.psv", "319.psv", "pass_headers.psv"):
        lines = _psv_lines(name)
        assert _old_tree(lines) == _new_tree(lines), name


def test_parsePSV_starts_again_when_firstLine_is_set():
    first, second = _psv_lines("2023MQ5.psv"), _psv_lines("319.psv")
    _old_tree(first)
    assert _old_tree(second) == _new_tree(second)


def test_parsePSV_keeps_the_module_variables():
    psvtoxml.firstLine = True
    for line in _psv_lines("2023MQ5.psv"):
        psvtoxml.parsePSV(line)
    assert psvtoxml.firstLine is False
    assert psvtoxml.state == psvtoxml.OBSDATA_STATE
    assert "obsTime" in psvtoxml.headerVals
    assert psvtoxml.lineNumber == len(_psv_lines("2023MQ5.psv"))
    psvtoxml.stack.takeTreeAndClear()


def test_validators_keep_their_imports():
    assert valsubmit.validate_xslt is valutility.validate_xslt
    assert valgeneral.validate_xslt is valutility.validate_xslt
    assert valall.validate_xslts is valutility.validate_xslts
    assert validate.validate_schema is valutility.validate_schema
    for module in (valsubmit, valgeneral, valall, validate):
        assert module.validate_xml_declaration is valutility.validate_xml_declaration


def test_xmltopsv_functions_print_what_xmltopsv_writes(tmp_path):
    import io
    from ades import adesutility, xmltopsv
    for name in ("obs.xml", "obs_v2022.xml", "319.xml"):
        out = tmp_path / (name + ".psv")
        xmltopsv.xmltopsv(str(INPUT / name), str(out))
        xmltopsv.encodedout = io.StringIO()
        try:
            xmltopsv.processAdesElement(adesutility.readXML(str(INPUT / name)).getroot())
            assert xmltopsv.encodedout.getvalue() == out.read_text(encoding="utf-8"), name
        finally:
            xmltopsv.encodedout = None


def test_xmltopsv_keeps_its_tables():
    from ades import adesutility, xmltopsv
    (allowed, required, formats) = adesutility.getAdesTables()
    assert xmltopsv.allowedElementDict == allowed
    assert xmltopsv.requiredElementDict == required
    assert xmltopsv.psvFormatDict == formats
    assert xmltopsv.allowedObsDataSet == set(allowed["obsData"])
    assert xmltopsv.allowedObsBlockSet == set(allowed["obsBlock"])
    assert xmltopsv.allowedAdesSet == set(allowed["ades"])
    assert xmltopsv.setFromElementDictList("ades") == set(allowed["ades"])
    assert xmltopsv.applyPaddingAndJustification is adesutility.applyPaddingAndJustification


def test_xmltompc80col_functions_print_what_xmltompc80col_writes(tmp_path):
    import io
    from ades import adesutility, xmltompc80col
    allowed = adesutility.getAdesTables()[0]
    sets = [xmltompc80col.setFromElementDictList(name, allowed)
            for name in ("obsData", "ades", "obsBlock")]
    for name in ("obs.xml", "obs_v2022.xml", "band_conversions.xml"):
        out = tmp_path / (name + ".obs")
        xmltompc80col.xmltompc80col(str(INPUT / name), mpcfile=str(out))
        xmltompc80col.encodedout = io.StringIO()
        try:
            xmltompc80col.processAdesElement(
                adesutility.readXML(str(INPUT / name)).getroot(), *sets)
            assert xmltompc80col.encodedout.getvalue() == out.read_text(encoding="utf-8"), name
        finally:
            del xmltompc80col.encodedout


def test_xmltompc80col_functions_read_the_module_settings():
    import io
    from ades import adesutility, xmltompc80col
    allowed = adesutility.getAdesTables()[0]
    sets = [set(allowed[name]) for name in ("obsData", "ades", "obsBlock")]
    root = adesutility.readXML(str(INPUT / "obs.xml")).getroot()
    xmltompc80col.encodedout = io.StringIO()
    xmltompc80col.noHeader = True
    try:
        xmltompc80col.processAdesElement(root, *sets)
        lines = xmltompc80col.encodedout.getvalue().splitlines()
        assert lines and not any(line[:4] in ("COD ", "OBS ", "TEL ") for line in lines)
    finally:
        xmltompc80col.noHeader = False
        del xmltompc80col.encodedout


def test_xmltompc80col_keeps_its_imports():
    from ades import packUtil, sexVals, xmltompc80col
    assert xmltompc80col.packUtil is packUtil
    assert xmltompc80col.sexVals is sexVals
