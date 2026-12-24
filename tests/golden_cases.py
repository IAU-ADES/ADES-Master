"""Golden cases: what the converters and validators produce today.

test_golden.py compares new runs with the files in expected/golden.
regenerate_golden.py writes those files again after a planned change.
See README.md.
"""

import contextlib
import importlib
import io
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import ades
from ades import adesutility

TESTS_DIR = Path(__file__).resolve().parent
INPUT_DIR = TESTS_DIR / "input"
BAD_DIR = INPUT_DIR / "bad"
GOLDEN_DIR = TESTS_DIR / "expected" / "golden"
CONVERSIONS_JSON = GOLDEN_DIR / "conversions.json"
VALIDATIONS_JSON = GOLDEN_DIR / "validations.json"
PROVENANCE = GOLDEN_DIR / "PROVENANCE.txt"

GENERAL_XSD = TESTS_DIR.parent / "xsd" / "general.xsd"
PACKAGE_DIR = Path(ades.__file__).resolve().parent

TIMEOUT = 300  # seconds; a tool that hangs fails its test


def _inputs(pattern):
    """Good inputs, then the malformed ones in input/bad"""
    return sorted(INPUT_DIR.glob(pattern)) + sorted(BAD_DIR.glob(pattern))


XML_INPUTS = _inputs("*.xml")


def _rel(path):
    return path.relative_to(INPUT_DIR).as_posix()


# ----------------------------------------------------------------------
# text that is the same on every machine


def _strip_paths(text):
    """Replace absolute paths by relative ones"""
    text = text.replace(str(GENERAL_XSD), "xsd/general.xsd")
    for directory, name in ((PACKAGE_DIR, "<ades>/"), (BAD_DIR, "input/bad/"), (INPUT_DIR, "input/")):
        text = text.replace(str(directory) + os.sep, name)
    # lxml names a file by its path, or on Windows by a file: URL
    return re.sub(r"\((?:file:)?[^()]*?([^/\\()]+), line", r"(\1, line", text)


def _lines(text):
    return [_strip_paths(line) for line in text.splitlines() if line.strip()]


def _last_line(text):
    """The last line, without the parts that change with the lxml or Python version"""
    lines = _lines(text)
    if not lines:
        return None
    line = re.sub(r"'[^']*cython_function_or_method'", "'cython_function_or_method'", lines[-1].strip())
    return re.sub(r"\. Did you mean: .*\?$", "", line)


def _normalise_report(text):
    """The report as lines, without traceback frames: their line numbers change"""
    kept = []
    in_traceback = False
    for line in text.splitlines():
        if line.startswith("Traceback (most recent call last):"):
            in_traceback = True
        elif not in_traceback or (line.strip() and not line.startswith(" ")):
            in_traceback = False
            kept.append(_strip_paths(line))
    while kept and not kept[-1].strip():
        kept.pop()
    return kept


def _run(module, args, cwd):
    """Run python -m ades.<module>.  Returns (exit code, stdout, stderr)"""
    done = subprocess.run([sys.executable, "-m", "ades." + module] + [str(a) for a in args],
                          capture_output=True, text=True, cwd=str(cwd), timeout=TIMEOUT)
    # Windows reports exit(-1) as 4294967295, and POSIX as 255.  On POSIX a
    # negative code means that a signal stopped the process, so keep it.
    code = done.returncode & 0xFF if os.name == "nt" else done.returncode
    return code, done.stdout, done.stderr


# ----------------------------------------------------------------------
# converters


def conversion_cases():
    """(case_id, module, input path, extra CLI options) for every conversion"""
    runs = [("psvtoxml", "*.psv", [])]
    runs += [(module, "*.xml", []) for module in ("xmltopsv", "xmltojson", "xmltompc80col")]
    runs += [("jsontoxml", "*.json", [])]
    runs += [("mpc80coltoxml", "*.obs", options) for options in ([], ["--nosplit"], ["--submission"])]
    return [(" ".join([module + "/" + _rel(path)] + options), module, path, options)
            for module, pattern, options in runs for path in _inputs(pattern)]


