# What changes for existing users of iau-ades

The work of [issue #103](https://github.com/IAU-ADES/ADES-Master/issues/103)
mostly adds new code next to the existing tools. This page lists every place
where something that exists today now behaves differently. You can review
these changes on their own. [library-api-prs.svg](library-api-prs.svg) shows
what each pull request does.

**Unchanged:** the standard itself (`adesmaster.xml`, the XSDs, the XSLTs);
every command's name and arguments; and every command's output for every test
input that is not listed below. The golden tests of #104 check that output.

## Fixes to the command-line tools

| Tool | Input | Before | After | PR |
|---|---|---|---|---|
| `psvtoxml.py` | a file whose last line has no newline | the last character of that line was lost (`Fit e5;` became `Fit e5`) | kept | #105 |
| `psvtoxml.py` | a keyword header naming a field twice (`stn` twice) | converted with no warning, keeping only the last of the two values | refused: `line 19: keyword header names a field more than once: stn`, exit code 255, no output file ([#106](https://github.com/IAU-ADES/ADES-Master/issues/106)) | #105 |
| `psvtoxml.py` | any error | `No matching header type; ...` | the line is given: `line 18: No matching header type; ...` | #105 |
| `psvtoxml.py` | an empty file, or a row with too many fields | crashed with `NameError`, exit code 1 | `PSV file is empty; ...`, or `line 20: Record Mismatch: 24 fields expected  but 25 fields found`, exit code 255 | #105 |
| `xmltompc80col.py` | a pre-1925 provID such as `A899 CA` | crashed: `invalid provID A899 CA` | packed as its year, `I99C00A` ([#100](https://github.com/IAU-ADES/ADES-Master/issues/100)) | #105 |
| `mpc80coltoxml.py` | a pre-1925 packed provID such as `I61E00A` | `1861 EA` | `A861 EA`, the MPC's form for a year before 1925 | #105 |
| `xmltompc80col.py` | a radar record with `ref` `MPC 12345` | written as given, pushing the receiver code out of its columns | packed (`12345`), in the same way as optical lines | #116 |
| `xmltompc80col.py` | a roving observer's altitude (`pos3`) such as `2100.5` | overflowed its 5 columns, shifting the rest of the line | rounded to whole metres (` 2101`); one that cannot fit is an error | #116 |
| `xmltompc80col.py` | a radar `com` other than `0` or `1` | crashed | a clear error | #116 |

No test input had radar or rover records. This is why nobody saw the last
three defects before.

## Python code that imports the tool modules

- **`psvtoxml.psvtoxml()` raises an exception on bad input**
  (`ades.AdesError`, a `RuntimeError`, with the line). Before, it printed
  the error and stopped the whole process. The command still prints the
  error and exits with code 255.
- **The validator functions** (`valsubmit.valsubmit()` and the others) now
  return a result (`ok`, `errors`). Before, they returned `None`. By
  default they still print and write `<schema>.file`. `report=False` stops
  that.
- **You can call them many times, and from parallel threads.** Before,
  data left over from one call could change the next call.
- **Nothing was removed.** The internal functions and variables of the
  converters, such as `psvtoxml.parsePSV` and `xmltopsv.processAdesElement`,
  kept their state in the module. This state now lives in a parser or
  writer object, one for each conversion. The old names still work. They
  are now thin wrappers: small functions that use one shared object. They
  give the same output (`tests/test_legacy_names.py`). Like the originals, they are not
  safe to use from two threads at the same time. The conversion functions
  and the new API are safe.

## Installation

- **The package needs Python 3.9 or later**, and its metadata says so.
- **`json5` and `pyyaml` are no longer installed.** iau-ades never used
  them. Code that imports either of them must list it in its own
  requirements.
- **`ades.__version__`** gives the installed version. From 1.0.0, version
  numbers follow semantic versioning ([VERSIONING.md](../VERSIONING.md)).
