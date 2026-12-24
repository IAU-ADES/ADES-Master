# Reading, validating and writing ADES from Python

`iau-ades` reads ADES XML and PSV into memory with `ades.read()`,
validates it with `ades.validate_document()`, and writes it as text with
`doc.to_xml()`, `doc.to_psv()` and `doc.to_obs80()`. The command-line
converters and validators use the same code. So every tool that reads,
validates or writes ADES this way does it in the same way.

New to iau-ades? Start with [getting-started.md](getting-started.md), a
short introduction with a worked example.

> **Reading is not validating.** `ades.read()` succeeds for any document it
> can read without losing part of it. That does not mean that the document
> is valid ADES, or that the MPC will accept it. For example, a record may
> miss required fields, have impossible values, or have an unknown type.
> Validation is a separate step: see `ades.validate_document()` below.

## Install and import

```
python -m pip install iau-ades
```

```python
import ades
from pathlib import Path

doc = ades.read(Path("observations.psv"))
```

## What `read()` accepts

```python
ades.read(source, *, format=None, encoding=None)
```

- **`source`** is the document as `str` or `bytes`, a file as an
  `os.PathLike` such as `pathlib.Path`, or a binary file object. A binary
  file object is any object whose `read()` returns bytes, for example a
  file that a web framework receives as an upload, or a file opened with
  `"rb"`. `read()` reads a file object to its end. It refuses a file
  object opened in text mode, because its bytes are already decoded. A
  `str` is always the document itself, never a file name:
  `ades.read("obs.psv")` tries to read the seven characters `obs.psv` as
  ADES. It fails, with a hint to pass a `Path`.
- **`format`** is `"xml"` or `"psv"`. Without it, the first character that
  is not blank decides: `<` means XML and `#` means PSV (whose first line
  is `# version=2022`). `read()` refuses a document that starts with any
  other character. It does not guess.
- **`encoding`** applies to bytes and files. Without it, `read()` reads a
  document as UTF-8, or as UTF-16 or UTF-32 if it starts with a byte-order
  mark. An XML document may also declare its encoding. Any other encoding,
  for example Latin-1 or UTF-16 without a byte-order mark, needs
  `encoding=`. It takes any name that Python knows, for XML and for PSV
  (`"latin-1"`, `"utf-16-le"`). The reader never guesses.

`read()` parses XML without loading DTDs, expanding entities or using the
network. It refuses a document with a `<!DOCTYPE>`, because ADES does not
use one and submissions come from outside. The safety limits of libxml2
also apply, and they depend on its version and build. libxml2 refuses
elements nested more than 256 deep, and most builds also refuse a single
text value over 10 MB.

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

- **Every value is a string**, exactly as written. The reader converts
  nothing, so it loses no precision, trailing zero, sign or leading zero.
  A comment inside an XML value is not part of the value:
  `<ra>325.5<!-- -->89699</ra>` gives `"325.589699"`, as the schema reads it.
- **Records come in file order.** They include the records of every
  `obsBlock`, and any records written outside an `obsBlock` (their
  `context` is `None`).
- **A record of an unknown type** is not skipped: `records()` returns it,
  with its element name as `type`. Validation rejects it.
- **Stand-alone residuals** (`opticalResidual`, `radarResidual`) are not
  observations, so `records()` leaves them out; `doc.residuals()` returns
  them.
- **A field holding other elements** (only `localUse` may) is not in
  `fields`; use `record.element`.

## What a record observed, and typed values

```python
record.designation()        # ObjectId(field="permID", value="433"), or None
record.position_kind()      # "absolute", "offset" or None
record.position_fields()    # ("ra", "dec"), ("deltaRA", "deltaDec"), ("dist", "pa"), or None
record.get_float("ra")      # 215.1, or None if absent or empty
record.get_decimal("ra")    # Decimal("215.100"): every digit as written
record.get_int("nStars")    # 183
record.get_time()           # obsTime as an aware UTC datetime
```

None of these methods checks that the record is valid ADES. Validation does that.

### Designations and identifiers

- **`designation()`** names the observed object. It tries `permID`, then
  `provID`, then `artSat`, in the order of `adesmaster.xml`'s MPCID group.
  It returns the first one found, or `None`. A designation names the same
  object in every file.