def run_conversion(module, input_path, options, output_path):
    """Run one converter from the command line; its output stays in output_path.

    Returns the exit code, with the text printed if the tool succeeds, or
    the error and whether it left an output file if it fails.
    """
    output_path = Path(output_path)
    if output_path.exists():
        output_path.unlink()
    code, stdout, stderr = _run(module, options + [input_path, output_path], TESTS_DIR)
    outcome = {"returncode": code}
    if code != 0:
        outcome["error"] = _last_line(stderr) or _last_line(stdout)
        outcome["output_written"] = output_path.exists()
    else:
        printed = {"stdout": _lines(stdout), "stderr": _lines(stderr)}
        outcome.update((stream, lines) for stream, lines in printed.items() if lines)
    return outcome


def golden_output_name(case_id):
    """File in GOLDEN_DIR holding the expected output of a conversion"""
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", case_id)


def read_output(path):
    """Output bytes, with Windows line endings changed to Unix line endings"""
    return Path(path).read_bytes().replace(b"\r\n", b"\n")


# ----------------------------------------------------------------------
# validators

# valall, validate and valades run the same code as valsubmit and
# valgeneral, so a few typical files are enough.
VALIDATION_SHORT_LIST = [
    INPUT_DIR / "obs_v2022.xml",
    BAD_DIR / "obs_multiple_errors.xml",
    BAD_DIR / "unknown_record.xml",
]

CALL = "call"  # the Python function, called in the same process
CLI = "cli"    # the command-line tool

# the arguments before the input file
SCHEMA_ARGS = {
    "validate": [str(GENERAL_XSD)],
    "valades": [adesutility.adesmaster, adesutility.schemaxslts["general"]],
}


def validation_cases():
    """(case_id, interface, validator, input path, all_errors) for every validation.
    valades has no function to call, so it runs only from the command line."""
    runs = [(validator, path) for path in XML_INPUTS for validator in ("valsubmit", "valgeneral")]
    runs += [(validator, path) for path in VALIDATION_SHORT_LIST
             for validator in ("valall", "validate", "valades")]
    return [
        (prefix + validator + "/" + _rel(path) + (" --report-all-errors" if all_errors else ""),
         interface, validator, path, all_errors)
        for interface, prefix in ((CALL, ""), (CLI, "cli "))
        for all_errors in (False, True)
        for validator, path in runs
        if (interface, validator) != (CALL, "valades")
    ]


def run_validation(interface, validator, input_path, all_errors, workdir):
    """Run a validator in workdir.  Returns what it printed, the .file it
    wrote, and its exit code (CLI) or the exception it raised (CALL)."""
    report_file = Path(workdir) / (validator + ".file")
    if report_file.exists():
        report_file.unlink()
    run = _validate_cli if interface == CLI else _validate_call
    outcome = run(validator, SCHEMA_ARGS.get(validator, []) + [str(input_path)], all_errors, workdir)
    if report_file.exists():
        outcome["file"] = _normalise_report(report_file.read_text(encoding="utf-8"))
    return outcome


def _validate_cli(validator, args, all_errors, workdir):
    # the flag goes first: argparse on Python < 3.12 rejects it between
    # two positional arguments
    flags = ["--report-all-errors"] if all_errors else []
    code, stdout, stderr = _run(validator, flags + args, workdir)
    outcome = {"returncode": code, "stdout": _normalise_report(stdout)}
    if _normalise_report(stderr):
        outcome["stderr"] = _normalise_report(stderr)
    return outcome


def _validate_call(validator, args, all_errors, workdir):
    function = getattr(importlib.import_module("ades." + validator), validator)
    outcome = {}
    previous = os.getcwd()
    os.chdir(str(workdir))
    try:
        with contextlib.redirect_stdout(io.StringIO()) as stdout:
            function(*args, all_errors)
    except Exception as e:
        outcome["raised"] = type(e).__name__ + ": " + _strip_paths(str(e))
    finally:
        os.chdir(previous)
    outcome["stdout"] = _normalise_report(stdout.getvalue())
    return outcome


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def dump_json(data, path):
    text = json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    Path(path).write_bytes(text.encode("utf-8"))
