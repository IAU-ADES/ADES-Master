# Versioning

`iau-ades` follows [Semantic Versioning 2.0.0](https://semver.org) from
version 1.0.0, the first release with the in-memory library API of
issue #103. Releases before 1.0.0 made no promises.

A version is `MAJOR.MINOR.PATCH`. It comes from the git tag
`vMAJOR.MINOR.PATCH` (setuptools-scm), and publishing a GitHub release of
that tag publishes the package to PyPI.

## What is public

These are the contract. A change that breaks any of them needs a new
major version.

- **The command-line tools:** their names (`valsubmit.py`, `psvtoxml.py`
  and the others), arguments, exit codes, printed output, `.file`
  outputs, and the files they write. The golden tests in
  `tests/expected/golden` pin these.
- **The library API:** the names in `ades.__all__`, listed in
  `doc/python-api.md` under "Public API and stability" (`ades.read()`,
  `ades.validate_document()`, the classes they return and their
  attributes, and the rest), with the names of rules and checks and the
  exceptions raised, as that guide documents them.
- **The existing functions of the tool modules**, such as
  `valsubmit.valsubmit()` and `psvtoxml.psvtoxml()`: their arguments and
  behaviour. That includes printing results and writing `.file` when
  called from Python, which stays the default and is not deprecated; pass
  `report=False` to turn it off. New code should call
  `ades.validate_document()`.

Not public, and free to change in any release:

- names starting with `_`, and modules, functions and attributes the
  guide does not document;
- the wording of messages in the Python API (`AdesError.message`,
  `Issue.message`): match on `AdesError.line`, `Issue.rule` and
  `Issue.code`, not on text;
- messages and codes that come from libxml2, which change with lxml;
- speed and memory use.

## Which number changes

| Version | When |
|---|---|
| MAJOR | Something public is removed, renamed or changes behaviour: a command, argument, function, attribute or default; the output, exit code or `.file` of a command for input it handled before; the minimum Python version, when the dropped one is still supported upstream |
| MINOR | New functionality that keeps every public behaviour: new functions, new arguments with defaults that keep the old behaviour, new opt-in checks, support for a new Python version, dropping a Python version that has reached its end of life |
| PATCH | Fixes and documentation that keep every public behaviour |

**Fixing a defect.** Output that is clearly a defect (a traceback, a lost
character, a value silently dropped) can be fixed in a minor or patch
release, even though the output changes. Each fix is listed in the change
log with the golden files it changes.

**The ADES schemas** follow the standard's own versions (`version="2022"`)
and the IAU working group's decisions. A schema change that makes
documents that were valid invalid needs a new major version of the
package; one that accepts more documents needs a new minor version.

## Deprecation

A public feature is removed only in a major release, after at least one
minor release in which the guide marks it deprecated and using it gives a
`FutureWarning`. Nothing is deprecated now.

## Change log

`README.txt` lists every release, newest first, under its version and
date. Every change to the golden files is a change of behaviour and is
listed there.
