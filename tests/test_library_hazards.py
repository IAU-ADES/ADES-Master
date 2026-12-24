"""Behaviour of the package when it is used as a library (issue #103).

These tests call the converters and validators in the same process, many
times and with bad input. A test marked xfail records a known problem. The
markers are strict: when a fix removes the problem, the test fails until
someone removes the marker.
"""

import importlib
import subprocess
import sys
from xml.parsers.expat import ExpatError

import pytest
from lxml.etree import XMLSyntaxError

from ades import jsontoxml, mpc80coltoxml, psvtoxml, xmltojson, xmltompc80col, xmltopsv
from ades import valall, valgeneral, valsubmit
from golden_cases import (
    BAD_DIR,
    GOLDEN_DIR,
    INPUT_DIR,
    TESTS_DIR,
    VALIDATIONS_JSON,
    _normalise_report,
    golden_output_name,
    load_json,
    read_output,
)


@pytest.fixture(autouse=True)
def reset_psvtoxml():
    """After a psvtoxml call fails, its module state is broken for later tests"""
    yield
    importlib.reload(psvtoxml)


def _xmltompc80col(i, o):
    return xmltompc80col.xmltompc80col(i, o)


def _assert_golden(module, input_name, output):
    """The output of a call is the same as the command-line output (the golden)"""
    expected = read_output(GOLDEN_DIR / golden_output_name(module + "/" + input_name))
    assert read_output(output) == expected, input_name


# Each converter converts several files, one after another, and then the
# first file again. Every output must match its golden, not only the other
# outputs.
CONVERTERS = [
    pytest.param(
        psvtoxml.psvtoxml,
        "psvtoxml",
        ["2023MQ5.psv", "319.psv", "2023MQ5.psv"],
        id="psvtoxml",
        marks=pytest.mark.xfail(
            raises=SystemExit, strict=True,
            reason="parser state is module-global; the second call exits the process",
        ),
    ),
    pytest.param(
        xmltopsv.xmltopsv, "xmltopsv", ["obs_v2022.xml", "319.xml", "obs_v2022.xml"],
        id="xmltopsv",
    ),
    pytest.param(
        xmltojson.xmltojson, "xmltojson", ["obs_v2022.xml", "319.xml", "obs_v2022.xml"],
        id="xmltojson",
    ),
    pytest.param(jsontoxml.jsontoxml, "jsontoxml", ["319.json", "319.json"], id="jsontoxml"),
    pytest.param(
        mpc80coltoxml.mpc80coltoxml,
        "mpc80coltoxml",
        ["85_test.obs", "K20Q04A_test.obs", "85_test.obs"],
        id="mpc80coltoxml",
    ),
    pytest.param(
        _xmltompc80col,
        "xmltompc80col",
        ["obs_v2022.xml", "319.xml", "obs_v2022.xml"],
        id="xmltompc80col",
        marks=pytest.mark.xfail(
            raises=NameError, strict=True,
            reason="writes to a module global only main() sets; no output argument",
        ),
    ),
]


@pytest.mark.parametrize("convert, module, input_names", CONVERTERS)
def test_converter_repeatedly_in_one_process(convert, module, input_names, tmp_path):
    for n, input_name in enumerate(input_names):
        output = tmp_path / str(n)
        convert(str(INPUT_DIR / input_name), str(output))
        _assert_golden(module, input_name, output)


# valid, then invalid, then valid again, in one process. The failure must
# raise the expected exception and must not change the next call
VALID_INVALID_VALID = [
    pytest.param(
        psvtoxml.psvtoxml,
        "psvtoxml",
        "2023MQ5.psv",
        INPUT_DIR / "fail_headers.psv",
        RuntimeError,
        id="psvtoxml",
        marks=pytest.mark.xfail(
            raises=SystemExit, strict=True, reason="psvtoxml calls exit() on bad input"
        ),
    ),
    pytest.param(
        xmltopsv.xmltopsv, "xmltopsv", "obs_v2022.xml", BAD_DIR / "empty.xml",
        XMLSyntaxError, id="xmltopsv",
    ),
    pytest.param(
        xmltojson.xmltojson, "xmltojson", "obs_v2022.xml", BAD_DIR / "empty.xml",
        ExpatError, id="xmltojson",
    ),
]


