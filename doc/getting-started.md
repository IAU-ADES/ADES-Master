# Getting started with iau-ades

`iau-ades` is the reference software for ADES, the IAU's Astrometry Data
Exchange Standard: the format in which observers, surveys and the Minor
Planet Center exchange observations of asteroids, comets and other
objects. It checks ADES files against the standard and converts them
between formats.

It can be used in two ways:

- **from the command line**, with tools such as `valsubmit.py` and
  `psvtoxml.py`, which read and write files;
- **from Python**, where a program can read, check, inspect and write
  ADES entirely in memory, without temporary files.

This page is a short introduction to both. The full reference for Python
is [python-api.md](python-api.md).

## Install

```
python -m pip install iau-ades
```

It needs Python 3.9 or later.

## Words used on this page

| Word | Meaning |
|---|---|
| ADES XML | The XML form of an ADES file |
| PSV | The "pipe-separated values" form of an ADES file: one observation per line, with fields separated by `\|`. Easier to read and write by hand |
| Record | One observation, such as one optical position |
| Context | The information shared by a block of observations: observatory, submitter, observers, telescope |
| Schema | The rules of the standard: which fields exist, which are required, and which values they may hold |
| `submit` and `general` | The two sets of rules. `submit` is for sending observations to the MPC. `general` is for exchanging them, and allows fields that only the MPC fills in |

## An example file

This PSV file holds two observations. The second has a mistake: its
declination, +95.6°, is impossible, since a declination lies between −90°
and +90°.

```
# version=2022
# observatory
! mpcCode J95
# submitter
! name P. Birtwhistle
# observers
! name P. Birtwhistle
# measurers
! name P. Birtwhistle
# telescope
! design Schmidt-Cassegrain
! aperture 0.41
! detector CCD
provID   |mode|stn |obsTime                |ra        |dec      |rmsRA|rmsDec|astCat|mag |band
2023 MQ5 |CCD |J95 |2023-07-06T00:17:43.77Z|273.13141 |+40.61177|0.11 |0.12  |Gaia2 |20.2|G
2023 MQ5 |CCD |J95 |2023-07-06T00:27:12.50Z|273.13502 |+95.61312|0.11 |0.12  |Gaia2 |20.3|G
```

## Checking it from the command line

The command-line checkers read XML, so a PSV file is converted first:

```
psvtoxml.py obs.psv obs.xml
valsubmit.py --report-all-errors obs.xml
```

`valsubmit.py` prints the result and also writes it to `valsubmit.file`:

```
submit has failed:
  line 43: Element 'dec': [facet 'maxInclusive'] The value '+95.61312' is greater than the maximum value allowed ('90.0').
```

Two things to know:

- **Line 43 is a line of `obs.xml`**, the converted file, not of the PSV
  file the observer wrote.
- **The exit code is 0 whether the file passes or fails.** A script must
  read the printed result to tell which.

These tools work as they always have, and will keep doing so.

## Checking it from Python

```python
import pathlib
import ades

doc = ades.read(pathlib.Path("obs.psv"))
report = ades.validate_document(doc, "submit")

print(report.ok)
for issue in report.errors:
    print(issue)
```

```
False
line 16: Element 'dec': [facet 'maxInclusive'] The value '+95.61312' is greater than the maximum value allowed ('90.0').
```

- **Line 16 is the line of the PSV file** that holds the mistake.
- **Nothing is printed or written** unless the program does so. The
  program gets the result as data: whether the file passes, and for each
  problem its line, its field, its value and the rule it breaks. A
  service can turn that into a reply to the submitter.
- **Every problem is reported**, not only the first, so a submitter can
  fix them all at once.
- **XML and PSV are read the same way.** `ades.read()` also takes the
  document's text, or the bytes of an upload, so no file is needed.

If the file cannot be read at all (broken XML, or a PSV line with the wrong
number of fields), `ades.read()` raises `ades.AdesError`, with the line
where reading stopped.

## Reading the observations

```python
for record in doc.records():
    print(record.designation(), record["obsTime"], record.get_float("ra"),
          record.context.get("observatory", "mpcCode"))
```

```
ObjectId(field='provID', value='2023 MQ5') 2023-07-06T00:17:43.77Z 273.13141 J95
ObjectId(field='provID', value='2023 MQ5') 2023-07-06T00:27:12.50Z 273.13502 J95
```

Values are kept as the text in the file, so no digits or trailing zeros
are lost. Ask for a number or a time when one is needed: `get_float()`,
`get_decimal()`, `get_int()` or `get_time()`.

## Converting and writing

```python
xml_text = doc.to_xml()   # the same text psvtoxml.py writes
psv_text = doc.to_psv()   # the same layout xmltopsv.py writes
obs80 = doc.to_obs80()    # the MPC 80-column lines xmltompc80col.py writes
```

A program can change observations in memory and then write the result.
If something cannot be written as PSV without being lost, such as a field
given twice, `to_psv()` refuses with `ades.AdesError` rather than drop it
silently. The 80-column format holds only part of ADES, so `to_obs80()`
leaves out what it has no column for, and refuses records it cannot
write at all, such as offsets. [python-api.md](python-api.md#writing)
explains how.

## For people who already use iau-ades

- **Nothing you use today is removed or renamed.** The command-line tools
  keep their names, arguments, output and `.file` files. Python functions
  such as `valsubmit.valsubmit()` keep working, and still print and write
  `.file` by default; pass `report=False` to stop that.
- **`psvtoxml.py` has three fixes.** Its errors give the line number. A
  file without a final newline no longer loses the last character of its
  last value. A field named twice in a header is refused, where the second
  value used to replace the first silently.
- **Everything else is new:** `ades.read()`, `ades.validate_document()`,
  the record accessors, and `to_xml()`, `to_psv()` and `to_obs80()`.
- **`xmltompc80col.py` has two fixes**, for records no test file had: a
  radar line's reference is packed, as in optical lines, and a roving
  observer's altitude is rounded to whole metres to fit its columns.
- **Installing `iau-ades` no longer installs `json5` or `pyyaml`**, which
  it never used. If your own code imports either, list it in your own
  requirements.
- **`ades.__version__` tells you which version is installed.** From
  1.0.0, version numbers follow semantic versioning: `VERSIONING.md` says
  what each kind of release may change.
- **All of it is tested** on Linux, macOS and Windows, with Python 3.9 to
  3.14.

## Where to go next

- [python-api.md](python-api.md): the full guide to the Python API,
  including what `validate_document()` checks beyond the schema, and where
  the API and the command-line tools differ.
- [Issue #103](https://github.com/IAU-ADES/ADES-Master/issues/103): the
  plan behind this API, and the decisions taken along the way.
