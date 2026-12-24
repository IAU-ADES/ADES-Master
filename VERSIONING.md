# Versioning

`iau-ades` follows [Semantic Versioning 2.0.0](https://semver.org) from
version 1.0.0. Version 1.0.0 is the first release with the in-memory
library API of issue #103. Releases before 1.0.0 made no promises.

A version is `MAJOR.MINOR.PATCH`. It comes from the git tag
`vMAJOR.MINOR.PATCH`, through setuptools-scm. When we publish a GitHub
release of that tag, the package goes to PyPI.

## What is public

The items below are the contract. A change that breaks any of them needs
a new major version.

- **The command-line tools:** their names (`valsubmit.py`, `psvtoxml.py`
  and the others), arguments, exit codes, printed output, `.file`
  outputs, and the files they write. The golden tests in
  `tests/expected/golden` check these.
- **The library API:** the names in `ades.__all__`. `doc/python-api.md`
  lists them under "Public API and stability" (`ades.read()`,
  `ades.validate_document()`, the classes they return and their
  attributes, and the rest). This also covers the names of rules and
  checks, and the exceptions raised, as that guide describes them.
- **The existing functions of the tool modules**, such as
  `valsubmit.valsubmit()` and `psvtoxml.psvtoxml()`: their arguments and
  behaviour. When you call them from Python, they still print results and
  write `.file` by default. This default stays, and it is not deprecated.
  Pass `report=False` to turn it off. New code should call
  `ades.validate_document()`.

These items are not public, and they can change in any release:

- names that start with `_`, and modules, functions and attributes that
  the guide does not describe;
- the wording of messages in the Python API (`AdesError.message`,
  `Issue.message`). Use `AdesError.line`, `Issue.rule` and `Issue.code`
  in your code, not the text;
- messages and codes from libxml2, which change with lxml;
- speed and memory use.

## Which number changes

| Version | When |
|---|---|
| MAJOR | We remove, rename or change the behaviour of something public: a command, argument, function, attribute or default. Or a command gives a different output, exit code or `.file` for input it handled before. Or we raise the minimum Python version while the old version still gets support from the Python project |
| MINOR | New features that keep every public behaviour: new functions, new arguments whose defaults keep the old behaviour, new optional checks, support for a new Python version. Also: we stop supporting a Python version that has reached its end of life |
| PATCH | Fixes and documentation that keep every public behaviour |

**Fixing a defect.** Some output is clearly a defect, for example a
traceback, a lost character or a value that is dropped without a
warning. A minor or patch release can fix it, even though the output
changes. The change log lists each fix with the golden files it changes.

**The ADES schemas** follow the versions of the standard
(`version="2022"`) and the decisions of the IAU working group. Some
schema changes make valid documents invalid: these need a new major
version of the package. Other changes accept more documents: these need
a new minor version.

## Deprecation

We remove a public feature only in a major release. Before that, at
least one minor release must mark it as deprecated in the guide, and
using it must give a `FutureWarning`. Nothing is deprecated now.

## Change log

`README.txt` lists every release, newest first, with its version and
date. Every change to the golden files is a change of behaviour, and the
change log lists it.
