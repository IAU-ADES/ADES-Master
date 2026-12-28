"""ades.validate_document(): in-memory validation (#103 step 3)"""

import dataclasses
import pathlib
import types
from concurrent.futures import ThreadPoolExecutor

import pytest

import ades
from ades import adesutility, psvtoxml, valsubmit, validator, valutility

INPUT_DIR = pathlib.Path(__file__).resolve().parent / "input"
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
BAD_RA = ROW.replace("215.1", "999.1")  # two schema errors
VALID = HEAD + FIELDS + ROW + ROW

SCHEMAS = pytest.mark.parametrize("schema", ["submit", "general"])

# Every test input that read() accepts, by version.  test_unreadable_inputs
# fails if read() starts to refuse more of them.
UNREADABLE = {"doctype.xml", "empty.xml", "empty.psv",
              "fail_headers.psv", "too_many_fields.psv", "dup_field.psv"}
INPUTS = sorted(p for d in (INPUT_DIR, BAD_DIR) for p in d.glob("*.[xp]*") if p.suffix in (".xml", ".psv"))
READABLE = [p for p in INPUTS if p.name not in UNREADABLE]
OF_2022 = [p for p in READABLE if ades.read(p).version == "2022"]


def name_of(path):
    return path.name


def issues(document, schema="submit", **kwargs):
    return ades.validate_document(document, schema, **kwargs).issues


def test_unreadable_inputs():
    for path in INPUTS:
        if path.name in UNREADABLE:
            with pytest.raises(ades.AdesError):
                ades.validate_document(path)
        else:
            ades.read(path)


# ----------------------------------------------------------------------
# the report


@SCHEMAS
def test_valid_documents(schema):
    doc = ades.read(VALID)
    for document in (doc, VALID, VALID.encode(), INPUT_DIR / "obs_v2022.xml"):
        report = ades.validate_document(document, schema)
        assert report.ok and report
        assert (report.schema, report.issues, report.error_count, str(report)) == (schema, (), 0, "")
    assert ades.validate_document(doc).document is doc


def test_bad_arguments():
    with pytest.raises(ValueError, match="schema"):
        ades.validate_document(VALID, "strict")
    with pytest.raises(ValueError, match="max_reported_issues"):
        ades.validate_document(VALID, max_reported_issues=0)


