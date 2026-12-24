"""Golden-output cases: what the converters and validators produce today.

These cases record the current behaviour. With them, a refactoring can show
that it changed nothing by mistake (issue #103, step 0). `test_golden.py`
compares new runs with the files in `expected/golden`.
`regenerate_golden.py` writes those files again after a planned change, so
that someone can review the diff.

The converters run through their command-line entry points
(`python -m ades.<module>`), because that interface must not change. The
validators run in two ways. From the command line, we record the exit code,
stdout, stderr and the `.file` they write. As Python function calls in the
same process, we record what the functions print and write.

See README.md in this directory for how to run and regenerate them.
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

PROVENANCE = GOLDEN_DIR / "PROVENANCE.txt"

# A converter that hangs must fail the test, and not stop CI from finishing
TIMEOUT = 300


def _inputs(pattern):
    """Good inputs, then the malformed ones in input/bad"""
    return sorted(INPUT_DIR.glob(pattern)) + sorted(BAD_DIR.glob(pattern))


XML_INPUTS = _inputs("*.xml")
PSV_INPUTS = _inputs("*.psv")
OBS_INPUTS = _inputs("*.obs")
JSON_INPUTS = _inputs("*.json")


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
    # lxml's Cython type names change with its version, for example
    # "_cython_3_3_2.cython_function_or_method"
    line = re.sub(r"'[^']*cython_function_or_method'", "'cython_function_or_method'", lines[-1].strip())
    # Python 3.10+ adds suggestions to NameError messages
    return re.sub(r"\. Did you mean: .*\?$", "", line)


def _returncode(returncode):
    """The exit status as POSIX reports it.

    Windows reports exit(-1) as 4294967295, and POSIX reports 255. We change
    only the Windows code. On POSIX a negative code means that a signal
    stopped the process, so it must not look like an ordinary exit status.
    """
    if os.name == "nt":
        return returncode & 0xFF
    return returncode


def _run(command, cwd):
    return subprocess.run(
        command, capture_output=True, text=True, cwd=str(cwd), timeout=TIMEOUT
    )


def _printed(text):
    """What a tool printed, as lines, with the checkout paths made relative"""
    return [_strip_paths(line) for line in text.splitlines() if line.strip()]


def run_conversion(module, input_path, options, output_path):
    """Run one converter from the command line.

    Returns a summary of the result. It always has the exit code. When the
    tool fails, it also has the last line the tool wrote (its error message)
    and whether the tool left an output file. When the tool succeeds, it
    also has any text the tool printed. The output itself stays in
    output_path.
    """
    if os.path.exists(output_path):
        os.remove(output_path)
    completed = _run(
        [sys.executable, "-m", "ades." + module]
        + options
        + [str(input_path), str(output_path)],
        TESTS_DIR,
    )
    outcome = {"returncode": _returncode(completed.returncode)}
    if completed.returncode != 0:
        error = _last_line(completed.stderr) or _last_line(completed.stdout)
        outcome["error"] = error and _strip_paths(error)
        outcome["output_written"] = os.path.exists(output_path)
    else:
        for stream in ("stdout", "stderr"):
            printed = _printed(getattr(completed, stream))
            if printed:
                outcome[stream] = printed
    return outcome


def golden_output_name(case_id):
    """File in GOLDEN_DIR holding the expected output of a conversion"""
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", case_id)


def read_output(path):
    """Output bytes, with Windows line endings changed to Unix line endings"""
    with open(path, "rb") as f:
        return f.read().replace(b"\r\n", b"\n")


# ----------------------------------------------------------------------
# validators


VALIDATION_INPUTS = XML_INPUTS
# valall (many schemas) and validate (a schema you name) run the same code
# as valsubmit and valgeneral, so a few typical files are enough.
VALIDATION_SHORT_LIST = [
    INPUT_DIR / "obs_v2022.xml",
    BAD_DIR / "obs_multiple_errors.xml",
    BAD_DIR / "unknown_record.xml",
]


CALL = "call"  # the Python function, called in the same process
CLI = "cli"    # the command-line tool


def validation_cases():
    """(case_id, interface, validator, input path, all_errors) for every validation

    Command-line cases have ids that start with "cli ". The other cases call
    the Python functions. valades has no function to call, so it runs only
    from the command line.
    """
    cases = []
    for interface, prefix in ((CALL, ""), (CLI, "cli ")):
        for all_errors in (False, True):
            mode = " --report-all-errors" if all_errors else ""

            def add(validator, path):
                case_id = prefix + validator + "/" + _rel(path) + mode
                cases.append((case_id, interface, validator, path, all_errors))

            for path in VALIDATION_INPUTS:
                for validator in ("valsubmit", "valgeneral"):
                    add(validator, path)
            for path in VALIDATION_SHORT_LIST:
                for validator in ("valall", "validate"):
                    add(validator, path)
                if interface == CLI:
                    add("valades", path)
    return cases


GENERAL_XSD = TESTS_DIR.parent / "xsd" / "general.xsd"


def _package_dir():
    import ades

    return str(Path(ades.__file__).resolve().parent)


def _strip_paths(text):
    """Replace absolute paths by relative paths that work on every machine"""
    text = text.replace(str(GENERAL_XSD), "xsd/general.xsd")
    text = text.replace(_package_dir() + os.sep, "<ades>/")
    for directory, name in ((BAD_DIR, "input/bad/"), (INPUT_DIR, "input/")):
        text = text.replace(str(directory) + os.sep, name)
    # lxml names a file by its path, or on Windows by a file: URL
    return re.sub(r"\((?:file:)?[^()]*?([^/\\()]+), line", r"(\1, line", text)


def _normalise_report(text):
    """Keep the report and drop the traceback frames around an error.

    In the default mode the validators print the traceback of the first
    schema error. Its frames show files and line numbers in this package
    and in lxml, and these change with every edit or release. Only the
    last line, the error itself, matters.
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


