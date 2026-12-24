# What changes for existing users of iau-ades

[Issue #103](https://github.com/IAU-ADES/ADES-Master/issues/103) mostly adds
new code. This page lists every change to something that exists today.
[library-api-prs.svg](library-api-prs.svg) shows what each pull request does.

**Unchanged:** the standard itself (`adesmaster.xml`, the XSDs, the XSLTs),
the name and arguments of every command, and its output for every input that
is not in this table. The golden tests of #104 check the output.

## Fixes to the command-line tools

These are all in #105. No other pull request changes the output of a command.

| Tool | Input | Before | After |
|---|---|---|---|
| `psvtoxml.py` | a last line with no newline | its last character was lost | kept |
| `psvtoxml.py` | a keyword header that names a field twice | kept only the last value, with no warning | refused, with the line ([#106](https://github.com/IAU-ADES/ADES-Master/issues/106)) |
| `psvtoxml.py` | any error | `No matching header type; ...` | `line 18: No matching header type; ...` |
| `psvtoxml.py` | an empty file, or a row with too many fields | crashed with `NameError`, exit code 1 | a clear error, exit code 255 |
| `xmltompc80col.py` | a pre-1925 provID such as `A899 CA` | crashed | packed as `I99C00A` ([#100](https://github.com/IAU-ADES/ADES-Master/issues/100)) |
| `mpc80coltoxml.py` | a pre-1925 packed provID such as `I61E00A` | `1861 EA` | `A861 EA`, the MPC's form |
| `xmltompc80col.py` | a radar record with `ref` `MPC 12345` | the receiver code was out of its columns | `ref` is packed (`12345`) |
| `xmltompc80col.py` | a roving observer's altitude such as `2100.5` | moved the rest of the line | rounded to metres (` 2101`), or an error if it does not fit |
| `xmltompc80col.py` | a radar `com` other than `0` or `1` | crashed | a clear error |

## Python code that imports the tool modules

These changes are in #118, and in #110 and #116 for `xmltopsv` and
`xmltompc80col`.

- **`psvtoxml.psvtoxml()` raises `ades.AdesError` on bad input**, with the
  line. Before, it stopped the whole process.
- **The validator functions**, such as `valsubmit.valsubmit()`, return a
  result (`ok`, `errors`). They still print and write `<schema>.file`,
  unless you pass `report=False`.
- **You can call the functions many times, and from parallel threads.**
  Before, data from one call could change the next one.
- **Nothing was removed.** Internal functions such as `psvtoxml.parsePSV`
  still work, as wrappers around the new code. Do not call these internal
  functions from two threads at the same time.

## Installation

- The package needs Python 3.9 or later.
- It no longer installs `json5` and `pyyaml`, which it never used. Code that
  imports them must list them in its own requirements.
- From 1.0.0, version numbers follow [VERSIONING.md](../VERSIONING.md).
