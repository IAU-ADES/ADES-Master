# Tests

## Running them

From the top of the repository:

```
python -m pip install -e '.[test]'
cd tests
pytest
```

The tests use the installed package and its command-line tools. If an old
install of the package is somewhere else on `PATH`, the command-line tests
will fail. CI runs the tests on Linux, macOS and Windows, with every
supported Python version, for each pull request.

## Golden tests: what the package does today

`test_golden.py` compares the output of the converters and validators with
the recorded outputs (the goldens) in `expected/golden`. With them, a
refactoring can show that it changed nothing by mistake.

**Golden outputs record the current behaviour, including known defects. Do
not regenerate them only to make a failing test pass. Change golden outputs
only for a planned and documented change in behaviour.**

`golden_cases.py` makes one case for each tool and each file in `input/`
and `input/bad/`. A new input file needs new goldens.

- **Converters** run from the command line. `expected/golden/<case>` holds
  the output file. `conversions.json` holds the exit code and what the tool
  printed, or its error.
- **Validators** run from the command line (case ids that start with
  `cli `) and as Python calls, with and without `--report-all-errors`.
  `validations.json` holds what they printed, the `.file` they wrote, and
  the exit code or exception.

The same goldens must work on every machine. So before the tests compare
the outputs, they replace absolute paths by relative ones, remove the
frames of tracebacks, and change Windows line endings and exit codes to the
POSIX ones.

### Changing behaviour on purpose

1. Make the change.
2. Run `python regenerate_golden.py` in this directory.
3. Review `git diff expected/golden`. For each change, find the code change
   that explains it. If you cannot explain a change, it is a regression.
   (`PROVENANCE.txt`, which lists the commit and versions used, changes on
   every run.)
4. Commit the goldens together with the change, and describe the golden
   diff in the pull request.

## Known defects

`test_library_hazards.py` records what goes wrong when you use the package
as a library, with strict `xfail` tests. Each test names the exception it
expects. When a fix makes such a test pass, remove its marker.
