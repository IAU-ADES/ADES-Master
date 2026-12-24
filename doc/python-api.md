# Reading, validating and writing ADES from Python

`iau-ades` reads ADES XML and PSV into memory. The command-line tools use
the same code, so both read ADES in the same way.

New to iau-ades? Start with [getting-started.md](getting-started.md).

> **Reading is not validating.** `ades.read()` accepts any document that it
> can read without losing part of it. The document may still be invalid
> ADES, for example with a required field missing.
> Use `ades.validate_document()` to check it.

```python
import ades
from pathlib import Path

doc = ades.read(Path("observations.psv"))
```

## What `read()` accepts

```python
ades.read(source, *, format=None, encoding=None)
```

- **`source`** is the document as `str` or `bytes`, a path such as
  `pathlib.Path`, or a file object opened in binary mode (`"rb"`). A `str`
  is always the document itself, never a file name.
- **`format`** is `"xml"` or `"psv"`. Without it, the first character that
  is not blank decides: `<` means XML and `#` means PSV.
- **`encoding`** is for bytes and files. Without it, `read()` uses UTF-8,
  or UTF-16 or UTF-32 if the document starts with a byte-order mark, or the
  encoding that an XML file declares. For any other encoding, give its
  Python name, such as `"latin-1"`.

`read()` does not load DTDs, expand entities or use the network, and it
refuses XML with a `<!DOCTYPE>`. The safety limits of libxml2 also apply:
for example, elements cannot be nested more than 256 deep.

## Records and contexts

```python
for record in doc.records():
    record.type                      # "optical", "offset", "occultation" or "radar"
    record["obsTime"]                # "2023-07-06T00:17:43.77Z"
    record.get("mag")                # None if the record has no mag
    "rmsRA" in record                # True or False
    dict(record.fields)              # every field, name to value
    record.source                    # where it is in the file
    record.context                   # its obsBlock's ObsContext, or None

for context in doc.contexts():
    context.get("observatory", "mpcCode")    # "F51"
    context.get_all("observers", "name")     # ["A. Smith", "B. Jones"]
    context.get("fundingSource")             # a section with text and no fields
    context.sections()                       # ["observatory", "submitter", ...]

doc.format      # "xml" or "psv"
doc.version     # "2022", as the file declares it
doc.tree        # the lxml tree, as psvtoxml would write it for a PSV file
```

- **Every value is a string**, exactly as written, so no digit is lost. A
  comment inside an XML value is not part of the value.
- **Records come in file order.** A record outside an `obsBlock` has the
  `context` `None`.
- **A record of an unknown type** is not skipped. Validation rejects it.
- **Stand-alone residuals** (`opticalResidual`, `radarResidual`) are not
  observations. `doc.residuals()` returns them.
- **A field that holds other elements** (only `localUse` may) is not in
  `fields`. Use `record.element`.

## Designations, positions and typed values

```python
record.designation()        # ObjectId(field="permID", value="433"), or None
record.position_kind()      # "absolute", "offset" or None
record.position_fields()    # ("ra", "dec"), ("deltaRA", "deltaDec"), ("dist", "pa"), or None
record.get_float("ra")      # 215.1, or None if absent or empty
record.get_decimal("ra")    # Decimal("215.100"): every digit as written
record.get_int("nStars")    # 183
record.get_time()           # obsTime as an aware UTC datetime
```

**`designation()`** returns the first of `permID`, `provID` and `artSat`
that the record has. An unidentified tracklet has only a `trkSub`, which is
unique only inside one submission. So do not use `record.get("trkSub")`
alone to group observations from several files.

**`position_fields()`** depends on the record type. It is `None` if one
field of the pair is missing.

| Record type | Kind | Fields | Units | Relative to |
|---|---|---|---|---|
| optical | `"absolute"` | `ra`, `dec` | degrees (J2000.0 astrometric) | |
| offset | `"offset"` | `deltaRA`, `deltaDec` | arcseconds; `deltaRA` is Δ(RA·cos Dec) | `obsCenter` |
| offset | `"offset"` | `dist`, `pa` | arcseconds; position angle in degrees | `obsCenter` |
| occultation | `"offset"` | as for offset | as for offset | the star at `raStar`, `decStar` (degrees) |
| radar, other | `None` | | | |

**The `get_` methods** return `None` for a field that is absent or empty.
They raise `AdesError`, with the line, for a value they cannot convert:

- a number that is not plain decimal, such as `nan` or `inf`;
- for `get_float()`, a number too large or too small for a float;
- for `get_time()`, a leap second (`23:59:60`) or a fraction finer than a
  microsecond, because a `datetime` cannot hold them. `24:00:00Z` is
  midnight at the end of the day.

## Fields of each record type

