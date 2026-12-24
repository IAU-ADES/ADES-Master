# Versioning

`iau-ades` follows [Semantic Versioning 2.0.0](https://semver.org) from
version 1.0.0, the first release with the in-memory library API of issue
#103. A version is `MAJOR.MINOR.PATCH`. It comes from the git tag
`vMAJOR.MINOR.PATCH`. Publishing a GitHub release of that tag sends the
package to PyPI.

## What is public

- **The command-line tools:** their names, arguments, exit codes, printed
  output, `.file` outputs, and the files they write. The golden tests in
  `tests/expected/golden` check these.
- **The library API:** the names in `ades.__all__`, as `doc/python-api.md`
  describes them.
- **The existing functions of the tool modules**, such as
  `valsubmit.valsubmit()` and `psvtoxml.psvtoxml()`. By default they still
  print results and write `.file`. This is not deprecated, but new code
  should call `ades.validate_document()`.

Everything else can change in any release. This includes names that start
with `_`, the wording of messages in the Python API, messages and codes
from libxml2, and speed. In your code, use `AdesError.line`, `Issue.rule`
and `Issue.code`, not the text of a message.

## Which number changes

| Version | When |
|---|---|
| MAJOR | A public item is removed or renamed, or its behaviour changes. Or we stop supporting a Python version that the Python project still supports |
| MINOR | New features that keep every public behaviour. Or we stop supporting a Python version that has reached its end of life |
| PATCH | Fixes and documentation |

**Fixing a defect** can change the output of a command, for example when it
lost a character or a value. A minor or patch release can do this. The
change log lists each such fix.

**The ADES schemas** follow the standard. A change that makes valid
documents invalid needs a new major version. A change that accepts more
documents needs a new minor version.

## Deprecation

We remove a public feature only in a major release. Before that, at least
one minor release must mark it as deprecated in the guide and give a
`FutureWarning`. Nothing is deprecated now.
