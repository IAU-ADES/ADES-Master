"""Behaviour of the package when it is used as a library (issue #103).

These tests call the converters and validators in-process, repeatedly and
with bad input.  Tests marked xfail document a known hazard; they are
strict, so fixing the hazard makes them fail until the marker is removed.
"""

import filecmp
import importlib
import subprocess
import sys

import pytest

from ades import jsontoxml, mpc80coltoxml, psvtoxml, xmltojson, xmltompc80col, xmltopsv
from ades import valall, valgeneral, valsubmit
from golden_cases import BAD_DIR, INPUT_DIR, TESTS_DIR


@pytest.fixture(autouse=True)
def reset_psvtoxml():
    """A failed psvtoxml call leaves its module state broken for later tests"""
    yield
    importlib.reload(psvtoxml)


def _xmltompc80col(i, o):
    return xmltompc80col.xmltompc80col(i, o)


CONVERTERS = [
    pytest.param(
        psvtoxml.psvtoxml,
        "2023MQ5.psv",
        id="psvtoxml",
        marks=pytest.mark.xfail(
            raises=SystemExit, strict=True,
            reason="parser state is module-global; the second call exits the process",
        ),
    ),
    pytest.param(xmltopsv.xmltopsv, "obs_v2022.xml", id="xmltopsv"),
    pytest.param(xmltojson.xmltojson, "obs_v2022.xml", id="xmltojson"),
    pytest.param(jsontoxml.jsontoxml, "319.json", id="jsontoxml"),
    pytest.param(mpc80coltoxml.mpc80coltoxml, "85_test.obs", id="mpc80coltoxml"),
    pytest.param(
        _xmltompc80col,
        "obs_v2022.xml",
        id="xmltompc80col",
        marks=pytest.mark.xfail(
            strict=True,
            reason="writes to a module global only main() sets; no output argument",
        ),
    ),
]


@pytest.mark.parametrize("convert, input_name", CONVERTERS)
def test_converter_twice_in_one_process(convert, input_name, tmp_path):
    first, second = tmp_path / "first", tmp_path / "second"
    convert(str(INPUT_DIR / input_name), str(first))
    convert(str(INPUT_DIR / input_name), str(second))
    assert filecmp.cmp(str(first), str(second), shallow=False)


@pytest.mark.parametrize("validate", [valsubmit.valsubmit, valgeneral.valgeneral, valall.valall])
def test_validator_twice_in_one_process(validate, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    validate(str(INPUT_DIR / "obs_v2022.xml"))
    validate(str(BAD_DIR / "obs_multiple_errors.xml"))
    validate(str(INPUT_DIR / "obs_v2022.xml"))
    report = (tmp_path / (validate.__name__ + ".file")).read_text()
    assert "has failed" not in report


@pytest.mark.xfail(raises=SystemExit, strict=True, reason="psvtoxml calls exit() on bad input")
def test_psvtoxml_bad_input_does_not_exit(tmp_path):
    try:
        psvtoxml.psvtoxml(str(INPUT_DIR / "fail_headers.psv"), str(tmp_path / "out.xml"))
    except RuntimeError:
        pass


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
    """A field named twice in a header is silently merged (current behaviour)"""
    result = _psvtoxml_cli("dup_field.psv", tmp_path)
    assert result.returncode == 0
    assert (tmp_path / "out.xml").read_text().count("<stn>") == 2


def test_psvtoxml_truncated_row_is_accepted(tmp_path):
    """A row with fewer fields than its header converts (current behaviour)"""
    result = _psvtoxml_cli("truncated.psv", tmp_path)
    assert result.returncode == 0


@pytest.mark.xfail(strict=True, reason="psvtoxml crashes with a NameError on these files")
@pytest.mark.parametrize("name", ["empty.psv", "too_many_fields.psv"])
def test_psvtoxml_bad_input_reports_a_message(name, tmp_path):
    result = _psvtoxml_cli(name, tmp_path)
    assert result.returncode != 0
    assert "Traceback" not in result.stderr, result.stderr
