# Getting started with iau-ades

`iau-ades` is the reference software for ADES, the IAU's Astrometry Data
Exchange Standard. Observers, surveys and the Minor Planet Center (MPC)
use this format to exchange observations of asteroids, comets and other
objects. `iau-ades` checks ADES files against the standard. It also
converts them from one format to another.

You can use it in two ways:

- **from the command line**, with tools such as `valsubmit.py` and
  `psvtoxml.py`, which read and write files;
- **from Python**, where a program can read, check, inspect and write
  ADES fully in memory, without temporary files.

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
| PSV | The "pipe-separated values" form of an ADES file: one observation per line, with `\|` between the fields. People find it easier to read and write by hand |
| Record | One observation, such as one optical position |
| Context | The information shared by a block of observations: observatory, submitter, observers, telescope |
| Schema | The rules of the standard: which fields exist, which are required, and which values they can hold |
| `submit` and `general` | The two sets of rules. `submit` is for sending observations to the MPC. `general` is for exchanging them. It allows fields that only the MPC fills in |

## An example file

This PSV file holds two observations. The second has a mistake. Its
declination is +95.6°, which is impossible: a declination is always
between −90° and +90°.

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

The command-line checkers read XML, so first convert the PSV file:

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
- **The exit code is 0 when the file passes, and also when it fails.** A
  script must read the printed result to know which.

These tools work as they always did, and they will keep working that way.

## Checking it from Python

```python
import pathlib
import ades

doc = ades.read(pathlib.Path("obs.psv"))
report = ades.validate_document(doc, "submit")

print(report.ok)
for issue in report.issues:
    print(issue)
```

```
False
line 16: Element 'dec': [facet 'maxInclusive'] The value '+95.61312' is greater than the maximum value allowed ('90.0').
```

- **Line 16 is the line of the PSV file** that holds the mistake.
- **The library prints and writes nothing by itself.** The program gets
  the result as data: whether the file passes, and for each problem its
  line, its field, its value and the rule it breaks. A service can use
  this data to reply to the submitter.
- **The report lists every problem**, not only the first. So a submitter
  can fix them all at once.
- **It checks the standard and nothing more.** So it always agrees with
  `valsubmit.py` about whether a file passes. Rules that are not part of
  ADES are separate and optional. For example,
  `ades.checks.future_obstimes(doc)` lists the observations with a date in
  the future. A service such as the MPC's can use it to refuse them.
- **`ades.read()` reads XML and PSV in the same way.** It also takes the
  text of the document, or the bytes of an upload, so you do not need a
  file.

Sometimes `ades.read()` cannot read the file at all, for example broken
XML or a PSV line with the wrong number of fields. Then it raises
`ades.AdesError`, with the line where reading stopped.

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

Each value stays as the text in the file, so no digits or trailing zeros
are lost. When you need a number or a time, ask for it with `get_float()`,
`get_decimal()`, `get_int()` or `get_time()`.

## Converting and writing

```python
xml_text = doc.to_xml()   # the same text psvtoxml.py writes
psv_text = doc.to_psv()   # the same layout xmltopsv.py writes
obs80 = doc.to_obs80()    # the MPC 80-column lines xmltompc80col.py writes
```

A program can change observations in memory and then write the result.
Some things cannot be written as PSV without losing data, for example a
field given twice. Then `to_psv()` raises `ades.AdesError`. It does not
drop the data without a warning. The 80-column format holds only part of
ADES. So `to_obs80()` leaves out what it has no column for. It raises an
error for records that it cannot write at all, such as offsets.
[python-api.md](python-api.md#writing) explains how.

## For people who already use iau-ades

- **The command-line tools keep their names, arguments, output and
  `.file` files.** There are a few bug fixes. `psvtoxml.py` no longer
  loses the last character of a file, and it refuses a field named twice.
  `xmltompc80col.py` now packs pre-1925 designations, radar references
  and rover altitudes correctly. Python functions such as
  `valsubmit.valsubmit()` still work. By default they still print and
  write `.file`. Pass `report=False` to stop that.
- **[changes-to-existing-tools.md](changes-to-existing-tools.md) lists
  every change**, with before and after. Nothing is removed. Even the
  internal functions of the converter modules still work.
- **Everything else is new:** `ades.read()`, `ades.validate_document()`,
  the record accessors, and `to_xml()`, `to_psv()` and `to_obs80()`.
- **Installing `iau-ades` no longer installs `json5` or `pyyaml`.** It
  never used them. `ades.__version__` tells you which version is
  installed.
- **All of it is tested** on Linux, macOS and Windows, with Python 3.9 to
  3.14.

## Where to go next

- [notebooks/ades-demo.ipynb](notebooks/ades-demo.ipynb): a step-by-step
  tour of the API on a real submission, with its output.
- [python-api.md](python-api.md): the full guide to the Python API. It
  also describes the optional checks of `ades.checks`, which are not rules
  of ADES, and the places where the API and the command-line tools differ.
- [Issue #103](https://github.com/IAU-ADES/ADES-Master/issues/103): the
  plan for this API, and the decisions we made during the work.
- [changes-to-existing-tools.md](changes-to-existing-tools.md): every
  change to what exists today, with before and after.
- [library-api-prs.svg](library-api-prs.svg): how the work was split into
  pull requests, and which of them change the existing tools.