@pytest.mark.parametrize("convert, module, valid, invalid, error", VALID_INVALID_VALID)
def test_converter_valid_invalid_valid(convert, module, valid, invalid, error, tmp_path):
    convert(str(INPUT_DIR / valid), str(tmp_path / "first"))
    _assert_golden(module, valid, tmp_path / "first")
    with pytest.raises(error):
        convert(str(invalid), str(tmp_path / "bad"))
    convert(str(INPUT_DIR / valid), str(tmp_path / "again"))
    _assert_golden(module, valid, tmp_path / "again")


@pytest.mark.parametrize("validate", [valsubmit.valsubmit, valgeneral.valgeneral, valall.valall])
def test_validator_repeatedly_in_one_process(validate, tmp_path, monkeypatch):
    """good, bad, good: each report is the same as the golden for that file"""
    goldens = load_json(VALIDATIONS_JSON)
    name = validate.__name__
    monkeypatch.chdir(tmp_path)
    for path in (
        INPUT_DIR / "obs_v2022.xml",
        BAD_DIR / "obs_multiple_errors.xml",
        INPUT_DIR / "obs_v2022.xml",
    ):
        validate(str(path))
        report = (tmp_path / (name + ".file")).read_text(encoding="utf-8")
        case_id = name + "/" + path.relative_to(INPUT_DIR).as_posix()
        assert _normalise_report(report) == goldens[case_id]["file"], case_id


@pytest.mark.xfail(raises=SystemExit, strict=True, reason="psvtoxml calls exit() on bad input")
def test_psvtoxml_bad_input_raises(tmp_path):
    with pytest.raises(RuntimeError):
        psvtoxml.psvtoxml(str(INPUT_DIR / "fail_headers.psv"), str(tmp_path / "out.xml"))


def _psvtoxml_cli(name, tmp_path):
    return subprocess.run(
        [sys.executable, "-m", "ades.psvtoxml", str(BAD_DIR / name), str(tmp_path / "out.xml")],
        capture_output=True,
        text=True,
        cwd=str(TESTS_DIR),
    )


def test_psvtoxml_bom_is_rejected(tmp_path):
    """A byte-order mark hides the version line (current behaviour)"""
    result = _psvtoxml_cli("bom.psv", tmp_path)
    assert result.returncode != 0
    assert "first line of PSV must specify version" in result.stdout


def test_psvtoxml_duplicate_header_field_is_accepted(tmp_path):
    """psvtoxml merges a repeated header field, with no warning (current behaviour)"""
    result = _psvtoxml_cli("dup_field.psv", tmp_path)
    assert result.returncode == 0
    assert (tmp_path / "out.xml").read_text().count("<stn>") == 2


def test_psvtoxml_truncated_row_is_accepted(tmp_path):
    """psvtoxml converts a row with fewer fields than its header (current behaviour)"""
    result = _psvtoxml_cli("truncated.psv", tmp_path)
    assert result.returncode == 0


@pytest.mark.xfail(
    raises=AssertionError, strict=True,
    reason="psvtoxml crashes with a NameError traceback on these files",
)
@pytest.mark.parametrize("name", ["empty.psv", "too_many_fields.psv"])
def test_psvtoxml_bad_input_reports_a_message(name, tmp_path):
    result = _psvtoxml_cli(name, tmp_path)
    assert result.returncode != 0
    assert "Traceback" not in result.stderr, result.stderr


@pytest.mark.xfail(raises=AssertionError, strict=True,
                   reason="psvtoxml drops the last character of a last line without a newline")
def test_psvtoxml_keeps_the_last_character_without_a_final_newline(tmp_path):
    source = INPUT_DIR / "no_final_newline.psv"
    assert not source.read_bytes().endswith(b"\n")
    psvtoxml.psvtoxml(str(source), str(tmp_path / "out.xml"))
    assert b"<remarks>StarUncert 0.00030, 0.00021; Fit e5;</remarks>" \
        in (tmp_path / "out.xml").read_bytes()
