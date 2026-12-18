# Tests

## Running them

From the top of the repository:

```
python -m pip install -e '.[test]'
cd tests
pytest
```

The tests run the installed package, both by importing `ades` and by running
its command-line tools (`valsubmit.py` and the others), so install it first,
into the Python that runs pytest. A stale install of the package elsewhere on
`PATH` will make the command-line tests fail.

CI (`.github/workflows/pytest.yml`) runs the suite on Linux, macOS and
Windows, on every supported Python version, for each pull request into
`master`.

## Golden tests: what the package does today

`test_golden.py` compares what the converters and validators produce now with
what they produced when the goldens in `expected/golden` were recorded. These
are characterization tests. They record existing behaviour, including known
defects, so that a refactoring can show it changed nothing by accident. They
do not say the recorded behaviour is right.

**Golden outputs characterize existing behaviour, including known defects. Do
not regenerate them merely to make a failing test pass. Changes to golden
outputs must represent intentional, documented changes in behaviour.**

### What is recorded

`golden_cases.py` finds the cases from the files in `input/` and `input/bad/`.
A new input file is picked up automatically, and `test_every_case_has_a_golden`
fails until the goldens are regenerated to include it.

- **Converters** (`psvtoxml`, `xmltopsv`, `xmltojson`, `jsontoxml`,
  `mpc80coltoxml` with each of its options, `xmltompc80col`) run from the
  command line (`python -m ades.<module>`) on every input of their format.
  The goldens record:
  - the exit code;
  - for a success, the output file, byte for byte (`expected/golden/<case>`),
    and anything the tool printed (`conversions.json`);
  - for a failure, the last line printed (the error) and whether a partial
    output file was left behind.
- **Validators** (`valsubmit`, `valgeneral`, and for a few representative
  files `valall`, `validate` and `valades`) are run in two ways, with and
  without `--report-all-errors`, and recorded in `validations.json`:
  - from the command line (case ids starting `cli `): exit code, stdout,
    stderr and the `.file` written;
  - called in-process: what the Python function prints, the `.file` it writes,
    and any exception it raises.

### What is normalized

So that the same goldens hold on every machine and platform:

- absolute paths of the checkout and of the installed package are replaced by
  relative ones (`input/...`, `xsd/general.xsd`, `<ades>/...`);
- traceback frames are dropped, keeping the error line (frames name line
  numbers in this package and in lxml, which change with every edit or
  release);
- Windows line endings are folded to `\n`;
- on Windows, exit codes are reduced to 0–255 (`exit(-1)` is 4294967295 there
  and 255 on POSIX). On POSIX a negative code, a process killed by a signal,
  is kept as it is.

Every command runs with a timeout, so a tool that hangs fails its test.

### Changing behaviour deliberately

1. Make the change.
2. Run `python regenerate_golden.py` in this directory. It generates all the
   goldens in a temporary directory and replaces `expected/golden` only if it
   succeeds. It also writes `expected/golden/PROVENANCE.txt`: the commit,
   Python, lxml and xmltodict versions it ran with.
3. Review `git diff tests/expected/golden`: every change must be one you
   intended.
   - `conversions.json` and `validations.json` hold one entry per case,
     keyed by tool and input (`"psvtoxml/bad/dup_field.psv"`). A changed
     entry is a changed exit code, error message, printed text or report.
   - Every other file is one converter's output for one input, named after
     the case. A new file is a new case or a conversion that now succeeds;
     a deleted one, a conversion that now fails.
   - `PROVENANCE.txt` changes on every run; that alone is not a change in
     behaviour.
   - For each change, find the code change that explains it. One you cannot
     explain is a regression, not a new golden.
4. Commit the goldens with the change, and describe the golden diff in the
   pull request.

## Known defects

`test_library_hazards.py` records what goes wrong when the package is used as
a library, as strict `xfail` tests that name the exception they expect. A fix
makes the test pass, and the strict marker turns that into a failure until
the marker is removed. An unrelated new failure, with a different exception,
fails the test.

## The other tests

The other `test_*.py` files test particular converters and validators, from
the command line (through `script_runner.py`, which finds the installed tools
on every platform) and as Python functions.
