"""ades.validate_document(): in-memory validation (#103 step 3)"""

import datetime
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


# The test inputs read() refuses; every other input is validated below.  A
# reader regression that refused more would fail test_unreadable_inputs
# rather than silently test fewer files.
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
    assert report.issues == () and report.errors == () and report.warnings == ()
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
    with pytest.raises(ValueError, match="unknown checks"):
        ades.validate_document(VALID, checks=["obsTime"])
    with pytest.raises(TypeError, match="iterable"):
        ades.validate_document(VALID, checks="duplicate-obsID")
    with pytest.raises(TypeError, match="as_of"):
        ades.validate_document(VALID, as_of=1700000000)
    with pytest.raises(ValueError, match="earliest"):
        ades.validate_document(VALID, earliest="last year")


def test_nothing_is_printed_or_written(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    ades.validate_document(BAD_DIR / "obs_multiple_errors.xml")
    ades.validate_document(HEAD + FIELDS + ROW.replace("215.1", "999.1"))
    assert capsys.readouterr() == ("", "")
    assert list(tmp_path.iterdir()) == []


# ----------------------------------------------------------------------
# every error, located in the file the user wrote


def test_every_error_is_reported():
    report = ades.validate_document(BAD_DIR / "obs_multiple_errors.xml")
    assert [(i.field, i.value, i.record, i.source.line) for i in report.issues] == [
        ("ra", "999.589699", 1, 47),
        ("ra", "999.589699", 1, 47),
        ("nStars", "abc", 1, 61),
    ]
    assert all(i.rule == "xsd" and i.severity == "error" for i in report.issues)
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
    """a required value left empty: the record lacks the field"""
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
    report = ades.validate_document(text, checks=tuple(ades.validator.CHECKS))
    (issue,) = report.issues  # not the 2022 schema's errors, nor the bad ra
    assert (issue.rule, issue.code, issue.severity) == ("version", "ADES_VERSION", "error")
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
    """the test inputs of version 2017 each get the one issue"""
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
    assert (short.ok, short.error_count, short.warning_count) == (False, 10, 0)


# ----------------------------------------------------------------------
# one code path: the same errors as the command-line validators


def of_2022(paths):
    """those of version 2022: for another version, validate_document()
    reports the version alone"""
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
    """the existing validators' results gain the element's path"""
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
# checks beyond the XSD (decision 9)


def test_duplicate_obsid_is_a_warning_under_general():
    text = HEAD + GENERAL_FIELDS + general_row("a1") + general_row("b2") + general_row("a1")
    report = ades.validate_document(text, "general")
    (issue,) = report.issues
    assert (issue.rule, issue.code, issue.severity, issue.field, issue.value) == (
        "duplicate-obsID", "duplicate-obsID", "warning", "obsID", "a1")
    assert issue.path == "/ades/obsBlock/obsData/optical[3]/obsID"
    assert (issue.record, issue.source.line) == (3, 17)
    assert issue.message == "obsID a1 is also that of record 1"
    assert str(issue) == "line 17: warning: obsID a1 is also that of record 1"
    assert report.ok and report.warnings == (issue,)


def test_obsid_under_submit_is_an_xsd_error_only():
    text = HEAD + GENERAL_FIELDS + general_row("a1") + general_row("a1")
    report = ades.validate_document(text, "submit")
    assert {i.rule for i in report.issues} == {"xsd"}
    assert [i.source.line for i in report.issues] == [15, 16]


AS_OF = "2025-01-01T00:00:00Z"
FUTURE = ["obsTime-future"]
EARLY = ["obsTime-too-early"]


@pytest.fixture
def now(monkeypatch):
    fixed = datetime.datetime(2025, 1, 1, tzinfo=datetime.timezone.utc)
    monkeypatch.setattr(validator, "_now", lambda: fixed)
    return fixed


@pytest.mark.parametrize("name, severity", [("submit", "error"), ("general", "warning")])
def test_obstime_in_the_future(now, name, severity):
    future = ROW.replace("2023-07-06T00:17:43.77Z", "2025-01-01T00:00:00.5Z")
    assert ades.validate_document(HEAD + FIELDS + ROW + future, name).ok  # not by default
    report = ades.validate_document(HEAD + FIELDS + ROW + future, name, checks=FUTURE)
    (issue,) = report.issues
    assert (issue.rule, issue.severity, issue.source.line) == ("obsTime-future", severity, 16)
    assert issue.message == ("obsTime 2025-01-01T00:00:00.5Z is later than "
                             "2025-01-01T00:00:00Z")
    assert report.ok == (severity == "warning")


def test_as_of_makes_validation_reproducible():
    text = HEAD + FIELDS + ROW
    assert ades.validate_document(text, as_of="2023-07-06T00:17:43.77Z", checks=FUTURE).ok
    (issue,) = ades.validate_document(text, as_of="2023-07-06T00:17:43.76Z",
                                      checks=FUTURE).issues
    assert issue.rule == "obsTime-future"
    plus_two = datetime.timezone(datetime.timedelta(hours=2))
    as_of = datetime.datetime(2023, 7, 6, 2, 17, 43, 760000, plus_two)
    (issue,) = ades.validate_document(text, as_of=as_of, checks=FUTURE).issues
    assert issue.message.endswith("is later than 2023-07-06T00:17:43.76Z")


@pytest.mark.parametrize("earliest", [
    "2023-07-06T00:17:43.78Z",
    datetime.datetime(2023, 7, 6, 0, 17, 43, 780000),
    datetime.datetime(2023, 7, 6, 0, 17, 43, 780000, tzinfo=datetime.timezone.utc),
    datetime.datetime(2023, 7, 5, 19, 17, 43, 780000,
                      tzinfo=datetime.timezone(datetime.timedelta(hours=-5))),
], ids=["str", "naive", "utc", "minus-5h"])
def test_obstime_too_early(now, earliest):
    assert ades.validate_document(VALID, earliest=earliest).ok  # not by default
    (issue,) = ades.validate_document(VALID, earliest=earliest, checks=EARLY).issues[:1]
    assert issue.rule == "obsTime-too-early"
    assert issue.message == (
        "obsTime 2023-07-06T00:17:43.77Z is earlier than 2023-07-06T00:17:43.78Z")
    assert ades.validate_document(VALID, earliest="2023-07-06T00:17:43.77Z", checks=EARLY).ok


def test_obstime_malformed_is_left_to_the_xsd(now):
    bad = ROW.replace("2023-07-06T00:17:43.77Z", "2023-02-30T00:00:00Z")
    report = ades.validate_document(HEAD + FIELDS + bad, earliest="2000-01-01T00:00:00Z",
                                    checks=tuple(validator.CHECKS))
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
    report = ades.validate_document(HEAD + fields + "\n" + row + "\n", name)
    assert not report.ok
    assert {i.rule for i in report.issues} == {"xsd"}
    assert {i.source.line for i in report.issues} == {15}


def test_checks():
    assert dict(validator.CHECKS) == {
        "duplicate-obsID": "standard",
        "obsTime-future": "policy",
        "obsTime-too-early": "policy",
    }
    with pytest.raises(TypeError):
        validator.CHECKS["mine"] = "policy"


def test_choosing_checks():
    text = (HEAD + GENERAL_FIELDS + general_row("a1")
            + general_row("a1", "2093-01-01T00:00:00Z"))
    def rules(**kwargs):
        report = ades.validate_document(text, "general", **kwargs)
        return [i.rule for i in report.issues], report.checks
    assert rules() == (["duplicate-obsID"], ("duplicate-obsID",))  # standard only
    assert rules(checks=tuple(validator.CHECKS)) == (
        ["duplicate-obsID", "obsTime-future"], tuple(validator.CHECKS))
    assert rules(checks=()) == ([], ())
    assert rules(checks=["obsTime-future"]) == (["obsTime-future"], ("obsTime-future",))
    standard = [name for name, kind in validator.CHECKS.items() if kind == "standard"]
    assert rules(checks=standard) == (["duplicate-obsID"], ("duplicate-obsID",))


def test_validity_does_not_depend_on_how_many_issues_are_reported():
    """an early warning and a later error: truncating to the warning must not
    make the document valid"""
    text = (HEAD + GENERAL_FIELDS + general_row("a1") + general_row("a1")
            + general_row("b2").replace("215.1", "999.1"))
    full = ades.validate_document(text, "general")
    assert [i.severity for i in full.issues] == ["warning", "error", "error"]
    for limit in (None, 1, 2, 3, 4):
        report = ades.validate_document(text, "general", max_reported_issues=limit)
        assert (report.ok, bool(report)) == (False, False)
        assert (report.error_count, report.warning_count) == (2, 1)
        assert report.truncated == (limit is not None and limit < 3)
        assert report.issues == full.issues[:limit]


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
    issue = [i for i in ades.validate_document(xml, checks=()).issues if i.path == path][0]
    assert (issue.field, issue.value, issue.record) == (field, "1", 1)


def test_paths_are_lxmls():
    """the path index gives what getpath() does, for every element of every input"""
    for path in readable(XML_INPUTS + PSV_INPUTS):
        tree = ades.read(path).tree
        paths = validator._Paths(tree)
        for element in tree.iter():
            if isinstance(element.tag, str):
                expected = tree.getpath(element)
                assert paths.path_of(element) == expected
                assert paths.find(expected) == (element, True)


@pytest.mark.parametrize("kind", ["duplicate-obsID", "obsTime-future", "xsd"])
def test_many_issues_are_linear(kind):
    """20,000 issues of each kind: well under the time of a quadratic search"""
    import time

    n = 20000
    if kind == "duplicate-obsID":
        text = HEAD + GENERAL_FIELDS + general_row("same") * n
    elif kind == "obsTime-future":
        text = HEAD + FIELDS + ROW.replace("2023-", "2093-") * n
    else:
        text = HEAD + FIELDS + ROW.replace("-10.2", "-91.0") * n
    doc = ades.read(text)
    start = time.perf_counter()
    report = ades.validate_document(doc, "general", checks=tuple(validator.CHECKS))
    elapsed = time.perf_counter() - start
    assert report.error_count + report.warning_count >= n - 1
    assert elapsed < 20


# ----------------------------------------------------------------------
# times are compared exactly: leap seconds, 24:00:00 and every digit


def test_time_keys_order_every_ades_time_exactly():
    from ades._time import key_of, time_key

    times = [
        "2016-12-31T23:59:59Z",
        "2016-12-31T23:59:59.999999Z",
        "2016-12-31T23:59:59.9999991Z",
        "2016-12-31T23:59:60Z",
        "2016-12-31T23:59:60.5Z",
        "2016-12-31T23:59:60.9Z",
        "2016-12-31T24:00:00Z",
        "2017-01-01T00:00:00.0000001Z",
    ]
    keys = [time_key(t) for t in times]
    assert keys == sorted(keys) and len(set(keys)) == len(keys)
    assert time_key("2016-12-31T24:00:00Z") == time_key("2017-01-01T00:00:00Z")
    utc = datetime.timezone.utc
    assert key_of(datetime.datetime(2016, 12, 31, 23, 59, 59, 999999, utc)) == keys[1]
    assert time_key("2016-12-31T24:00:01Z") is None
    last = [time_key("9999-12-31T23:59:59.999999Z"), time_key("9999-12-31T23:59:60.5Z"),
            time_key("9999-12-31T24:00:00Z")]
    assert last == sorted(last) and len(set(last)) == 3
    assert time_key("9999-12-31T24:00:00Z") > key_of(datetime.datetime.max)


@pytest.mark.parametrize("obs_time, as_of, future", [
    ("2016-12-31T23:59:60.5Z", "2016-12-31T23:59:59.999999Z", True),
    ("2016-12-31T23:59:60.5Z", "2017-01-01T00:00:00Z", False),
    ("2016-12-31T23:59:59.9999991Z", "2016-12-31T23:59:59.999999Z", True),
    ("2016-12-31T23:59:59.9999990Z", "2016-12-31T23:59:59.999999Z", False),
    ("2016-12-31T24:00:00Z", "2016-12-31T23:59:59.999999Z", True),
    ("2016-12-31T24:00:00Z", "2017-01-01T00:00:00Z", False),
    # the end of the last day a datetime holds, which xsd:dateTime allows
    ("9999-12-31T24:00:00Z", "9999-12-31T23:59:59.999999Z", True),
    ("9999-12-31T23:59:59.999999Z", "9999-12-31T23:59:59.999999Z", False),
])
def test_obstime_checks_compare_exactly(obs_time, as_of, future):
    """leap seconds, midnight at 24:00:00 and fractions finer than a
    microsecond are compared, not skipped or rounded"""
    from ades._time import time_key

    text = HEAD + FIELDS + ROW.replace("2023-07-06T00:17:43.77Z", obs_time)
    def rules(**kwargs):  # a 7-digit fraction is also an XSD error, but for a leap second
        return {i.rule for i in ades.validate_document(text, "general", **kwargs).issues}
    assert ("obsTime-future" in rules(as_of=as_of, checks=FUTURE)) == future
    assert ("obsTime-too-early" in rules(earliest=as_of, checks=EARLY)) == (
        time_key(obs_time) < time_key(as_of))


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
