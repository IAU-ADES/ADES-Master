"""Behaviour of the package when it is used as a library (issue #103).

These tests call the converters and validators in the same process, many
times, and with bad input.  The package must not keep state between calls
or end the caller's process.  It must not print or write files when the
caller asks it not to.
"""

import subprocess
import sys
from xml.parsers.expat import ExpatError

import pytest
from lxml.etree import XMLSyntaxError

from ades import jsontoxml, mpc80coltoxml, psvtoxml, xmltojson, xmltompc80col, xmltopsv
from ades import valall, valgeneral, valsubmit
from ades import AdesError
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


def _xmltompc80col(i, o):
    return xmltompc80col.xmltompc80col(i, mpcfile=o)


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
        AdesError,
        id="psvtoxml",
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


def test_psvtoxml_bad_input_raises(tmp_path):
    """Bad input raises AdesError, which names the line, instead of exiting"""
    with pytest.raises(AdesError) as raised:
        psvtoxml.psvtoxml(str(INPUT_DIR / "fail_headers.psv"), str(tmp_path / "out.xml"))
    assert raised.value.line == 18
    assert "unrecognized header field(s): obsCoord" in raised.value.message
    # code that catches RuntimeError, as before AdesError, still catches it
    assert isinstance(raised.value, RuntimeError)
    # and the failure does not affect the next call
    psvtoxml.psvtoxml(str(INPUT_DIR / "2023MQ5.psv"), str(tmp_path / "out.xml"))


@pytest.mark.parametrize(
    "name, line, message",
    [
        ("empty.psv", None, "PSV file is empty"),
        ("bom.psv", 1, "first line of PSV must specify version"),
        ("too_many_fields.psv", 20, "Record Mismatch: 24 fields expected  but 25 fields found"),
    ],
)
def test_psvtoxml_bad_input_error(name, line, message, tmp_path):
    with pytest.raises(AdesError) as raised:
        psvtoxml.psvtoxml(str(BAD_DIR / name), str(tmp_path / "out.xml"))
    assert raised.value.line == line
    assert message in raised.value.message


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


def test_psvtoxml_duplicate_header_field_is_refused(tmp_path):
    """psvtoxml refuses a header that names a field twice (issue #106).

    Before, it accepted the header and kept only the second value."""
    result = _psvtoxml_cli("dup_field.psv", tmp_path)
    assert result.returncode != 0
    assert "line 19: keyword header names a field more than once: stn" in result.stdout
    assert not (tmp_path / "out.xml").exists()


def test_psvtoxml_duplicate_header_field_raises(tmp_path):
    with pytest.raises(AdesError) as excinfo:
        psvtoxml.psvtoxml(str(BAD_DIR / "dup_field.psv"), str(tmp_path / "out.xml"))
    assert excinfo.value.line == 19
    assert excinfo.value.message == "keyword header names a field more than once: stn"


def test_psvtoxml_truncated_row_is_accepted(tmp_path):
    """psvtoxml converts a row with fewer fields than its header (current behaviour)"""
    result = _psvtoxml_cli("truncated.psv", tmp_path)
    assert result.returncode == 0


@pytest.mark.parametrize("name", ["empty.psv", "too_many_fields.psv"])
def test_psvtoxml_bad_input_reports_a_message(name, tmp_path):
    result = _psvtoxml_cli(name, tmp_path)
    assert result.returncode != 0
    assert "Traceback" not in result.stderr, result.stderr


def test_psvtoxml_keeps_the_last_character_without_a_final_newline(tmp_path):
    """Before, psvtoxml dropped the last character of a last line without a newline"""
    source = INPUT_DIR / "no_final_newline.psv"
    assert not source.read_bytes().endswith(b"\n")
    psvtoxml.psvtoxml(str(source), str(tmp_path / "out.xml"))
    assert b"<remarks>StarUncert 0.00030, 0.00021; Fit e5;</remarks>" \
        in (tmp_path / "out.xml").read_bytes()


# ----------------------------------------------------------------------
# validators return what they find


@pytest.mark.parametrize(
    "validate, schemas",
    [
        (valsubmit.valsubmit, ["submit"]),
        (valgeneral.valgeneral, ["general"]),
        (valall.valall, ["submit", "submithuman", "general", "generalhuman"]),
    ],
)
def test_validator_returns_result_without_side_effects(
    validate, schemas, tmp_path, monkeypatch, capsys
):
    monkeypatch.chdir(tmp_path)

    good = validate(str(INPUT_DIR / "obs_v2022.xml"), report=False)
    assert good.ok
    assert good.has_xml_declaration
    assert list(good.schemas) == schemas
    assert good.errors == []

    bad = validate(str(BAD_DIR / "obs_multiple_errors.xml"), report=False)
    assert not bad.ok
    lines = sorted({error.line for _, error in bad.errors})
    assert lines == [47, 61]
    assert any("999.589699" in error.message for _, error in bad.errors)
    assert any("'abc'" in error.message for _, error in bad.errors)

    assert list(tmp_path.iterdir()) == []
    assert capsys.readouterr().out == ""