- An unidentified tracklet has no designation, only a `trkSub`:
  `record.get("trkSub")`. The observer chooses the `trkSub`, and it is
  unique only inside one submission. So it is **not a key across files**:
  two submissions can use the same `trkSub` for unrelated tracklets. To
  group observations from several files, use `designation()`, or use
  `trkSub` together with its submission.
- `designation()` does not check that the record has the identifier its
  type requires. A radar record needs a designation. An optical record
  needs a designation or a `trkSub`. Validation checks that.
- The MPC's tracklet identifiers, `trkID` (globally unique) and `trkMPC`,
  are fields like any other: `record.get("trkID")`.

### Positions

`position_fields()` uses the record type, whatever fields the record
has. `position_kind()` tells you which kind it found:

| Record type | Kind | Fields | Units | Relative to |
|---|---|---|---|---|
| optical | `"absolute"` | `ra`, `dec` | degrees (J2000.0 astrometric) | |
| offset | `"offset"` | `deltaRA`, `deltaDec` | arcseconds; `deltaRA` is Δ(RA·cos Dec) | `obsCenter` |
| offset | `"offset"` | `dist`, `pa` | arcseconds; position angle in degrees | `obsCenter` |
| occultation | `"offset"` | `deltaRA`, `deltaDec`, or `dist`, `pa` | as for offset | the star at `raStar`, `decStar` (degrees) |
| radar, other | `None` | | | |

A record with only one field of its pair gives `None`, because validation
rejects it.
`ades.fields.POSITION_FIELDS` holds this table's pairs.

### Typed values

The getters convert a value only when you call them: `fields` keeps
strings. Each getter returns `None` for a field that is absent or empty.
It raises `AdesError`, with the record's line, for a value it cannot read:
`"line 16: nStars of record 2: 'x' is not an integer"`.

- **Numbers** must be plain decimal numbers in ASCII digits. The getters
  refuse `nan`, `inf` and digits of other writing systems. `get_float()`
  refuses a value that a float cannot hold: too large (`1e309`), or so
  small that it would become zero (`1e-400`). `get_decimal()` keeps every
  digit, and any exponent that a `Decimal` can hold. `get_int()` refuses
  integers longer than Python will read (4,300 digits by default, in
  Python 3.10.7 and 3.9.14 and later).
- **`get_time()`** reads `24:00:00Z` as midnight at the end of the day.
  ADES allows this. It refuses a value that a `datetime` cannot hold
  exactly: a leap second (`23:59:60`), or a fraction smaller than a
  microsecond. ADES allows at most six digits of fraction in an ordinary
  time, but any number of digits in a leap second. Use `get()` for the text.
- `validate_document()` compares times exactly, without `datetime`. So
  leap seconds and every digit of a fraction count.

### Fields of each record type

```python
ades.always_required_fields("optical")      # ("mode", "stn", "obsTime", "ra", "dec", "astCat")
ades.allowed_fields("optical")              # every field ADES defines for it, in order
ades.allowed_fields("optical", "submit")    # those a submission may have
ades.allowed_fields("observatory")
```

Both come from `adesmaster.xml`, so a caller does not need its own lists.
They take a record type or any ADES element with fields. For anything
else, they raise `ValueError`.