def run_validation(interface, validator, input_path, all_errors, workdir):
    """Run a validator in workdir: from the command line, or as a call.

    Returns what it reported. This is always stdout and the .file it wrote,
    as lines. For the command line, it also has the exit code and stderr.
    For a function call, it also has any exception that the call raised.
    """
    if interface == CLI:
        return _run_validation_cli(validator, input_path, all_errors, workdir)
    return _call_validation(validator, input_path, all_errors, workdir)


def _report_file(validator, workdir):
    report_file = Path(workdir) / (validator + ".file")
    if report_file.exists():
        report_file.unlink()
    return report_file


def _run_validation_cli(validator, input_path, all_errors, workdir):
    from ades import adesutility

    schema = {
        "validate": [str(GENERAL_XSD)],
        "valades": [adesutility.adesmaster, adesutility.schemaxslts["general"]],
    }.get(validator, [])
    report_file = _report_file(validator, workdir)
    # the flag goes first, because argparse on Python < 3.12 rejects it
    # between two positional arguments
    completed = _run(
        [sys.executable, "-m", "ades." + validator]
        + (["--report-all-errors"] if all_errors else [])
        + schema
        + [str(input_path)],
        workdir,
    )
    outcome = {
        "returncode": _returncode(completed.returncode),
        "stdout": _normalise_report(completed.stdout),
    }
    stderr = _normalise_report(completed.stderr)
    if stderr:
        outcome["stderr"] = stderr
    if report_file.exists():
        outcome["file"] = _normalise_report(report_file.read_text(encoding="utf-8"))
    return outcome


def _call_validation(validator, input_path, all_errors, workdir):
    from ades import valall, valgeneral, validate, valsubmit

    calls = {
        "valsubmit": lambda: valsubmit.valsubmit(str(input_path), all_errors),
        "valgeneral": lambda: valgeneral.valgeneral(str(input_path), all_errors),
        "valall": lambda: valall.valall(str(input_path), all_errors),
        "validate": lambda: validate.validate(str(GENERAL_XSD), str(input_path), all_errors),
    }
    report_file = _report_file(validator, workdir)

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
