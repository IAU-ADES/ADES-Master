# Getting started with iau-ades

`iau-ades` is the reference software for ADES, the IAU's Astrometry Data
Exchange Standard. Observers, surveys and the Minor Planet Center (MPC) use
ADES to exchange observations of asteroids, comets and other objects.

You can use `iau-ades` from the command line, with tools that read and write
files, or from Python, fully in memory. The full reference for Python is
[python-api.md](python-api.md).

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

- **Line 43 is a line of `obs.xml`**, not of the PSV file.
- **The exit code is 0 also when the file fails.** A script must read the
  printed result.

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
- **The report lists every problem**, as data: its line, field, value and
  rule. The library prints and writes nothing.
- **It checks the standard and nothing more**, so it always agrees with
  `valsubmit.py`. Other checks are separate: for example,
  `ades.checks.future_obstimes(doc)` lists observations with a date in the
  future.
- **`ades.read()` reads XML and PSV in the same way.** It also takes the
  text or the bytes of a document. If it cannot read a file, it raises
  `ades.AdesError`, with the line.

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

Each value stays as the text in the file, so no digit is lost. For a number
or a time, use `get_float()`, `get_decimal()`, `get_int()` or `get_time()`.

## Converting and writing

```python
xml_text = doc.to_xml()   # the same text psvtoxml.py writes
psv_text = doc.to_psv()   # the same layout xmltopsv.py writes
obs80 = doc.to_obs80()    # the MPC 80-column lines xmltompc80col.py writes
```

If PSV cannot hold something, `to_psv()` raises `ades.AdesError`. It does
not drop data. The 80-column format holds only part of ADES, so `to_obs80()`
leaves out the fields that have no column. It raises `ades.AdesError` for a
value that it cannot write, such as the declination in the example above.

## Where to go next

- [notebooks/ades-demo.ipynb](notebooks/ades-demo.ipynb): a tour of the API
  on a real submission, with its output.
- [python-api.md](python-api.md): the full guide to the Python API.
- [changes-to-existing-tools.md](changes-to-existing-tools.md): for people
  who already use iau-ades. The command-line tools keep their names,
  arguments and output, except for a few bug fixes.
- [library-api-prs.svg](library-api-prs.svg): the pull requests of
  [issue #103](https://github.com/IAU-ADES/ADES-Master/issues/103).
