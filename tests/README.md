# Tests

## Running them

From the top of the repository:

```
python -m pip install -e '.[test]'
cd tests
pytest
```

The tests use the installed package. They import `ades`, and they also run
its command-line tools (`valsubmit.py` and the others). So install the
package first, into the Python that runs pytest. If an old install of the
package is somewhere else on `PATH`, the command-line tests will fail.

CI (`.github/workflows/pytest.yml`) runs the tests on Linux, macOS and
Windows, with every supported Python version, for each pull request into
`master`.

## Golden tests: what the package does today

`test_golden.py` compares the current output of the converters and
validators with the recorded outputs (the goldens) in `expected/golden`.
These tests record the existing behaviour, including known defects. With
them, a refactoring can show that it changed nothing by mistake. They do not
say that the recorded behaviour is correct.

**Golden outputs record the current behaviour, including known defects. Do
not regenerate them only to make a failing test pass. Change golden outputs
only for a planned and documented change in behaviour.**

### What is recorded

`golden_cases.py` makes the list of cases from the files in `input/` and
`input/bad/`. It finds a new input file by itself. Then
`test_every_case_has_a_golden` fails until you regenerate the goldens with
the new file.

- **Converters** (`psvtoxml`, `xmltopsv`, `xmltojson`, `jsontoxml`,
  `mpc80coltoxml` with each of its options, `xmltompc80col`) run from the
  command line (`python -m ades.<module>`) on every input of their format.
  The goldens record:
  - the exit code;
  - when the tool succeeds, the output file, byte for byte
    (`expected/golden/<case>`), and any text the tool printed
    (`conversions.json`);
  - when the tool fails, the last line it printed (the error), and whether
    it left a partial output file.
- **Validators** (`valsubmit`, `valgeneral`, and for a few typical files
  `valall`, `validate` and `valades`) run in two ways, with and without
  `--report-all-errors`. `validations.json` records the results:
  - from the command line (case ids that start with `cli `): the exit code,
    stdout, stderr and the `.file` that the tool writes;
  - as a Python function call in the same process: what the function
    prints, the `.file` it writes, and any exception it raises.

### What is normalized

The same goldens must work on every machine and platform. So the tests
change the outputs in these ways before they compare them:

- they replace the absolute paths of the checkout and of the installed
  package by relative paths (`input/...`, `xsd/general.xsd`, `<ades>/...`);
- they remove the traceback frames and keep only the error line. The
  frames show line numbers in this package and in lxml, and these change
  with every edit or release;
- they change Windows line endings to `\n`;
- on Windows, they reduce exit codes to the range 0–255. For example,
  `exit(-1)` gives 4294967295 on Windows and 255 on POSIX. On POSIX the
  tests keep a negative code as it is, because it means that a signal
  stopped the process.

Every command runs with a time limit, so a tool that hangs fails its test.

### Changing behaviour on purpose

1. Make the change.
2. Run `python regenerate_golden.py` in this directory. It makes all the
   goldens in a temporary directory. It replaces `expected/golden` only if
   this works. It also writes `expected/golden/PROVENANCE.txt`, which lists
   the commit and the Python, lxml and xmltodict versions it used.
3. Review `git diff tests/expected/golden`. You must have intended every
   change.
   - `conversions.json` and `validations.json` have one entry for each case.
     The key is the tool and the input (`"psvtoxml/bad/dup_field.psv"`). A
     changed entry means a changed exit code, error message, printed text
     or report.
   - Every other file is the output of one converter for one input. Its
     name comes from the case. A new file means a new case, or a conversion
     that now succeeds. A deleted file means a conversion that now fails.
   - `PROVENANCE.txt` changes on every run. That change alone is not a
     change in behaviour.
   - For each change, find the code change that explains it. If you cannot
     explain a change, it is a regression. Do not accept it as a new golden.
4. Commit the goldens together with the change, and describe the golden
   diff in the pull request.

## Known defects

`test_library_hazards.py` records what goes wrong when you use the package
as a library. It does this with strict `xfail` tests, and each test names
the exception it expects. When a fix makes such a test pass, the strict
marker makes it fail. It fails until you remove the marker. If a different
exception happens, the test also fails.

## The other tests

The other `test_*.py` files test single converters and validators. They
run them from the command line and also call them as Python functions. For
the command line they use `script_runner.py`, which finds the installed
tools on every platform.