```python
ades.always_required_fields("optical")      # ("mode", "stn", "obsTime", "ra", "dec", "astCat")
ades.allowed_fields("optical")              # every field ADES defines for it, in order
ades.allowed_fields("optical", "submit")    # those a submission may have
ades.allowed_fields("observatory")          # any element with fields
```

Both come from `adesmaster.xml`, so you do not need your own lists. For an
element that ADES does not define, they raise `ValueError`.

**`always_required_fields()` does not give everything that is required.**
It leaves out a requirement that one of several fields can meet, such as
the identifier. So an optical record with only these fields is invalid.

## Where things are in the file

```python
str(record.source)          # "line 12" for PSV, "record 3, line 40" for XML
record.source.line          # 12
record.source.record        # 3: its position among the records
record.source.header_line   # PSV: the line of the keyword header naming its fields
doc.source_of(element)      # the same for any element of doc.tree
```

A PSV field has the line of its record.

## Errors

`ades.read()` raises `ades.AdesError`, a `RuntimeError`, when it cannot
read the document without losing part of it. `error.line` is the line, or
`None`. `error.message` is the problem.

`read()` refuses XML that is not well-formed, a root other than `<ades>`,
an empty document, and text that it cannot decode. It also refuses PSV when:

- a `#` or `!` line has no element name, or an invalid one;
- a value has characters XML does not allow (control characters);
- a data row has more values than its keyword header names;
- a keyword header names a field twice;
- a keyword header has no data rows;
- the header names fields that match no record type.

A data row may have fewer values than its header names. The missing fields
at the end are absent.

## Validating

```python
report = ades.validate_document(doc, "submit")   # or "general".  doc can also be
                                                  # anything that read() takes
report.ok                     # True if the document has no error
report.error_count            # errors in the whole document
for issue in report.issues:   # the issues, in file order
    print(issue)              # "line 16: Element 'ra': ..."
```

- **Schemas.** `"submit"` is for submissions to the MPC. `"general"` is
  for observations that the MPC has processed. They are the schemas of
  `valsubmit.py` and `valgeneral.py`, so the answer is the same.
- **It finds every error**, not only the first. It prints and writes nothing.
- **`max_reported_issues=N`** limits only the list. `ok` and `error_count`
  still describe the whole document.
- **Only ADES 2022.** A document of another version gets one error, with
  `rule` `"version"`.

Each `Issue` has:

| Attribute | |
|---|---|
| `rule` | `"xsd"` for a schema error, `"version"`, or the name of a check in `ades.checks` |
| `code` | libxml2's name for a schema error, such as `"SCHEMAV_CVC_PATTERN_VALID"`; otherwise `"ADES_VERSION"` or the name of the check |
| `message` | what is wrong |
| `field` | the element with the problem: `"ra"`, `"optical"`, `"obsContext"` |
| `value` | the text of the element, or `None` |
| `record` | the position of its record, or `None` |
| `source` | its place in the file that was read |
| `path` | the element's path in `doc.tree`: `/ades/obsBlock/obsData/optical[3]/ra` |

Messages and codes of schema errors come from libxml2 and can change with
it. Filter on `code`, not on `message`.

For PSV, an error in a record is on its data line, and
`issue.source.header_line` is the line of its keyword header. An error in
an `obsContext` is on its `#` or `!` line.

### Checks beyond the standard: `ades.checks`

These checks are **not rules of ADES**, and `validate_document()` does not
run them. They are for applications that want them, such as the MPC's
ingest of submissions.

```python
late = ades.checks.future_obstimes(doc)    # obsTime later than now
late = ades.checks.future_obstimes(doc, as_of="2026-12-23T12:00:00Z",
                                   margin=datetime.timedelta(minutes=5))
for issue in late:
    print(issue)    # "line 16: obsTime 2027-01-03T04:05:06Z is later than ..."
```

It returns a list with one `Issue` for each record whose `obsTime` is later
than `as_of + margin`. `as_of` is a `datetime` or an ADES time; without it,
it is now. A `datetime` without a time zone is UTC.

### Example: accept a submission

```python
def check_submission(data: bytes) -> dict:
    try:
        doc = ades.read(data)
    except ades.AdesError as e:
        return {"accepted": False, "errors": [{"line": e.line, "message": e.message}]}
    report = ades.validate_document(doc, "submit", max_reported_issues=100)
    late = ades.checks.future_obstimes(doc)  # an MPC rule, not one of ADES
    return {
        "accepted": report.ok and not late,
        "error_count": report.error_count + len(late),
        "errors": [{"line": i.source.line, "field": i.field, "message": i.message}
                   for i in (*report.issues, *late)],
    }
```

## Writing

```python
doc.to_xml()     # the XML text psvtoxml writes for this file
doc.to_psv()     # the PSV text, in the layout xmltopsv writes
```

Both return a `str`. **They never drop data without telling you**: if a
format cannot hold something, they raise `AdesError`, with its line.

