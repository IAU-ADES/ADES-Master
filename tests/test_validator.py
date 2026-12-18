"""ades.validate(): in-memory validation (#103 step 3)"""

import datetime
import pathlib
from concurrent.futures import ThreadPoolExecutor

import pytest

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


def readable_xml_inputs():
    paths = []
    for path in sorted(INPUT_DIR.glob("*.xml")) + sorted(BAD_DIR.glob("*.xml")):
        try:
            ades.read(path)
        except ades.AdesError:
            continue
        paths.append(path)
    return paths


def readable_psv_inputs():
    paths = []
    for path in sorted(INPUT_DIR.glob("*.psv")) + sorted(BAD_DIR.glob("*.psv")):
        try:
            ades.read(path)
        except ades.AdesError:
            continue
        paths.append(path)
    return paths


# ----------------------------------------------------------------------
# the report


@pytest.mark.parametrize("name", ["submit", "general"])
def test_valid_psv(name):
    report = ades.validate(VALID, name)
    assert report.ok and bool(report)
    assert report.issues == [] and report.errors == [] and report.warnings == []
    assert report.schema == name
    assert str(report) == ""


@pytest.mark.parametrize("name", ["submit", "general"])
def test_valid_xml(name):
    report = ades.validate(INPUT_DIR / "obs_v2022.xml", name)
    assert report.ok, str(report)


def test_takes_a_document_or_what_read_takes():
    doc = ades.read(VALID)
    for document in (doc, VALID, VALID.encode(), INPUT_DIR / "obs_v2022.xml"):
        assert ades.validate(document).ok
    assert ades.validate(doc).document is doc


def test_unreadable_document_raises():
    with pytest.raises(ades.AdesError):
        ades.validate(BAD_DIR / "doctype.xml")


def test_bad_arguments():
    with pytest.raises(ValueError, match="schema"):
        ades.validate(VALID, "strict")
    with pytest.raises(ValueError, match="max_issues"):
        ades.validate(VALID, max_issues=0)
    with pytest.raises(ValueError, match="earliest"):
        ades.validate(VALID, earliest="last year")


