"""Behaviour of the package when it is used as a library (issue #103):
repeated and parallel calls, bad input, and no output unless asked for."""

import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from xml.parsers.expat import ExpatError

import pytest
from lxml.etree import XMLSyntaxError

from ades import jsontoxml, mpc80coltoxml, psvtoxml, xmltojson, xmltompc80col, xmltopsv
from ades import AdesError, valall, validate, valgeneral, valsubmit
from golden_cases import (
    BAD_DIR, GENERAL_XSD, GOLDEN_DIR, INPUT_DIR, VALIDATIONS_JSON, _normalise_report,
    golden_output_name, load_json, read_output,
)


def _xmltompc80col(i, o):
    return xmltompc80col.xmltompc80col(i, mpcfile=o)


def _convert(convert, module, input_name, output):
    """The output of a call is the same as the command-line output (the golden)"""
    convert(str(INPUT_DIR / input_name), str(output))
    expected = read_output(GOLDEN_DIR / golden_output_name(module + "/" + input_name))
    assert read_output(output) == expected, input_name


CONVERTERS = [
    pytest.param(psvtoxml.psvtoxml, "psvtoxml", ["2023MQ5.psv", "319.psv"], id="psvtoxml"),
    pytest.param(xmltopsv.xmltopsv, "xmltopsv", ["obs_v2022.xml", "319.xml"], id="xmltopsv"),
    pytest.param(xmltojson.xmltojson, "xmltojson", ["obs_v2022.xml", "319.xml"], id="xmltojson"),
    pytest.param(jsontoxml.jsontoxml, "jsontoxml", ["319.json"], id="jsontoxml"),
    pytest.param(mpc80coltoxml.mpc80coltoxml, "mpc80coltoxml",
                 ["85_test.obs", "K20Q04A_test.obs"], id="mpc80coltoxml"),
    pytest.param(_xmltompc80col, "xmltompc80col", ["obs_v2022.xml", "319.xml"], id="xmltompc80col"),
]


@pytest.mark.parametrize("convert, module, input_names", CONVERTERS)
def test_converter_repeatedly_in_one_process(convert, module, input_names, tmp_path):
    for input_name in input_names + input_names[:1]:
        _convert(convert, module, input_name, tmp_path / "out")


@pytest.mark.parametrize("convert, module, input_names", CONVERTERS)
def test_converter_in_threads(convert, module, input_names, tmp_path):
    with ThreadPoolExecutor(6) as pool:
        list(pool.map(lambda n: _convert(convert, module, input_names[n % len(input_names)],
                                         tmp_path / str(n)), range(36)))


@pytest.mark.parametrize("convert, module, valid, invalid, error", [
    pytest.param(psvtoxml.psvtoxml, "psvtoxml", "2023MQ5.psv", "fail_headers.psv", AdesError,
                 id="psvtoxml"),
    pytest.param(xmltopsv.xmltopsv, "xmltopsv", "obs_v2022.xml", "bad/empty.xml", XMLSyntaxError,
                 id="xmltopsv"),
    pytest.param(xmltojson.xmltojson, "xmltojson", "obs_v2022.xml", "bad/empty.xml", ExpatError,
                 id="xmltojson"),
])
def test_converter_valid_invalid_valid(convert, module, valid, invalid, error, tmp_path):
    """The failure raises the expected exception and does not change the next call"""
    _convert(convert, module, valid, tmp_path / "out")
    with pytest.raises(error):
        convert(str(INPUT_DIR / invalid), str(tmp_path / "bad"))
    _convert(convert, module, valid, tmp_path / "out")


@pytest.mark.parametrize("validator", [valsubmit.valsubmit, valgeneral.valgeneral, valall.valall])
def test_validator_repeatedly_in_one_process(validator, tmp_path, monkeypatch):
    """good, bad, good: each report is the same as the golden for that file"""
    goldens = load_json(VALIDATIONS_JSON)
    name = validator.__name__
    monkeypatch.chdir(tmp_path)
    for path in ("obs_v2022.xml", "bad/obs_multiple_errors.xml", "obs_v2022.xml"):
        validator(str(INPUT_DIR / path))
        report = (tmp_path / (name + ".file")).read_text(encoding="utf-8")
        assert _normalise_report(report) == goldens[name + "/" + path]["file"], path


@pytest.mark.parametrize("name, line, message", [
    ("fail_headers.psv", 18, "unrecognized header field(s): obsCoord"),
    ("bad/empty.psv", None, "PSV file is empty"),
    ("bad/bom.psv", 1, "first line of PSV must specify version"),
    ("bad/too_many_fields.psv", 20, "Record Mismatch: 24 fields expected  but 25 fields found"),
    ("bad/dup_field.psv", 19, "keyword header names a field more than once: stn"),
])
def test_psvtoxml_bad_input_raises(name, line, message, tmp_path):
    with pytest.raises(AdesError) as raised:
        psvtoxml.psvtoxml(str(INPUT_DIR / name), str(tmp_path / "out.xml"))
    assert raised.value.line == line and message in raised.value.message
    assert isinstance(raised.value, RuntimeError)  # older code catches this


def _psvtoxml_cli(path, tmp_path):
    return subprocess.run(
        [sys.executable, "-m", "ades.psvtoxml", str(path), str(tmp_path / "out.xml")],
        capture_output=True, text=True)


