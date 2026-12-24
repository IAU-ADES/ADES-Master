"""ades.validate_document(): in-memory validation (#103 step 3)"""

import pathlib
from concurrent.futures import ThreadPoolExecutor

import pytest
from lxml import etree

import ades
from ades import adesutility, psvtoxml, validator, valutility

TESTS_DIR = pathlib.Path(__file__).resolve().parent
INPUT_DIR = TESTS_DIR / "input"
BAD_DIR = INPUT_DIR / "bad"

# a PSV document valid under both schemas: lines 1-13 are its header
HEAD = """# version=2022
# observatory
! mpcCode F51
# submitter
! name A. Smith
# observers
! name A. Smith
# measurers
! name A. Smith
# telescope
! design reflector
! aperture 2.2
! detector CCD
"""
FIELDS = "permID|mode|stn|obsTime|ra|dec|astCat\n"  # line 14
ROW = "433|CCD|F51|2023-07-06T00:17:43.77Z|215.1|-10.2|Gaia2\n"  # line 15 on
VALID = HEAD + FIELDS + ROW + ROW

GENERAL_FIELDS = "permID|obsID|mode|stn|obsTime|ra|dec|astCat\n"


def general_row(obs_id, obs_time="2023-07-06T00:17:43.77Z"):
    return "433|{}|CCD|F51|{}|215.1|-10.2|Gaia2\n".format(obs_id, obs_time)


def schema(name):
    return adesutility.getSchemaViaXSLT(adesutility.schemaxslts[name])


# The test inputs that read() refuses.  The tests below validate every other
# input.  If a change to the reader made it refuse more files,
# test_unreadable_inputs would fail, so the tests cannot test fewer files
# without notice.
UNREADABLE = {"doctype.xml", "empty.xml", "empty.psv",
              "fail_headers.psv", "too_many_fields.psv", "dup_field.psv"}
XML_INPUTS = sorted(INPUT_DIR.glob("*.xml")) + sorted(BAD_DIR.glob("*.xml"))
PSV_INPUTS = sorted(INPUT_DIR.glob("*.psv")) + sorted(BAD_DIR.glob("*.psv"))


def _refused(path):
    try:
        ades.read(path)
    except ades.AdesError:
        return True
    return False


def readable(paths):
    return [p for p in paths if p.name not in UNREADABLE]


def test_unreadable_inputs():
    refused = {p.name for p in XML_INPUTS + PSV_INPUTS if _refused(p)}
    assert refused == UNREADABLE


# ----------------------------------------------------------------------
# the report


@pytest.mark.parametrize("name", ["submit", "general"])
def test_valid_psv(name):
    report = ades.validate_document(VALID, name)
    assert report.ok and bool(report)
    assert report.issues == () and report.error_count == 0
    assert report.schema == name
    assert str(report) == ""


@pytest.mark.parametrize("name", ["submit", "general"])
def test_valid_xml(name):
    report = ades.validate_document(INPUT_DIR / "obs_v2022.xml", name)
    assert report.ok, str(report)


def test_takes_a_document_or_what_read_takes():
    doc = ades.read(VALID)
    for document in (doc, VALID, VALID.encode(), INPUT_DIR / "obs_v2022.xml"):
        assert ades.validate_document(document).ok
    assert ades.validate_document(doc).document is doc


def test_unreadable_document_raises():
    with pytest.raises(ades.AdesError):
        ades.validate_document(BAD_DIR / "doctype.xml")


def test_bad_arguments():
    with pytest.raises(ValueError, match="schema"):
        ades.validate_document(VALID, "strict")
    for bad in (0, -1, 2.5, "3", True):
        with pytest.raises(ValueError, match="max_reported_issues"):
            ades.validate_document(VALID, max_reported_issues=bad)
    for removed in ("checks", "as_of", "earliest"):  # checks beyond the XSD: ades.checks
        with pytest.raises(TypeError, match=removed):
            ades.validate_document(VALID, **{removed: None})