def test_nothing_is_printed_or_written(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    ades.validate(BAD_DIR / "obs_multiple_errors.xml")
    ades.validate(HEAD + FIELDS + ROW.replace("215.1", "999.1"))
    assert capsys.readouterr() == ("", "")
    assert list(tmp_path.iterdir()) == []


# ----------------------------------------------------------------------
# every error, located in the file the user wrote


def test_every_error_is_reported():
    report = ades.validate(BAD_DIR / "obs_multiple_errors.xml")
    assert [(i.field, i.value, i.record, i.source.line) for i in report.issues] == [
        ("ra", "999.589699", 1, 47),
        ("ra", "999.589699", 1, 47),
        ("nStars", "abc", 1, 61),
    ]
    assert all(i.rule == "xsd" and i.severity == "error" for i in report.issues)
    assert report.issues[0].path == "/ades/obsBlock/obsData/optical[1]/ra"
    assert str(report.issues[2]).startswith("record 1, line 61: Element 'nStars'")


def test_psv_field_errors_are_on_their_data_line():
    rows = [ROW, ROW.replace("215.1", "999.1"), ROW, ROW.replace("-10.2", "-91.0")]
    report = ades.validate(HEAD + FIELDS + "".join(rows))
    located = [(i.field, i.value, i.record, i.source.line, i.source.header_line)
               for i in report.issues]
    assert ("ra", "999.1", 2, 16, 14) in located
    assert ("dec", "-91.0", 4, 18, 14) in located
    assert {line for _, _, _, line, _ in located} == {16, 18}
    assert str(report.issues[0]).startswith("line 16: Element 'ra'")


def test_psv_lines_past_65535():
    text = HEAD + FIELDS + ROW * 70000 + ROW.replace("215.1", "999.1")
    (issue, *rest) = ades.validate(text).issues
    assert issue.source.line == 15 + 70000
    assert issue.record == 70001


def test_psv_missing_field_is_on_the_record_with_its_header():
    """a required value left empty: the record lacks the field"""
    text = HEAD + FIELDS + ROW + ROW.replace("|Gaia2", "|")
    (issue,) = ades.validate(text).issues
    assert issue.field == "optical"
    assert issue.value is None
    assert (issue.source.line, issue.source.header_line, issue.record) == (16, 14, 2)
    assert "astCat" in issue.message


def test_psv_context_errors_are_on_the_context_lines():
    text = "# version=2022\n# observatory\n! mpcCode F51\n" + FIELDS + ROW
    (issue,) = ades.validate(text).issues
    assert issue.field == "obsContext"
    assert issue.record is None
    assert issue.source.line == 2

    text = HEAD.replace("! aperture 2.2", "! aperture big") + FIELDS + ROW
    (issue,) = ades.validate(text).issues
    assert (issue.field, issue.value, issue.source.line) == ("aperture", "big", 12)


def test_whole_document_error():
    text = VALID.replace("# version=2022", "# version=2017")
    (issue,) = ades.validate(text).issues
    assert (issue.field, issue.path, issue.source.line) == ("ades", "/ades", 1)
    assert "'2017'" in issue.message


def test_sorted_by_line_and_truncated():
    rows = [ROW.replace("215.1", "999.1")] * 5
    report = ades.validate(HEAD + FIELDS + "".join(rows))
    lines = [i.source.line for i in report.issues]
    assert lines == sorted(lines) and len(lines) == 10  # two errors per bad ra
    short = ades.validate(HEAD + FIELDS + "".join(rows), max_issues=3)
    assert short.issues == report.issues[:3]
    assert short.truncated and not report.truncated
    assert str(short).endswith("(stopped after 3 issues)")


# ----------------------------------------------------------------------
# one code path: the same errors as the command-line validators


@pytest.mark.parametrize("path", readable_xml_inputs(), ids=lambda p: p.name)
@pytest.mark.parametrize("name", ["submit", "general"])
def test_xml_errors_are_those_of_the_validators(path, name):
    expected = valutility.check_schema(name, schema(name), adesutility.readXML(str(path)))
    report = ades.validate(path, name)
    xsd = [i for i in report.issues if i.rule == "xsd"]
    assert sorted((i.source.line, i.message) for i in xsd) == sorted(
        (e.line, e.message) for e in expected.errors)


@pytest.mark.parametrize("path", readable_psv_inputs(), ids=lambda p: p.name)
@pytest.mark.parametrize("name", ["submit", "general"])
def test_psv_errors_are_those_of_psvtoxml_then_the_validators(path, name, tmp_path):
    converted = tmp_path / "out.xml"
    try:
        psvtoxml.psvtoxml(str(path), str(converted))
    except ades.AdesError:
        pytest.skip("psvtoxml refuses what read() accepts: a byte-order mark")
    expected = valutility.check_schema(name, schema(name), adesutility.readXML(str(converted)))
    report = ades.validate(path, name)
    xsd = [i for i in report.issues if i.rule == "xsd"]
    assert sorted(i.message for i in xsd) == sorted(e.message for e in expected.errors)
    assert all(i.source.line is not None for i in xsd)


def test_schema_errors_carry_their_path(tmp_path, monkeypatch):
    """the existing validators' results gain the element's path"""
    from ades import valsubmit

    monkeypatch.chdir(tmp_path)
    result = valsubmit.valsubmit(str(BAD_DIR / "obs_multiple_errors.xml"), report=False)
    assert [(e.line, e.path) for _, e in result.errors] == [
        (47, "/ades/obsBlock/obsData/optical[1]/ra"),
        (47, "/ades/obsBlock/obsData/optical[1]/ra"),
        (61, "/ades/obsBlock/obsData/optical[1]/nStars"),
    ]
    assert valutility.SchemaError(1, "m") == (1, "m", None)


# ----------------------------------------------------------------------
# checks beyond the XSD (decision 9)


def test_duplicate_obsid_is_a_warning_under_general():
    text = HEAD + GENERAL_FIELDS + general_row("a1") + general_row("b2") + general_row("a1")
    report = ades.validate(text, "general")
    (issue,) = report.issues
    assert (issue.rule, issue.severity, issue.field, issue.value) == (
        "duplicate-obsID", "warning", "obsID", "a1")
    assert (issue.record, issue.source.line) == (3, 17)
    assert issue.message == "obsID a1 is also that of record 1"
    assert str(issue) == "line 17: warning: obsID a1 is also that of record 1"
    assert report.ok and report.warnings == [issue]


def test_obsid_under_submit_is_an_xsd_error_only():
    text = HEAD + GENERAL_FIELDS + general_row("a1") + general_row("a1")
    report = ades.validate(text, "submit")
    assert {i.rule for i in report.issues} == {"xsd"}
    assert [i.source.line for i in report.issues] == [15, 16]


@pytest.fixture
def now(monkeypatch):
    fixed = datetime.datetime(2025, 1, 1, tzinfo=datetime.timezone.utc)
    monkeypatch.setattr(validator, "_now", lambda: fixed)
    return fixed


@pytest.mark.parametrize("name, severity", [("submit", "error"), ("general", "warning")])
def test_obstime_in_the_future(now, name, severity):
    future = ROW.replace("2023-07-06T00:17:43.77Z", "2025-01-01T00:00:00.5Z")
    report = ades.validate(HEAD + FIELDS + ROW + future, name)
    (issue,) = report.issues
    assert (issue.rule, issue.severity, issue.source.line) == ("obsTime-future", severity, 16)
    assert report.ok == (severity == "warning")


@pytest.mark.parametrize("earliest", [
    "2023-07-06T00:17:43.78Z",
    datetime.datetime(2023, 7, 6, 0, 17, 43, 780000),
    datetime.datetime(2023, 7, 6, 0, 17, 43, 780000, tzinfo=datetime.timezone.utc),
])
def test_obstime_too_early(now, earliest):
    (issue,) = ades.validate(VALID, earliest=earliest).issues[:1]
    assert issue.rule == "obsTime-too-early"
    assert issue.message == (
        "obsTime 2023-07-06T00:17:43.77Z is earlier than 2023-07-06T00:17:43Z")
    assert ades.validate(VALID, earliest="2023-07-06T00:17:43.77Z").ok


def test_obstime_malformed_is_left_to_the_xsd(now):
    bad = ROW.replace("2023-07-06T00:17:43.77Z", "2023-02-30T00:00:00Z")
    report = ades.validate(HEAD + FIELDS + bad, earliest="2000-01-01T00:00:00Z")
    assert {i.rule for i in report.issues} == {"xsd"}


@pytest.mark.parametrize("fields, row", [
    ("mode|stn|obsTime|ra|dec|astCat", "CCD|F51|2023-07-06T00:17:43.77Z|215.1|-10.2|Gaia2"),
    ("permID|mode|stn|obsTime|ra|dec|astCat", "433|CCD|F51|2023-07-06T00:17:43.77Z|215.1||Gaia2"),
    ("permID|mode|stn|obsTime|obsCenter|deltaRA|rmsRA",
     "433|CCD|F51|2023-07-06T00:17:43.77Z|Jupiter|12.5|0.1"),
], ids=["no-identifier", "ra-without-dec", "half-offset-pair"])
@pytest.mark.parametrize("name", ["submit", "general"])
def test_rules_the_xsd_already_enforces(fields, row, name):
    """decision 9 rules the schema enforces: errors under both schemas"""
    report = ades.validate(HEAD + fields + "\n" + row + "\n", name)
    assert not report.ok
    assert {i.rule for i in report.issues} == {"xsd"}
    assert {i.source.line for i in report.issues} == {15}


def test_check_names():
    assert set(validator.CHECKS) == {"duplicate-obsID", "obsTime"}


# ----------------------------------------------------------------------
# the name ades.validate


def test_ades_validate_is_also_the_validate_module(tmp_path, monkeypatch):
    import ades.validate as module
    from ades import validate

    assert validate is module is ades.validate
    assert validate(VALID).ok
    monkeypatch.chdir(tmp_path)
    # the validate.py command's function is unchanged
    result = validate.validate(str(TESTS_DIR.parent / "xsd" / "submit.xsd"),
                               str(INPUT_DIR / "obs_v2022.xml"), report=False)
    assert result.ok


def test_package_exports():
    assert ades.Issue is validator.Issue
    assert ades.ValidationReport is validator.ValidationReport
    with pytest.raises(AttributeError):
        ades.no_such_thing


# ----------------------------------------------------------------------
# threads


def test_concurrent_validation():
    texts = [HEAD + FIELDS + ROW.replace("215.1", "{}.5".format(300 + 10 * n)) for n in range(8)]
    expected = [[str(i) for i in ades.validate(text).issues] for text in texts]
    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(
            lambda n: [str(i) for i in ades.validate(texts[n % 8]).issues], range(200)))
    assert results == [expected[n % 8] for n in range(200)]
    assert any(expected) and not all(expected)