def test_psvtoxml_bom_is_rejected(tmp_path):
    """A byte-order mark hides the version line (current behaviour)"""
    result = _psvtoxml_cli(BAD_DIR / "bom.psv", tmp_path)
    assert result.returncode != 0
    assert "first line of PSV must specify version" in result.stdout


def test_psvtoxml_duplicate_header_field_is_refused(tmp_path):
    """Before, psvtoxml kept only the second value (issue #106)"""
    result = _psvtoxml_cli(BAD_DIR / "dup_field.psv", tmp_path)
    assert result.returncode != 0
    assert "line 19: keyword header names a field more than once: stn" in result.stdout
    assert not (tmp_path / "out.xml").exists()


def test_psvtoxml_truncated_row_is_accepted(tmp_path):
    """psvtoxml converts a row with fewer fields than its header (current behaviour)"""
    assert _psvtoxml_cli(BAD_DIR / "truncated.psv", tmp_path).returncode == 0


@pytest.mark.parametrize("name", ["empty.psv", "too_many_fields.psv"])
def test_psvtoxml_bad_input_reports_a_message(name, tmp_path):
    result = _psvtoxml_cli(BAD_DIR / name, tmp_path)
    assert result.returncode != 0
    assert "Traceback" not in result.stderr, result.stderr


def test_psvtoxml_keeps_the_last_character_without_a_final_newline(tmp_path):
    source = INPUT_DIR / "no_final_newline.psv"
    assert not source.read_bytes().endswith(b"\n")
    psvtoxml.psvtoxml(str(source), str(tmp_path / "out.xml"))
    assert b"<remarks>StarUncert 0.00030, 0.00021; Fit e5;</remarks>" \
        in (tmp_path / "out.xml").read_bytes()


@pytest.mark.parametrize("line, message", [
    ("#", "'#' line has no element name"),
    ("# 123bad", "Invalid tag name '123bad'"),
    ("!", "'!' line has no element name"),
    ("! mpc:Code F51", "Invalid tag name 'mpc:Code'"),
    ("! name A\x01B", "XML compatible"),
    ("1 | 2", "ILLEGAL state"),
])
def test_psvtoxml_malformed_line(line, message, tmp_path):
    """Each malformed line gives an error with its line number"""
    psv = tmp_path / "in.psv"
    psv.write_text("# version=2022\n# observatory\n! mpcCode F51\n" + line + "\n", encoding="utf-8")
    result = _psvtoxml_cli(psv, tmp_path)
    assert result.returncode != 0
    assert "Traceback" not in result.stderr, result.stderr
    assert "line 4: " in result.stdout and message in result.stdout


# ----------------------------------------------------------------------
# validators return what they find


@pytest.mark.parametrize("validator, schemas", [
    (valsubmit.valsubmit, ["submit"]),
    (valgeneral.valgeneral, ["general"]),
    (valall.valall, ["submit", "submithuman", "general", "generalhuman"]),
])
def test_validator_returns_its_result(validator, schemas, tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    good = validator(str(INPUT_DIR / "obs_v2022.xml"), report=False)
    assert good.ok and good.has_xml_declaration and good.errors == []
    assert list(good.schemas) == schemas

    path = str(BAD_DIR / "obs_multiple_errors.xml")
    bad = validator(path, report=False)
    assert not bad.ok
    assert {error.line for _, error in bad.errors} == {47, 61}
    assert any("999.589699" in error.message for _, error in bad.errors)

    # report=False prints and writes nothing.  The default does both
    assert capsys.readouterr().out == "" and list(tmp_path.iterdir()) == []
    assert validator(path) == bad
    assert "has failed" in capsys.readouterr().out
    assert "has failed" in (tmp_path / (validator.__name__ + ".file")).read_text()


def test_validate_with_schema_file():
    schemafile = str(GENERAL_XSD)
    result = validate.validate(schemafile, str(BAD_DIR / "unknown_record.xml"), report=False)
    assert not result.ok and list(result.schemas) == [schemafile]
    assert [error.line for _, error in result.errors] == [42]


def test_validators_in_threads(tmp_path):
    """each validation reports only the errors of its own file"""
    source = (INPUT_DIR / "obs_v2022.xml").read_text(encoding="utf-8")
    values = ["99{}.5".format(k) for k in range(5)]
    for value in values:
        (tmp_path / value).write_text(source.replace("325.589699", value), encoding="utf-8")

    def found(n):
        errors = valsubmit.valsubmit(str(tmp_path / values[n % 5]), report=False).errors
        return [value for value in values if value in str(errors)]

    with ThreadPoolExecutor(8) as pool:
        assert list(pool.map(found, range(200))) == [[values[n % 5]] for n in range(200)]


def test_tables_and_schemas_are_built_once_on_first_use():
    code = ("from ades import adesutility as a, psvtoxml, valsubmit\n"
            "assert 'allowedElementDict' not in vars(a)\n"
            "assert 'optical' in psvtoxml.allowedElementDict\n"
            "assert a.getAdesTables()[0] is a.allowedElementDict\n"
            "assert a.getSchema('submit') is a.getSchema('submit')\n")
    subprocess.run([sys.executable, "-c", code], check=True)
