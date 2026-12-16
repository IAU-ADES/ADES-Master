"""Golden-output cases: what the converters and validators produce today.

These pin current behaviour so that refactoring can show it changed nothing
by accident (issue #103, step 0).  `test_golden.py` compares fresh runs
against the files in `expected/golden`; `regenerate_golden.py` rewrites
those files after a deliberate change, so the diff can be reviewed.

Converters are run through their command-line entry points
(`python -m ades.<module>`), which is the interface that must stay
unchanged.  Validators are called in-process, because their results are
reported through stdout and the `.file` they write in the current directory.
"""

import contextlib
import io
import json
import os
import re
import subprocess
import sys
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
INPUT_DIR = TESTS_DIR / "input"
BAD_DIR = INPUT_DIR / "bad"
GOLDEN_DIR = TESTS_DIR / "expected" / "golden"
CONVERSIONS_JSON = GOLDEN_DIR / "conversions.json"
VALIDATIONS_JSON = GOLDEN_DIR / "validations.json"

XML_INPUTS = sorted(INPUT_DIR.glob("*.xml"))
PSV_INPUTS = sorted(INPUT_DIR.glob("*.psv")) + sorted(BAD_DIR.glob("*.psv"))
OBS_INPUTS = sorted(INPUT_DIR.glob("*.obs"))
JSON_INPUTS = sorted(INPUT_DIR.glob("*.json"))


def _rel(path):
    return path.relative_to(INPUT_DIR).as_posix()


def conversion_cases():
    """(case_id, module, input path, extra CLI options) for every conversion"""
    cases = []
    for path in PSV_INPUTS:
        cases.append(("psvtoxml/" + _rel(path), "psvtoxml", path, []))
    for path in XML_INPUTS:
        for module in ("xmltopsv", "xmltojson", "xmltompc80col"):
            cases.append((module + "/" + _rel(path), module, path, []))
    for path in JSON_INPUTS:
        cases.append(("jsontoxml/" + _rel(path), "jsontoxml", path, []))
    for path in OBS_INPUTS:
        for label, options in (
            ("", []),
            ("--nosplit", ["--nosplit"]),
            ("--submission", ["--submission"]),
        ):
            case_id = "mpc80coltoxml/" + _rel(path) + (label and " " + label)
            cases.append((case_id, "mpc80coltoxml", path, options))
    return cases


def _last_line(text):
    lines = [line for line in text.splitlines() if line.strip()]
    if not lines:
        return None
    # lxml's Cython type names change with its version, e.g.
    # "_cython_3_3_2.cython_function_or_method"
    line = re.sub(r"'[^']*cython_function_or_method'", "'cython_function_or_method'", lines[-1].strip())
    # Python 3.10+ adds suggestions to NameError messages
    return re.sub(r"\. Did you mean: .*\?$", "", line)


def run_conversion(module, input_path, options, output_path):
    """Run one converter from the command line.

    Returns a summary of the outcome: the exit code, and the last line the
    tool wrote (its error message) when it failed.  The output itself is
    left in output_path.
    """
    if os.path.exists(output_path):
        os.remove(output_path)
    completed = subprocess.run(
        [sys.executable, "-m", "ades." + module]
        + options
        + [str(input_path), str(output_path)],
        capture_output=True,
        text=True,
        cwd=str(TESTS_DIR),
    )
    # exit(-1) is 255 on POSIX but 4294967295 on Windows
    outcome = {"returncode": completed.returncode & 0xFF}
    if completed.returncode != 0:
        error = _last_line(completed.stderr) or _last_line(completed.stdout)
        outcome["error"] = error and _strip_paths(error)
    return outcome


def golden_output_name(case_id):
    """File in GOLDEN_DIR holding the expected output of a conversion"""
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", case_id)


def read_output(path):
    """Output bytes, with Windows line endings folded so goldens are portable"""
    with open(path, "rb") as f:
        return f.read().replace(b"\r\n", b"\n")


# ----------------------------------------------------------------------
# validators


VALIDATION_INPUTS = XML_INPUTS + sorted(BAD_DIR.glob("*.xml"))
# The multi-schema and explicit-schema validators run the same code as
# valsubmit/valgeneral, so a few representative files are enough.
VALIDATION_SHORT_LIST = [
    INPUT_DIR / "obs_v2022.xml",
    BAD_DIR / "obs_multiple_errors.xml",
    BAD_DIR / "unknown_record.xml",
]


def validation_cases():
    """(case_id, validator, input path, all_errors) for every validation"""
    cases = []
    for all_errors in (False, True):
        mode = " --report-all-errors" if all_errors else ""
        for path in VALIDATION_INPUTS:
            for validator in ("valsubmit", "valgeneral"):
                cases.append((validator + "/" + _rel(path) + mode, validator, path, all_errors))
        for path in VALIDATION_SHORT_LIST:
            for validator in ("valall", "validate"):
                cases.append((validator + "/" + _rel(path) + mode, validator, path, all_errors))
    return cases


GENERAL_XSD = TESTS_DIR.parent / "xsd" / "general.xsd"


def _strip_paths(text):
    """Replace absolute paths by portable relative ones"""
    text = text.replace(str(GENERAL_XSD), "xsd/general.xsd")
    for directory, name in ((BAD_DIR, "input/bad/"), (INPUT_DIR, "input/")):
        text = text.replace(str(directory) + os.sep, name)
    # lxml names a file by its path, or on Windows by a file: URL
    return re.sub(r"\((?:file:)?[^()]*?([^/\\()]+), line", r"(\1, line", text)


def _normalise_report(text):
    """Keep the report and drop the traceback frames around an error.

    In the default mode the validators print the traceback of the first
    schema error.  Its frames name files and line numbers in this package
    and in lxml, which change with every edit or release; the last line,
    the error itself, is what matters.
    """
    kept = []
    in_traceback = False
    for line in text.splitlines():
        if line.startswith("Traceback (most recent call last):"):
            in_traceback = True
            continue
        if in_traceback:
            if line.startswith(" ") or not line.strip():
                continue
            in_traceback = False
        kept.append(_strip_paths(line))
    while kept and not kept[-1].strip():
        kept.pop()
    return kept


def run_validation(validator, input_path, all_errors, workdir):
    """Call a validator in-process from workdir; return what it reported."""
    from ades import valall, valgeneral, validate, valsubmit

    calls = {
        "valsubmit": lambda: valsubmit.valsubmit(str(input_path), all_errors),
        "valgeneral": lambda: valgeneral.valgeneral(str(input_path), all_errors),
        "valall": lambda: valall.valall(str(input_path), all_errors),
        "validate": lambda: validate.validate(str(GENERAL_XSD), str(input_path), all_errors),
    }
    report_file = Path(workdir) / (validator + ".file")
    if report_file.exists():
        report_file.unlink()

    stdout = io.StringIO()
    previous = os.getcwd()
    os.chdir(str(workdir))
    try:
        with contextlib.redirect_stdout(stdout):
            try:
                calls[validator]()
                raised = None
            except Exception as e:
                raised = type(e).__name__ + ": " + _strip_paths(str(e))
    finally:
        os.chdir(previous)

    outcome = {"stdout": _normalise_report(stdout.getvalue())}
    if raised:
        outcome["raised"] = raised
    if report_file.exists():
        outcome["file"] = _normalise_report(report_file.read_text(encoding="utf-8"))
    return outcome


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def dump_json(data, path):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, indent=2, sort_keys=True, ensure_ascii=False)
        f.write("\n")
