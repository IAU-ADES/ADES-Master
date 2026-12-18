# Notes for coding agents

ADES-Master is the reference implementation of an IAU standard (the
Astrometry Data Exchange Standard), published on PyPI as `iau-ades` and used
outside the MPC. Treat its behaviour as a public contract.

- **The standard lives in `xml/adesmaster.xml`.** The XSDs in `xsd/` and the
  documentation are generated from it by the XSLTs in `xslt/`; change the
  master, not the generated files.
- **The Python package is `Python/ades`**, installed as `ades`. Install it
  before testing: `python -m pip install -e '.[test]'`, then `cd tests &&
  pytest`. See `tests/README.md`.
- **Keep the command-line tools compatible.** Their names (`valsubmit.py`,
  `psvtoxml.py`, ...), arguments, exit codes, printed output and `.file`
  outputs are relied on by scripts and services.
- **Golden outputs characterize existing behaviour, including known defects.
  Do not regenerate them merely to make a failing test pass.** Changes to
  `tests/expected/golden` must represent intentional, documented changes in
  behaviour: regenerate with `tests/regenerate_golden.py`, review the diff,
  and describe it in the pull request.
- **Known defects are strict `xfail` tests** in `tests/test_library_hazards.py`,
  each naming the exception it expects. When a fix makes one pass, remove its
  marker; do not widen it.
- **The tests must pass on Linux, macOS and Windows**, Python 3.9 to 3.14.
  Run installed tools through `tests/script_runner.py`, not a shell.
- **Issue #103** plans an in-memory library API in steps, one pull request
  each; follow its plan and its listed decisions.
