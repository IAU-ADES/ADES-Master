"""The old internal names still work, as wrappers around the new parser and
writers, and give the same results (issue #103)."""

import pytest
from lxml import etree

from ades import psvtoxml, valutility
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