def test_nothing_is_printed_or_written(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert issues(BAD_DIR / "obs_multiple_errors.xml")
    assert capsys.readouterr() == ("", "")
    assert list(tmp_path.iterdir()) == []


def test_report_is_immutable():
    report = ades.validate_document(HEAD + FIELDS + BAD_RA)
    assert isinstance(report.issues, tuple)
    for target, name in ((report, "ok"), (report.issues[0], "message")):
        with pytest.raises(dataclasses.FrozenInstanceError):
            setattr(target, name, None)


@pytest.mark.parametrize("limit", [None, 1, 3, 10, 11])
def test_max_reported_issues_limits_only_the_list(limit):
    text = HEAD + FIELDS + BAD_RA * 5
    everything = issues(text)
    assert [i.source.line for i in everything] == [n for n in range(15, 20) for _ in range(2)]
    report = ades.validate_document(text, max_reported_issues=limit)
    assert (report.ok, report.error_count) == (False, 10)
    assert report.issues == everything[:limit]
    assert report.truncated == (limit in (1, 3))
    assert str(report).endswith("({} of 10 issues reported)".format(limit)) == report.truncated


# ----------------------------------------------------------------------
# every error, with its place in the file that the user wrote


def test_every_xml_error():
    found = issues(BAD_DIR / "obs_multiple_errors.xml")
    assert [(i.rule, i.code, i.field, i.value, i.record, i.source.line) for i in found] == [
        ("xsd", "SCHEMAV_CVC_MAXEXCLUSIVE_VALID", "ra", "999.589699", 1, 47),
        ("xsd", "SCHEMAV_CVC_PATTERN_VALID", "ra", "999.589699", 1, 47),
        ("xsd", "SCHEMAV_CVC_DATATYPE_VALID_1_2_1", "nStars", "abc", 1, 61),
    ]
    assert found[0].path == "/ades/obsBlock/obsData/optical[1]/ra"
    assert str(found[2]).startswith("record 1, line 61: Element 'nStars'")


@pytest.mark.parametrize("text, field, value, record, line, header_line", [
    (HEAD + FIELDS + ROW + BAD_RA, "ra", "999.1", 2, 16, 14),
    # a required value left empty: the record does not have the field
    (HEAD + FIELDS + ROW + ROW.replace("|Gaia2", "|"), "optical", None, 2, 16, 14),
    (VALID.replace("aperture 2.2", "aperture big"), "aperture", "big", None, 12, None),
    ("# version=2022\n# observatory\n! mpcCode F51\n" + FIELDS + ROW,
     "obsContext", None, None, 2, None),
    # lxml's own line numbers stop at 65535
    (HEAD + FIELDS + ROW * 70000 + BAD_RA, "ra", "999.1", 70001, 70015, 14),
], ids=["value", "missing-field", "context-value", "missing-section", "large-file"])
def test_psv_errors_are_on_psv_lines(text, field, value, record, line, header_line):
    issue = issues(text)[0]
    assert (issue.field, issue.value, issue.record) == (field, value, record)
    assert (issue.source.line, issue.source.header_line) == (line, header_line)
    assert str(issue) == "line {}: {}".format(line, issue.message)


@pytest.mark.parametrize("xml, field, value, path", [
    ("<ra>3<!-- c -->99.5</ra>", "ra", "399.5", "ra"),  # the text continues after a comment
    ('<ra unit="deg">1</ra>', "ra", "1", "ra"),
    ('<foo:ra xmlns:foo="urn:x">1</foo:ra>', "{urn:x}ra", "1", "foo:ra"),
    ('<ra xmlns="urn:y">1</ra>', "{urn:y}ra", "1", "*"),
])
def test_unusual_elements_are_located(xml, field, value, path):
    xml = ('<ades version="2022"><obsBlock><obsContext/><obsData><optical>{}</optical>'
           "</obsData></obsBlock></ades>").format(xml)
    assert (field, value, 1, "/ades/obsBlock/obsData/optical/" + path) in [
        (i.field, i.value, i.record, i.path) for i in issues(xml)]


def test_paths_are_those_of_lxml():
    namespaces = ('<ades><a/><a xmlns="urn:x"/><p:a xmlns:p="urn:y"/><p:a xmlns:p="urn:y"/><b/>'
                  '<b xmlns="urn:x"><c/><c/></b></ades>')
    for source in (namespaces, *READABLE):
        tree = ades.read(source).tree
        assert validator.element_paths(tree) == {e: tree.getpath(e) for e in tree.iter("*")}


# ----------------------------------------------------------------------
# versions


def test_another_version_is_one_clear_issue():
    (issue,) = issues(VALID.replace("=2022", "=2017").replace("215.1", "999.1"))
    assert (issue.rule, issue.code, issue.field, issue.value, issue.path, issue.source.line) == (
        "version", "ADES_VERSION", "ades", "2017", "/ades", 1)
    assert issue.message == "version 2017: this package validates ADES 2022 only"
    (issue,) = issues("<ades/>")
    assert issue.message == "the <ades> element has no version: this package validates ADES 2022 only"
    assert validator.versions() == ("2022",)


# ----------------------------------------------------------------------
# the same errors as the command-line validators, and only those


@pytest.mark.parametrize("path", OF_2022, ids=name_of)
def test_errors_are_those_of_the_validators(path, tmp_path):
    xml = path
    if path.suffix == ".psv":
        xml = tmp_path / "out.xml"
        try:
            psvtoxml.psvtoxml(str(path), str(xml))
        except ades.AdesError:
            pytest.skip("psvtoxml refuses what read() accepts: a byte-order mark")
    for schema in validator.SCHEMAS:
        expected = valutility.check_schema(
            schema, adesutility.getSchema(schema), adesutility.readXML(str(xml))).errors
        found = issues(path, schema)
        assert sorted(i.message for i in found) == sorted(e.message for e in expected)
        if path.suffix == ".xml":
            assert sorted(i.source.line for i in found) == sorted(e.line for e in expected)


@pytest.mark.parametrize("fields, row", [
    ("mode|stn|obsTime|ra|dec|astCat", "CCD|F51|2023-07-06T00:17:43.77Z|215.1|-10.2|Gaia2"),
    ("permID|mode|stn|obsTime|ra|dec|astCat", "433|CCD|F51|2023-07-06T00:17:43.77Z|215.1||Gaia2"),
    ("permID|mode|stn|obsTime|obsCenter|deltaRA|rmsRA",
     "433|CCD|F51|2023-07-06T00:17:43.77Z|Jupiter|12.5|0.1"),
], ids=["no-identifier", "ra-without-dec", "half-offset-pair"])
@SCHEMAS
def test_rules_the_xsd_already_enforces(fields, row, schema):
    """#103 decision 9: no extra checks are necessary for these"""
    assert {i.rule for i in issues(HEAD + fields + "\n" + row + "\n", schema)} == {"xsd"}


def test_duplicate_obsid_is_not_checked():
    """obsID is unique across all observations, and the MPC assigns it (#103 decision 9)"""
    text = HEAD + "obsID|" + FIELDS + ("a1|" + ROW) * 2
    assert issues(text, "general") == ()


def test_existing_validators_also_give_paths(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    result = valsubmit.valsubmit(str(BAD_DIR / "obs_multiple_errors.xml"), report=False)
    assert [(e.line, e.path, e.type) for _, e in result.errors] == [
        (i.source.line, i.path, i.code) for i in issues(BAD_DIR / "obs_multiple_errors.xml")]


def test_ades_validate_is_still_a_module():
    import ades.validate

    assert isinstance(ades.validate, types.ModuleType)


# ----------------------------------------------------------------------
# threads


def test_parallel_validation():
    texts = [HEAD + FIELDS + ROW.replace("215.1", ra) for ra in ("1.5", "360.5", "370.5", "380.5")]
    expected = [issues(text) for text in texts]
    assert len(set(expected)) == 4
    with ThreadPoolExecutor(8) as pool:
        assert list(pool.map(issues, texts * 50)) == expected * 50