def test_nothing_is_printed_or_written(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    ades.validate_document(BAD_DIR / "obs_multiple_errors.xml")
    ades.validate_document(HEAD + FIELDS + ROW.replace("215.1", "999.1"))
    assert capsys.readouterr() == ("", "")
    assert list(tmp_path.iterdir()) == []


# ----------------------------------------------------------------------
# every error, with its place in the file that the user wrote


def test_every_error_is_reported():
    report = ades.validate_document(BAD_DIR / "obs_multiple_errors.xml")
    assert [(i.field, i.value, i.record, i.source.line) for i in report.issues] == [
        ("ra", "999.589699", 1, 47),
        ("ra", "999.589699", 1, 47),
        ("nStars", "abc", 1, 61),
    ]
    assert all(i.rule == "xsd" for i in report.issues)
    assert [i.code for i in report.issues] == [
        "SCHEMAV_CVC_MAXEXCLUSIVE_VALID", "SCHEMAV_CVC_PATTERN_VALID",
        "SCHEMAV_CVC_DATATYPE_VALID_1_2_1"]
    assert report.issues[0].path == "/ades/obsBlock/obsData/optical[1]/ra"
    assert str(report.issues[2]).startswith("record 1, line 61: Element 'nStars'")


def test_psv_field_errors_are_on_their_data_line():
    rows = [ROW, ROW.replace("215.1", "999.1"), ROW, ROW.replace("-10.2", "-91.0")]
    report = ades.validate_document(HEAD + FIELDS + "".join(rows))
    located = [(i.field, i.value, i.record, i.source.line, i.source.header_line)
               for i in report.issues]
    assert ("ra", "999.1", 2, 16, 14) in located
    assert ("dec", "-91.0", 4, 18, 14) in located
    assert {line for _, _, _, line, _ in located} == {16, 18}
    assert str(report.issues[0]).startswith("line 16: Element 'ra'")


def test_psv_lines_past_65535():
    text = HEAD + FIELDS + ROW * 70000 + ROW.replace("215.1", "999.1")
    (issue, *rest) = ades.validate_document(text).issues
    assert issue.source.line == 15 + 70000
    assert issue.record == 70001


def test_psv_missing_field_is_on_the_record_with_its_header():
    """a required value left empty: the record does not have the field"""
    text = HEAD + FIELDS + ROW + ROW.replace("|Gaia2", "|")
    (issue,) = ades.validate_document(text).issues
    assert issue.field == "optical"
    assert issue.value is None
    assert (issue.source.line, issue.source.header_line, issue.record) == (16, 14, 2)
    assert "astCat" in issue.message


def test_psv_context_errors_are_on_the_context_lines():
    text = "# version=2022\n# observatory\n! mpcCode F51\n" + FIELDS + ROW
    (issue,) = ades.validate_document(text).issues
    assert issue.field == "obsContext"
    assert issue.record is None
    assert issue.source.line == 2

    text = HEAD.replace("! aperture 2.2", "! aperture big") + FIELDS + ROW
    (issue,) = ades.validate_document(text).issues
    assert (issue.field, issue.value, issue.source.line) == ("aperture", "big", 12)


def test_another_version_is_one_clear_issue():
    text = VALID.replace("# version=2022", "# version=2017").replace("215.1", "999.1")
    report = ades.validate_document(text)
    (issue,) = report.issues  # not the 2022 schema's errors, nor the bad ra
    assert (issue.rule, issue.code) == ("version", "ADES_VERSION")
    assert (issue.field, issue.value, issue.path, issue.source.line) == ("ades", "2017", "/ades", 1)
    assert issue.message == "version 2017: this package validates ADES 2022 only"
    assert not report.ok
    (issue,) = ades.validate_document('<ades><obsBlock/></ades>').issues
    assert issue.message == "the <ades> element has no version; this package validates ADES 2022"
    assert issue.value is None


def test_versions_are_those_of_the_schemas():
    for name in ("submit", "general"):
        xsd = etree.XSLT(etree.parse(adesutility.schemaxslts[name]))(
            etree.parse(adesutility.adesmaster))
        accepted = xsd.xpath('//xsd:simpleType[@name="VersionType"]//xsd:enumeration/@value',
                             namespaces={"xsd": "http://www.w3.org/2001/XMLSchema"})
        assert tuple(accepted) == ades.validator.versions() == ("2022",)


@pytest.mark.parametrize("path", [p for p in readable(XML_INPUTS + PSV_INPUTS)
                                  if ades.read(p).version != "2022"], ids=lambda p: p.name)
def test_version_2017_inputs(path):
    """each test input of version 2017 gets only the one issue"""
    (issue,) = ades.validate_document(path).issues
    assert issue.rule == "version"


def test_sorted_by_line_and_truncated():
    rows = [ROW.replace("215.1", "999.1")] * 5
    report = ades.validate_document(HEAD + FIELDS + "".join(rows))
    lines = [i.source.line for i in report.issues]
    assert lines == sorted(lines) and len(lines) == 10  # two errors per bad ra
    short = ades.validate_document(HEAD + FIELDS + "".join(rows), max_reported_issues=3)
    assert short.issues == report.issues[:3]
    assert short.truncated and not report.truncated
    assert str(short).endswith("(3 of 10 issues reported)")
    assert (short.ok, short.error_count) == (False, 10)


# ----------------------------------------------------------------------
# one code path: the same errors as the command-line validators


def of_2022(paths):
    """the inputs of version 2022: for another version, validate_document()
    reports only the version"""
    return [p for p in readable(paths) if ades.read(p).version == "2022"]


@pytest.mark.parametrize("path", of_2022(XML_INPUTS), ids=lambda p: p.name)
@pytest.mark.parametrize("name", ["submit", "general"])
def test_xml_errors_are_those_of_the_validators(path, name):
    expected = valutility.check_schema(name, schema(name), adesutility.readXML(str(path)))
    report = ades.validate_document(path, name)
    xsd = [i for i in report.issues if i.rule == "xsd"]
    assert sorted((i.source.line, i.message) for i in xsd) == sorted(
        (e.line, e.message) for e in expected.errors)


@pytest.mark.parametrize("path", of_2022(PSV_INPUTS), ids=lambda p: p.name)
@pytest.mark.parametrize("name", ["submit", "general"])
def test_psv_errors_are_those_of_psvtoxml_then_the_validators(path, name, tmp_path):
    converted = tmp_path / "out.xml"
    try:
        psvtoxml.psvtoxml(str(path), str(converted))
    except ades.AdesError:
        pytest.skip("psvtoxml refuses what read() accepts: a byte-order mark")
    expected = valutility.check_schema(name, schema(name), adesutility.readXML(str(converted)))
    report = ades.validate_document(path, name)
    xsd = [i for i in report.issues if i.rule == "xsd"]
    assert sorted(i.message for i in xsd) == sorted(e.message for e in expected.errors)
    assert all(i.source.line is not None for i in xsd)


def test_schema_errors_carry_their_path(tmp_path, monkeypatch):
    """the results of the existing validators now also have the element's path"""
    from ades import valsubmit

    monkeypatch.chdir(tmp_path)
    result = valsubmit.valsubmit(str(BAD_DIR / "obs_multiple_errors.xml"), report=False)
    assert [(e.line, e.path) for _, e in result.errors] == [
        (47, "/ades/obsBlock/obsData/optical[1]/ra"),
        (47, "/ades/obsBlock/obsData/optical[1]/ra"),
        (61, "/ades/obsBlock/obsData/optical[1]/nStars"),
    ]
    assert result.errors[2][1].type == "SCHEMAV_CVC_DATATYPE_VALID_1_2_1"
    assert valutility.SchemaError(1, "m") == (1, "m", None, None)


# ----------------------------------------------------------------------
# decision 9: the XSD's rules, and only those


@pytest.mark.parametrize("fields, row", [
    ("mode|stn|obsTime|ra|dec|astCat", "CCD|F51|2023-07-06T00:17:43.77Z|215.1|-10.2|Gaia2"),
    ("permID|mode|stn|obsTime|ra|dec|astCat", "433|CCD|F51|2023-07-06T00:17:43.77Z|215.1||Gaia2"),
    ("permID|mode|stn|obsTime|obsCenter|deltaRA|rmsRA",
     "433|CCD|F51|2023-07-06T00:17:43.77Z|Jupiter|12.5|0.1"),
], ids=["no-identifier", "ra-without-dec", "half-offset-pair"])
@pytest.mark.parametrize("name", ["submit", "general"])
def test_rules_the_xsd_already_enforces(fields, row, name):
    """rules of decision 9 that the schema already checks: errors under both schemas"""
    report = ades.validate_document(HEAD + fields + "\n" + row + "\n", name)
    assert not report.ok
    assert {i.rule for i in report.issues} == {"xsd"}
    assert {i.source.line for i in report.issues} == {15}


def test_validity_does_not_depend_on_how_many_issues_are_reported():
    text = (HEAD + GENERAL_FIELDS + general_row("a1")
            + general_row("b2").replace("215.1", "999.1")
            + general_row("c3").replace("-10.2", "-91.0"))
    full = ades.validate_document(text, "general")
    assert len(full.issues) == 3  # two for the ra, one for the dec
    for limit in (None, 1, 2, 3, 4):
        report = ades.validate_document(text, "general", max_reported_issues=limit)
        assert (report.ok, bool(report)) == (False, False)
        assert report.error_count == 3
        assert report.truncated == (limit is not None and limit < 3)
        assert report.issues == full.issues[:limit]


def test_duplicate_obsid_is_not_checked():
    """obsID must be unique across all observations, and the MPC assigns
    it.  So a rule that obsID is unique in a file is not part of ADES (#103
    decision 9)"""
    text = HEAD + GENERAL_FIELDS + general_row("a1") + general_row("a1")
    assert ades.validate_document(text, "general").issues == ()


def test_report_is_immutable():
    report = ades.validate_document(HEAD + FIELDS + ROW.replace("215.1", "999.1"))
    assert isinstance(report.issues, tuple)
    with pytest.raises(AttributeError):
        report.ok = True
    with pytest.raises(AttributeError):
        report.issues.clear()
    import dataclasses
    with pytest.raises(dataclasses.FrozenInstanceError):
        report.issues[0].message = "fine"


@pytest.mark.parametrize("xml, path, field", [
    ('<ades version="2022" xmlns:foo="urn:x"><obsBlock><obsContext/><obsData>'
     "<optical><foo:ra>1</foo:ra></optical></obsData></obsBlock></ades>",
     "/ades/obsBlock/obsData/optical/foo:ra", "{urn:x}ra"),
    ('<ades version="2022"><obsBlock><obsContext/><obsData>'
     '<optical><ra xmlns="urn:y">1</ra></optical></obsData></obsBlock></ades>',
     "/ades/obsBlock/obsData/optical/*", "{urn:y}ra"),
], ids=["prefixed", "default-namespace"])
def test_namespaced_elements_are_located(xml, path, field):
    issue = [i for i in ades.validate_document(xml).issues if i.path == path][0]
    assert (issue.field, issue.value, issue.record) == (field, "1", 1)


def test_paths_are_lxmls():
    """the path index gives the same path as getpath(), for every element of every input"""
    for path in readable(XML_INPUTS + PSV_INPUTS):
        tree = ades.read(path).tree
        paths = validator._Paths(tree)
        for element in tree.iter():
            if isinstance(element.tag, str):
                expected = tree.getpath(element)
                assert paths.path_of(element) == expected
                assert paths.find(expected) == (element, True)


def test_many_issues_are_linear():
    """20,000 errors: much faster than a search whose time grows as n squared"""
    import time

    n = 20000
    doc = ades.read(HEAD + FIELDS + ROW.replace("-10.2", "-91.0") * n)
    start = time.perf_counter()
    report = ades.validate_document(doc, "general")
    elapsed = time.perf_counter() - start
    assert report.error_count >= n
    assert elapsed < 20


# ----------------------------------------------------------------------
# names


def test_ades_validate_is_still_the_validate_module(tmp_path, monkeypatch):
    import ades.validate as module
    from ades import validate

    assert validate is module
    assert not callable(module)
    monkeypatch.chdir(tmp_path)
    result = validate.validate(str(TESTS_DIR.parent / "xsd" / "submit.xsd"),
                               str(INPUT_DIR / "obs_v2022.xml"), report=False)
    assert result.ok


def test_package_exports():
    assert ades.validate_document is validator.validate_document
    assert ades.Issue is validator.Issue
    assert ades.ValidationReport is validator.ValidationReport
    with pytest.raises(AttributeError):
        ades.no_such_thing


# ----------------------------------------------------------------------
# threads


def test_concurrent_validation():
    texts = [HEAD + FIELDS + ROW.replace("215.1", "{}.5".format(300 + 10 * n)) for n in range(8)]
    expected = [[str(i) for i in ades.validate_document(text).issues] for text in texts]
    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(
            lambda n: [str(i) for i in ades.validate_document(texts[n % 8]).issues], range(200)))
    assert results == [expected[n % 8] for n in range(200)]
    assert any(expected) and not all(expected)


def test_an_issue_value_continues_after_a_comment():
    text = (pathlib.Path(__file__).parent / "input" / "obs_v2022.xml").read_text()
    text = text.replace("<ra>325.589699</ra>", "<ra>3<!-- c -->99.5</ra>")
    (issue,) = [i for i in ades.validate_document(text, "general").issues if i.field == "ra"]
    assert issue.value == "399.5"