def test_validator_report_still_written_by_default(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    result = valgeneral.valgeneral(str(BAD_DIR / "obs_multiple_errors.xml"))
    assert not result.ok
    assert (tmp_path / "valgeneral.file").read_text().startswith("general has failed")
    assert "general has failed" in capsys.readouterr().out


def test_validate_with_schema_file(tmp_path, monkeypatch):
    from ades import validate

    monkeypatch.chdir(tmp_path)
    schemafile = str(TESTS_DIR.parent / "xsd" / "general.xsd")
    result = validate.validate(schemafile, str(BAD_DIR / "unknown_record.xml"), report=False)
    assert not result.ok
    assert [error.line for _, error in result.errors] == [42]
    assert list(result.schemas) == [schemafile]


def test_schemas_are_built_once():
    from ades import adesutility

    xslt = adesutility.schemaxslts["submit"]
    assert adesutility.getSchemaViaXSLT(xslt) is adesutility.getSchemaViaXSLT(xslt)


def test_tables_load_on_first_use():
    code = (
        "import ades.adesutility as a, ades.psvtoxml, ades.valsubmit\n"
        "assert a._tables is None\n"
        "assert 'optical' in a.allowedElementDict\n"
        "assert a.getAdesTables()[0] is a.allowedElementDict\n"
        "assert 'optical' in ades.psvtoxml.allowedElementDict\n"
    )
    subprocess.run([sys.executable, "-c", code], check=True)


# ----------------------------------------------------------------------
# the schema cache


def _schema(directory, tag):
    directory.mkdir(exist_ok=True)
    (directory / "x.xsd").write_text(
        '<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">'
        '<xs:element name="{}"/></xs:schema>'.format(tag)
    )


def test_schema_cache_resolves_relative_paths(tmp_path, monkeypatch):
    """the same relative name in two directories means two different schemas"""
    from ades import validate

    _schema(tmp_path / "A", "a")
    _schema(tmp_path / "B", "b")
    document = tmp_path / "doc.xml"
    document.write_text("<a/>")
    monkeypatch.chdir(tmp_path / "A")
    assert validate.validate("x.xsd", str(document), report=False).ok
    monkeypatch.chdir(tmp_path / "B")
    assert not validate.validate("x.xsd", str(document), report=False).ok


def test_schema_cache_rereads_an_edited_schema(tmp_path):
    from ades import validate

    _schema(tmp_path, "a")
    schemafile = str(tmp_path / "x.xsd")
    document = tmp_path / "doc.xml"
    document.write_text("<a/>")
    assert validate.validate(schemafile, str(document), report=False).ok
    _schema(tmp_path, "zz")  # a different size, so the cache sees the change even if the file time is the same
    assert not validate.validate(schemafile, str(document), report=False).ok


XS = '<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">{}</xs:schema>'


def _include_chain(tmp_path, tag):
    """main.xsd includes sub/part.xsd, which includes leaf.xsd, which
    declares the element <tag>"""
    (tmp_path / "sub").mkdir(exist_ok=True)
    (tmp_path / "main.xsd").write_text(XS.format('<xs:include schemaLocation="sub/part.xsd"/>'))
    (tmp_path / "sub" / "part.xsd").write_text(XS.format('<xs:include schemaLocation="leaf.xsd"/>'))
    (tmp_path / "sub" / "leaf.xsd").write_text(XS.format('<xs:element name="{}"/>'.format(tag)))


def test_schema_cache_rereads_an_edited_included_schema(tmp_path):
    """the cache sees a change to any file that the schema includes, at any depth"""
    from ades import validate

    _include_chain(tmp_path, "a")
    schemafile = str(tmp_path / "main.xsd")
    document = tmp_path / "doc.xml"
    document.write_text("<a/>")
    assert validate.validate(schemafile, str(document), report=False).ok
    assert validate.validate(schemafile, str(document), report=False).ok  # cached
    (tmp_path / "sub" / "leaf.xsd").write_text(XS.format('<xs:element name="zz"/>'))
    assert not validate.validate(schemafile, str(document), report=False).ok
    (tmp_path / "sub" / "leaf.xsd").write_text(XS.format('<xs:element name="a"/>'))
    assert validate.validate(schemafile, str(document), report=False).ok


def test_schema_cache_builds_once_while_nothing_changes(tmp_path, monkeypatch):
    from ades import adesutility, validate

    _include_chain(tmp_path, "a")
    schemafile = str(tmp_path / "main.xsd")
    document = tmp_path / "doc.xml"
    document.write_text("<a/>")
    built = []
    build = adesutility.XMLtoSchema
    monkeypatch.setattr(adesutility, "XMLtoSchema", lambda tree: built.append(1) or build(tree))
    for _ in range(3):
        assert validate.validate(schemafile, str(document), report=False).ok
    assert len(built) == 1
    import os

    files = adesutility._includedFiles([schemafile])
    assert sorted(os.path.basename(f) for f in files) == ["leaf.xsd", "main.xsd", "part.xsd"]


# ----------------------------------------------------------------------
# threads


def _concurrently(function, count, workers=6):
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(workers) as pool:
        return list(pool.map(function, range(count)))


THREADED_CONVERTERS = [
    pytest.param(psvtoxml.psvtoxml, "psvtoxml", ["2023MQ5.psv", "319.psv"], id="psvtoxml"),
    pytest.param(
        xmltopsv.xmltopsv, "xmltopsv", ["obs_v2022.xml", "319.xml", "trksub_sub.xml"],
        id="xmltopsv",
    ),
    pytest.param(
        xmltojson.xmltojson, "xmltojson", ["obs_v2022.xml", "319.xml", "trksub_sub.xml"],
        id="xmltojson",
    ),
    pytest.param(jsontoxml.jsontoxml, "jsontoxml", ["319.json"], id="jsontoxml"),
    pytest.param(
        mpc80coltoxml.mpc80coltoxml, "mpc80coltoxml", ["85_test.obs", "K20Q04A_test.obs"],
        id="mpc80coltoxml",
    ),
    pytest.param(
        _xmltompc80col, "xmltompc80col", ["obs_v2022.xml", "319.xml", "trksub_sub.xml"],
        id="xmltompc80col",
    ),
]


@pytest.mark.parametrize("convert, module, input_names", THREADED_CONVERTERS)
def test_converter_in_threads(convert, module, input_names, tmp_path, capsys):
    """calls that run at the same time each write the same output as a single call"""

    def convert_one(n):
        input_name = input_names[n % len(input_names)]
        output = tmp_path / str(n)
        convert(str(INPUT_DIR / input_name), str(output))
        return input_name, output

    for input_name, output in _concurrently(convert_one, 36):
        _assert_golden(module, input_name, output)


def test_validators_in_threads(tmp_path):
    """validations that run at the same time each report only their own file's errors"""
    source = (INPUT_DIR / "obs_v2022.xml").read_text(encoding="utf-8")
    files = []
    for k in range(5):
        path = tmp_path / "bad{}.xml".format(k)
        path.write_text(
            source.replace("<ra>325.589699</ra>", "<ra>99{}.5</ra>".format(k)),
            encoding="utf-8",
        )
        files.append(path)

    def validate_one(n):
        k = n % 5
        result = valsubmit.valsubmit(str(files[k]), report=False)
        return k, result

    for k, result in _concurrently(validate_one, 200, workers=8):
        messages = " ".join(error.message for _, error in result.errors)
        assert not result.ok
        assert "99{}.5".format(k) in messages
        assert not any("99{}.5".format(j) in messages for j in range(5) if j != k)


# ----------------------------------------------------------------------
# every malformed PSV line raises AdesError


@pytest.mark.parametrize(
    "line, message",
    [
        ("#", "'#' line has no element name"),
        ("# 123bad", "Invalid tag name '123bad'"),
        ("!", "'!' line has no element name"),
        ("! 9x y", "Invalid tag name '9x'"),
        ("! name A\x01B", "XML compatible"),
        ("! mpc:Code F51", "Invalid tag name 'mpc:Code'"),
    ],
)
def test_psvtoxml_malformed_line(line, message, tmp_path):
    psv = tmp_path / "in.psv"
    psv.write_text(
        "# version=2022\n# observatory\n! mpcCode F51\n" + line + "\n", encoding="utf-8"
    )
    with pytest.raises(AdesError) as raised:
        psvtoxml.psvtoxml(str(psv), str(tmp_path / "out.xml"))
    assert raised.value.line == 4
    assert message in raised.value.message

    result = subprocess.run(
        [sys.executable, "-m", "ades.psvtoxml", str(psv), str(tmp_path / "out.xml")],
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0
    assert "Traceback" not in result.stderr, result.stderr
    assert "line 4: " in result.stdout