- **`to_xml()`** keeps every element, value, attribute and comment. Encode
  the text as UTF-8 to write a file.
- **`to_psv()`** keeps every record, its context and every value that is
  not empty. It leaves out comments. It refuses:
  - a stand-alone residual, an unknown record type, or two record types in
    one `obsData`;
  - a field named twice in a record, a field that holds other elements, an
    attribute, or an `obsBlock` with no records;
  - a `|` in a field, or a line break in any value;
  - an `<ades>` element with no version;
  - a value that its column cannot hold, such as text in a number field.

### MPC 80-column format (obs80)

```python
doc.to_obs80()                    # the text xmltompc80col writes
doc.to_obs80(header=False)        # without COD, CON, OBS... (--noHeader)
doc.to_obs80(low_precision=True)  # xmltompc80col --lowPrec
record.obs80_lines()              # the one or two lines of one record
```

obs80 holds only part of ADES, so these leave out every field that has no
obs80 column. They raise `AdesError`, with the line, for a record type that
obs80 does not have, a missing field that obs80 needs, and a value that
does not fit.

**From fields in a dict**, for example from a database:

```python
from ades import obs80writer

fields = {"permID": "433", "mode": "CCD", "stn": "568",
          "obsTime": "2024-01-02T03:04:05.6Z", "ra": "123.456789",
          "dec": "-12.345678", "astCat": "Gaia2", "mag": "15.2", "band": "G"}
obs80writer.opticalLines(fields)  # also for occultation records
obs80writer.opticalLines(fields, low_precision=True)
obs80writer.radarLines(radar_fields)
```

They return a list of lines. They raise `RuntimeError` for a value that
obs80 cannot hold, and `KeyError` for a missing field that obs80 needs.

### Changing a document

Change the tree with lxml, then call `doc.updated()`:

```python
for record in doc.records():
    if record.get("stn") == "F51":
        record.element.find("astCat").text = "Gaia3"
doc = doc.updated()    # record numbers and values now match the changed tree
report = ades.validate_document(doc)
psv = doc.to_psv()
```

- **A `Record` does not follow changes** to its element. Get the records again.
- **Nothing checks a change when you make it.** For valid XML, the fields
  must be in the order that ADES gives them.
- An element that you add has the line of the nearest element above it.

## Where the API and the command-line tools differ

The command-line tools keep their behaviour, because scripts depend on it.

| Input | `ades.read()` | `psvtoxml` |
|---|---|---|
| PSV starting with a byte-order mark | read | refused |
| PSV keyword header with no data rows | refused | accepted; the header is dropped |

| Input | `ades.validate_document()` | `valsubmit.py`, `valgeneral.py` |
|---|---|---|
| A document of version 2017 | one error: the version | every error of the 2022 schema |
| XML without an XML declaration | not reported | a notice; the result does not change |

| Input | `doc.to_psv()` | `xmltopsv` |
|---|---|---|
| A comment inside a value | written whole | cut at the comment |
| A field named twice, `localUse` content, an attribute, or a `\|` or line break in a value | refused | data is lost or the line is wrong |
| A text field with several ".", such as a `ref` of `Ann. Dearborn Obs. 4, 11, 9` | written | refused |
| XML comments between elements | left out | fails |

| Input | `doc.to_obs80()` | `xmltompc80col` |
|---|---|---|
| An `offset` or stand-alone residual record | refused | reported on standard output, left out |
| A record missing a field obs80 needs | `AdesError` with the field and the line | `KeyError` |
| A comment inside a value | written whole | cut at the comment |
| An `obsBlock` with no records, after one with records | the earlier records written once | written again |

## Public API and stability

The supported library API is the list of names in `ades.__all__`:

| Name | What it is |
|---|---|
| `read()` | read XML or PSV into an `AdesDocument` |
| `validate_document()` | validate a document, giving a `ValidationReport` of `Issue`s |
| `AdesDocument`, `Record`, `ObsContext`, `Source`, `ObjectId` | a document and its parts |
| `Issue`, `ValidationReport` | the results of validating |
| `checks` | the module of checks beyond the standard |
| `AdesError` | raised for a document that cannot be read or written |
| `always_required_fields()`, `allowed_fields()` | field lists from `adesmaster.xml` |
| `__version__` | the package's version (`"unknown"` in a checkout that was never built) |

These are also supported: the command-line tools, the existing functions of
their modules (such as `psvtoxml.psvtoxml()`), and `opticalLines()` and
`radarLines()` of `ades.obs80writer`.
Everything else can change in any release. See `VERSIONING.md`.

## Threads and large files

Separate calls can run at the same time in different threads. Use each
document in only one thread at a time.

Reading a PSV file takes about 1 second per 100,000 observations.
Writing them takes about 2 seconds as PSV and 0.1 seconds as XML.