- **`always_required_fields()` gives what is always required, not
  everything that is required.** It leaves out a requirement that one of
  several fields can meet: the identifier, an offset pair, and radar's
  `doppler` or `delay` with its uncertainty. It also leaves out the fields
  an optional group requires when it is present (`mag` and `band`, an
  observer's location). So an optical record with exactly these fields is
  invalid: it has no identifier. The function reads the schemas that
  `validate_document()` uses, for contexts and blocks too:
  `ades.always_required_fields("telescope")` is `("design", "aperture",
  "detector")`.
- **`allowed_fields(element, schema)`**: with no schema, it gives every
  field ADES defines. With `"submit"`, it gives the fields a submission may
  have, without those the MPC fills in (`obsID`, `trkID`, residuals...).
  With `"general"`, it gives the fields of processed observations. For
  these two it reads the schemas that `validate_document()` uses. So it
  follows changes to `adesmaster.xml` in the same way as they do. If ADES
  defines an element but a schema leaves it out, the result is `()`.
  Today both schemas have every element with fields.

`validate_document()` decides whether a document is valid.

## Where things are in the file

`record.source` says where a record is in the file, as the user wrote it:

```python
str(record.source)          # "line 12" for PSV, "record 3, line 40" for XML
record.source.line          # 12
record.source.record        # 3: its position among the records
record.source.header_line   # PSV: the line of the keyword header naming its fields
doc.source_of(element)      # the same for any element of doc.tree
```

For PSV, a field has the line of its record. Line numbers stay correct
after line 65,535, where lxml's own line numbers stop.

## Errors

`ades.read()` raises `ades.AdesError` when it cannot read the document
without losing part of it. `error.line` is the line, if there is one.
`error.message` is the problem, without the line. `str(error)` gives both.
`AdesError` is a `RuntimeError`.

`read()` refuses XML that is not well-formed, a DOCTYPE, a root other than
`<ades>`, an empty document, and text that it cannot decode. It also
refuses PSV when:

- a `#` or `!` line has no element name, or an invalid one;
- a value has characters XML does not allow (control characters);
- a data row has more values than its keyword header names;
- a keyword header names a field twice (one value would hide the other,
  and `psvtoxml` also refuses this);
- a keyword header has no data rows;
- the header names fields that match no record type.

`read()` accepts a data row with fewer values than its header names. The
missing fields at the end are absent, in the same way as empty values.

A wrong argument raises `TypeError` (a `source` of the wrong type) or
`ValueError` (an unknown `format`).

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
  for observations that the MPC has processed. Both are the XSDs made from
  `adesmaster.xml`, the same ones that `valsubmit.py` and `valgeneral.py`
  use. The schema errors are also the same: the tests check this for
  every test input.
- **The XSD only.** `validate_document()` checks the document against the
  schema and nothing else. So it gives the same answer as `valsubmit.py`
  or `valgeneral.py` about whether the document is valid. Every issue is
  an error. Checks that are not rules of ADES are in `ades.checks`
  (below), for applications that want them.
- **It finds every error**, not only the first, so a submitter can fix
  all of them at once.
- **`max_reported_issues=N`** reports at most N issues, and then
  `report.truncated` is True. This limits only the report. The function
  still finds every issue, so `ok` and `error_count` always describe the
  whole document.
- **Versions.** Both schemas are for ADES 2022
  (`ades.validator.versions()`). `read()` can read a document of another
  version, such as 2017. But validating it gives one error, with `rule`
  `"version"`: "version 2017: this package validates ADES 2022 only".
  The function does not apply the 2022 schema to it, because the other
  errors would not help. You cannot validate v2017 documents as v2017.
- **Nothing is printed or written**, unlike the command-line validators.
- If `read()` refuses a document, `validate_document()` raises
  `AdesError`, as `read()` does.
- You cannot change the report: `issues` is a tuple, and `ok` and the
  counts are set when the report is made.

Each `Issue` has:

| Attribute | |
|---|---|
| `rule` | `"xsd"` for a schema error, `"version"` for a version that the schemas do not accept, or the name of a check in `ades.checks` |
| `code` | for `"xsd"`, libxml2's name for the error, such as `"SCHEMAV_CVC_PATTERN_VALID"`. `"ADES_VERSION"` for `"version"`. For a check, the name of the check |
| `message` | what is wrong. For `"xsd"`, this is lxml's message, as the validators print it |
| `field` | the element with the problem: `"ra"`, `"optical"`, `"obsContext"`, `"ades"`. For an element in a namespace, `{namespace}name` |
| `value` | the text of the element, if it is a field with a value; otherwise `None` |
| `record` | the position of the record that it is part of, or `None` |
| `source` | its place in the file that was read (see above) |
| `path` | the element's path in `doc.tree`, as lxml writes it: `/ades/obsBlock/obsData/optical[3]/ra` |

`str(issue)` is `"line 16: Element 'ra': ..."` for PSV, and
`"record 2, line 40: ..."` for XML.

`rule`, the names of the checks and the attributes above are part of the
API. The `"xsd"` codes and messages come from libxml2, and they can change
when libxml2 changes. So filter on `code`, not on `message`.

### Where a PSV error is

lxml reports errors in the XML that is made from a PSV file, and the user
never sees that XML. So `validate_document()` gives the place of each
error in the PSV file instead:

- an error in a field (`ra` out of range) is on the data line of the record;
- an error in a whole record (a required value left empty) is also on the
  data line of the record. `issue.source.header_line` is the line of the
  keyword header that names its fields;
- an error in an `obsContext` (a missing section, a bad `aperture`) is on
  the `#` or `!` line with the problem, or on the first `#` line of the block;
- an error in the whole document (its `version`) is on line 1.

### The command-line validators

`valsubmit.py`, `valgeneral.py` and the others use the same schema code to
validate, and they report the same schema errors. So they give the same
answer as `validate_document()` about whether a document is valid.
`ades.validate` is still the module of the `validate.py` command.

### Checks beyond the standard: `ades.checks`

`ades.checks` has checks that are **not rules of ADES**.
`validate_document()` does not run them, and a document that fails one is
still valid ADES. They are for applications that want them, such as the
MPC's ingest of submissions. So each application does not need to write
its own.

```python
late = ades.checks.future_obstimes(doc)    # obsTime later than now
late = ades.checks.future_obstimes(doc, as_of="2026-12-23T12:00:00Z",
                                   margin=datetime.timedelta(minutes=5))
for issue in late:
    print(issue)    # "line 16: obsTime 2027-01-03T04:05:06Z is later than ..."
```

- **`future_obstimes(doc, as_of=None, margin=timedelta(0))`** returns one
  `Issue` for each record whose `obsTime` is later than `as_of + margin`,
  with rule `"obsTime-future"`, in file order. `as_of` is a `datetime` or
  an ADES time. If you do not give it, it is now. Give it if the results
  must not depend on when the check runs. `margin` gives extra time,
  because an observer's clock may be wrong. A `datetime` without a time
  zone is UTC.
- It compares times exactly, including leap seconds, `24:00:00` and
  fractions finer than a microsecond. It does not report an absent or
  malformed `obsTime`: `validate_document()` does that.
- Each issue gives its place in the file in the same way as the issues of
  `validate_document()`, so an application can report both together.

Both schemas already check some rules, so `ades.checks` does not repeat
them. A record must identify its object (`permID`, `provID` or `artSat`)
or its tracklet (`trkSub` or `trkID`). It cannot have only half of an
`ra`/`dec` pair or of an offset pair. A date must be possible. `read()`
refuses a PSV keyword header that names a field twice. Nothing checks that
each `obsID` in a file is unique: the MPC assigns `obsID`, and it must be
unique across all observations, not only in one file.

### Accepting a submission

```python
import ades

def check_submission(data: bytes) -> dict:
    try:
        doc = ades.read(data)
    except ades.AdesError as e:
        # read() cannot read the file without losing part of it
        return {"accepted": False, "errors": [{"line": e.line, "message": e.message}]}
    report = ades.validate_document(doc, "submit", max_reported_issues=100)
    late = ades.checks.future_obstimes(doc)  # an MPC rule, not one of ADES
    return {
        "accepted": report.ok and not late,
        "error_count": report.error_count + len(late),
        "errors": [
            {"line": i.source.line, "record": i.record, "field": i.field,
             "rule": i.rule, "code": i.code, "message": i.message}
            for i in report.issues + tuple(late)
        ],
    }
```

## Writing

```python
doc = ades.read(pathlib.Path("submission.psv"))
doc.to_xml()     # the XML text psvtoxml writes for this file
doc.to_psv()     # the PSV text, in the layout xmltopsv writes
```

Both return a `str` that ends in a newline. **They never drop data
without telling you**. If a format cannot hold something, they raise
`AdesError`.

| Writing | What is kept |
|---|---|
| XML or PSV → `to_xml()` | the tree: every element, value, attribute and comment. If you read it back, you get the same tree, except for the indentation |
| PSV → `to_psv()` | every record, its context, and every value |
| XML → `to_psv()` | every record, its context, and every non-empty value. It leaves out comments, because they are not data. It refuses anything else that PSV cannot hold (see below) |

`to_psv()` does not write empty fields, because PSV cannot show the
difference between an empty field and a missing one. Values are written
without blanks before or after them, which is how `read()` compares them.

- **`to_xml()`** gives indented text, with an XML declaration that names
  UTF-8. Encode it as UTF-8 to write a file. It is the text that
  `psvtoxml` writes with its default encoding, UTF-8.
- **`to_psv()`** puts the fields in columns, as `xmltopsv` does. For every
  file that `xmltopsv` can convert, it writes the same text. It raises
  `AdesError` for the cases below. The error gives the line of the element
  in the file that was read.
  - a stand-alone residual (`opticalResidual`, `radarResidual`), which has
    no PSV format, an unknown record type, or record types mixed in one
    `obsData`;
  - a field named twice in a record (`xmltopsv` keeps the last value), a
    field that holds other elements, such as `localUse` with content
    (`xmltopsv` drops it), an attribute, or an `obsBlock` with no records
    (its context would join the context of the next block);
  - a value that PSV cannot delimit: a `|` in a field, or a line break in
    any value;
  - an `<ades>` element with no version;
  - a value that its column cannot hold, such as text in a number field.

  `to_psv()` aligns columns on the decimal point for the fields whose type
  in `adesmaster.xml` is a number. `xmltopsv` also aligns a text field
  whose first value has a ".". Then it fails on text with more than one
  ".", such as a `ref` of `Ann. Dearborn Obs. 4, 11, 9`. `to_psv()` writes those
  files.

Writing 100,000 observations takes about 1 second as PSV and 0.1 seconds
as XML.

### MPC 80-column format (obs80)

```python
doc.to_obs80()                    # the text xmltompc80col writes
doc.to_obs80(header=False)        # without COD, CON, OBS... (--noHeader)
doc.to_obs80(low_precision=True)  # xmltompc80col --lowPrec
record.obs80_lines()              # the lines of one record, a list
```

obs80 holds only part of ADES. The lines leave out every field that has
no obs80 column, so this writer loses data on purpose. It is the only
writer that does. For every file that `xmltompc80col` can convert,
`to_obs80()` writes the same text. `record.obs80_lines()` gives one line,
or two. A radar record always has two. An optical record has a second
line for the position of a roving observer (`sys` `WGS84`) or a
satellite (`ICRF_AU`, `ICRF_KM`).

Both raise `AdesError`, with the line of the record, for:

- a record type obs80 has no format for: `offset`, and the stand-alone
  residuals (`xmltompc80col` reports these on standard output and leaves
  them out);
- a record missing a field obs80 needs, such as `astCat`;
- a value obs80 cannot hold or has no code for, such as a designation it
  cannot pack (a `trkSub` of 9 characters) or an unknown `mode`.

For an 8-character `trkSub`, `packUtil` prints a warning to standard
error and drops the first character, as `xmltompc80col` does.

**From fields in a dict.** A program may have the fields of an
observation but no ADES document, for example from a database. It can
make the lines with `ades.obs80writer`:

```python
from ades import obs80writer

fields = {"permID": "433", "mode": "CCD", "stn": "568",
          "obsTime": "2024-01-02T03:04:05.6Z", "ra": "123.456789",
          "dec": "-12.345678", "astCat": "Gaia2", "mag": "15.2", "band": "G"}
obs80writer.opticalLines(fields)  # also for occultation records
obs80writer.radarLines(fields)
obs80writer.opticalLines(fields, obs80writer.LOW_PREC_TIME,
                         obs80writer.LOW_PREC_RA, obs80writer.LOW_PREC_DEC)
```

They return a list of lines. They raise `RuntimeError` for a value that
obs80 cannot hold, and `KeyError` for a missing field that obs80 needs.
`xmltompc80col.printOpticalLine()` and `printRadarLine()` still print the
same lines to `xmltompc80col.encodedout`.

`xmltompc80col` wrote two kinds of line wrongly. Both are now fixed,
also in the command:

- **Radar `ref`**: it was written as given (`MPC 12345`), so the
  receiver moved out of its columns. It is now packed (`12345`), as in
  optical lines.
- **Roving observer altitude** (`pos3`, `sys` `WGS84`): it was written
  as given, so `2100.5` took more than its 5 columns. It is now rounded
  to whole metres (`2101`). An altitude that does not fit in 5 columns
  raises an error.

### Changing a document

To change a document, change its tree with lxml, through
`record.element` or `doc.tree`. `to_xml()` and `to_psv()` write the tree
as it is when you call them:

```python
for record in doc.records():
    if record.get("stn") == "F51":
        remarks = record.element.find("remarks")
        if remarks is None:  # a record has at most one remarks
            remarks = etree.SubElement(record.element, "remarks")
        remarks.text = "checked"
report = ades.validate_document(doc.updated())
psv = doc.to_psv()
```

- **Each `Record` is a snapshot** of its element at the time it was made.
  `record["mag"]` does not change when `record.element` changes. Call
  `doc.records()` again to get records with the new values.
- **`doc.updated()`** gives a document for the tree as it is now. Its
  record numbers, and the records that issues and sources name, include
  the records you added or removed. Use it to validate a changed
  document. Elements added to the tree have no line of their own. Their
  source is the line of the nearest element that was read.
- **Nothing checks your changes when you make them.** For the XML to be
  valid, a field must be in the place that ADES gives it among the other
  fields. For example, `remarks` comes after the measurement and before
  any residual fields. PSV puts fields in its own order.

## Where the API and the command-line tools differ

The command-line tools keep their behaviour, because scripts depend on it.
In a few places, the API is stricter or accepts more:

| Input | `ades.read()` | `psvtoxml` |
|---|---|---|
| PSV starting with a byte-order mark | read | refused: "first line of PSV must specify version" |
| PSV keyword header with no data rows | refused: the header would be dropped | accepted; the header is dropped |

| Input | `ades.validate_document()` | `valsubmit.py`, `valgeneral.py` |
|---|---|---|
| A document of version 2017 | one error: the version | every error of the 2022 schema, including the version error |
| XML without an XML declaration | not reported: the declaration is optional in XML, and PSV has none | a notice, "has no XML declaration"; the result does not change |

| Input | `doc.to_psv()` | `xmltopsv` |
|---|---|---|
| A comment inside a value, `<ra>325.5<!-- -->89699</ra>` | written whole: `325.589699` | cut at the comment: `325.5` |
| A field named twice, `localUse` content, an attribute, or a `\|` or line break in a value | refused | written: it keeps one value, drops the rest, or garbles the line |
| A text field with several ".", such as a `ref` of `Ann. Dearborn Obs. 4, 11, 9` | written | refused |
| XML comments between elements | left out | fails |

| Input | `doc.to_obs80()` | `xmltompc80col` |
|---|---|---|
| An `offset` or stand-alone residual record | refused | reported on standard output, left out |
| A record missing a field obs80 needs | `AdesError` naming the field and the record's line | `KeyError` |
| A comment inside a value | written whole | cut at the comment |
| An `obsBlock` with no records, after one with records | the earlier records written once | written again |

## Public API and stability

The supported library API is the list of names in `ades.__all__`:

| Name | What it is |
|---|---|
| `read()` | read XML or PSV into an `AdesDocument` |
| `validate_document()` | validate a document, giving a `ValidationReport` of `Issue`s |
| `AdesDocument`, `Record`, `ObsContext`, `Source`, `ObjectId` | a document and its records, contexts, sources and designations |
| `Issue`, `ValidationReport` | the results of validating |
| `checks` | the module of checks beyond the standard, such as `checks.future_obstimes()` |
| `AdesError` | raised for a document that cannot be read or written |
| `always_required_fields()`, `allowed_fields()` | field lists from `adesmaster.xml` |
| `__version__` | the package's version, such as `"1.0.0"` (`"unknown"` in a checkout that was never built) |

The command-line tools (`valsubmit.py`, `psvtoxml.py` and the others)
are still supported, so that old code keeps working. The same is true
for the existing functions of their modules (`psvtoxml.psvtoxml()`,
`valsubmit.valsubmit()` and the rest). It is also true for
`ades.obs80writer.opticalLines()` and `radarLines()`, with the precision
constants `PREC_TIME`, `PREC_RA`, `PREC_DEC` and their `LOW_PREC_`
forms. These make obs80 lines from fields held in a dict. Everything
else in `ades.*` is internal and can change in any release.
`VERSIONING.md` says which version number each kind of change needs.

## Threads and large files

Separate calls of `ades.read()`, `ades.validate_document()`,
`to_xml()`, `to_psv()` and `to_obs80()` may run in parallel threads. Each
thread validates with its own copy of the schemas, and each write keeps its
state in its own call. Only one thread at a time should use a document.

Reading a PSV file takes about 5 seconds per 100,000 observations. It keeps
in memory the XML tree, plus one source entry for each observation and
each context line.
