# Notes for coding agents

ADES-Master is the reference software for an IAU standard, the Astrometry
Data Exchange Standard. It is published on PyPI as `iau-ades`, and people
outside the MPC use it. Treat its behaviour as a public contract.

- **The standard is defined in `xml/adesmaster.xml`.** The XSLTs in `xslt/`
  make the XSDs in `xsd/` and the documentation from it. Change the master
  file, not the files made from it.
- **The Python package is `Python/ades`**, installed as `ades`. Install it
  before you test: `python -m pip install -e '.[test]'`, then `cd tests &&
  pytest`. See `tests/README.md`.
- **Keep the command-line tools compatible.** Scripts and services depend on
  their names (`valsubmit.py`, `psvtoxml.py`, ...), arguments, exit codes,
  printed output and `.file` outputs.
- **Golden outputs record the current behaviour, including known defects.
  Do not regenerate them only to make a failing test pass.** Change
  `tests/expected/golden` only for a planned and documented change in
  behaviour: regenerate with `tests/regenerate_golden.py`, review the diff,
  and describe it in the pull request.
- **Known defects are strict `xfail` tests** in `tests/test_library_hazards.py`.
  Each one names the exception it expects. When a fix makes one pass, remove
  its marker. Do not make the marker accept more exceptions.
- **The tests must pass on Linux, macOS and Windows**, Python 3.9 to 3.14.
  Run installed tools through `tests/script_runner.py`, not through a shell.
- **Issue #103** plans an in-memory library API in steps, with one pull
  request for each step. Follow its plan and the decisions it lists.
