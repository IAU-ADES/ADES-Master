# Reading, validating and writing ADES from Python

`iau-ades` reads ADES XML and PSV into memory with `ades.read()`,
validates it with `ades.validate_document()`, and writes it as text with
`doc.to_xml()`, `doc.to_psv()` and `doc.to_obs80()`. It is the same code the command-line
converters and validators use, so every tool that reads, validates or
writes ADES this way does it the same way.

New to iau-ades? Start with [getting-started.md](getting-started.md), a
short introduction with a worked example.

> **Reading is not validating.** `ades.read()` succeeds for any document it
> can read without losing part of it. That does not mean the document is
> valid ADES, or acceptable for submission to the MPC: a record may lack
> required fields, carry impossible values, or be of an unknown type.
> Validation is a separate step: `ades.validate_document()`, below.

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

- **`source`** is the document as `str` or `bytes`; a file as an
  `os.PathLike` such as `pathlib.Path`; or a binary file object, anything
  whose `read()` returns bytes, such as an upload a web framework hands
  over or a file opened with `"rb"`. A file object is read to its end; one
  opened in text mode is refused, as its bytes are already decoded. A
  `str` is always the document itself, never a file name:
  `ades.read("obs.psv")` tries to read the seven characters `obs.psv` as
  ADES and fails with a hint to pass a `Path`.
- **`format`** is `"xml"` or `"psv"`. Without it, the first character that
  is not blank decides: `<` for XML, `#` for PSV (whose first line is
  `# version=2022`). A document starting with anything else is refused
  rather than guessed at.
- **`encoding`** applies to bytes and files. Without it, a document is read
  as UTF-8, or as UTF-16 or UTF-32 when it starts with a byte-order mark;
  an XML document may also declare its encoding. Anything else, such as
  Latin-1 or UTF-16 without a byte-order mark, needs `encoding=`, which
  takes any name Python knows, for XML as for PSV (`"latin-1"`,
  `"utf-16-le"`). The reader never guesses.

XML is parsed without loading DTDs, expanding entities or using the
network, and a document with a `<!DOCTYPE>` is refused: ADES has no use for
one, and submissions come from outside. libxml2's safety limits apply too,
and depend on its version and build: elements nested over 256 deep are
refused, and most builds also refuse a single text value over 10 MB.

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

- **Every value is a string**, exactly as written. Nothing is converted, so
  no precision, trailing zero, sign or leading zero is lost. A comment
  inside an XML value is not part of it: `<ra>325.5<!-- -->89699</ra>` is
  `"325.589699"`, as the schema reads it.
- **Records come in file order**, with the records of every `obsBlock`, and
  any written outside an `obsBlock` (whose `context` is `None`).
- **A record of an unknown type** is returned with its element name as
  `type`, not skipped. Validation rejects it.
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

None of these checks that the record is valid ADES; validation does.

### Designations and identifiers

- **`designation()`** names the object observed: `permID`, then `provID`,
  then `artSat`, as `adesmaster.xml`'s MPCID group orders them, or `None`.
  A designation names the same object in any file.
- An unidentified tracklet has no designation, only a `trkSub`:
  `record.get("trkSub")`. A `trkSub` is chosen by the observer and is
  unique only within its submission, so it is **not a key across files**:
  two submissions can use the same `trkSub` for unrelated tracklets. Group
  observations from several files by `designation()`, or by `trkSub`
  together with its submission.
- `designation()` does not check that the record has what its type
  requires: a radar record needs a designation, an optical record a
  designation or a `trkSub`. Validation checks that.
- The MPC's tracklet identifiers, `trkID` (globally unique) and `trkMPC`,
  are fields like any other: `record.get("trkID")`.

### Positions

`position_fields()` follows the record type, whatever fields a record
has, and `position_kind()` says which kind it found:

| Record type | Kind | Fields | Units | Relative to |
|---|---|---|---|---|
| optical | `"absolute"` | `ra`, `dec` | degrees (J2000.0 astrometric) | |
| offset | `"offset"` | `deltaRA`, `deltaDec` | arcseconds; `deltaRA` is Δ(RA·cos Dec) | `obsCenter` |
| offset | `"offset"` | `dist`, `pa` | arcseconds; position angle in degrees | `obsCenter` |
| occultation | `"offset"` | `deltaRA`, `deltaDec`, or `dist`, `pa` | as for offset | the star at `raStar`, `decStar` (degrees) |
| radar, other | `None` | | | |

A record with only half of its pair gives `None`, as validation rejects it.
`ades.fields.POSITION_FIELDS` holds this table's pairs.

### Typed values

Typed values are on request: `fields` stays strings. Each getter returns
`None` for a field that is absent or empty, and raises `AdesError`, with
the record's line, for a value it cannot read:
`"line 16: nStars of record 2: 'x' is not an integer"`.

- **Numbers** must be plain decimals of ASCII digits: `nan`, `inf` and the
  digits of other scripts are refused. `get_float()` refuses what a float
  cannot hold: too large (`1e309`), or too small to be told from zero
  (`1e-400`); `get_decimal()` keeps every digit and any exponent a
  `Decimal` holds. `get_int()` refuses integers longer than Python reads
  (4,300 digits by default, in Python 3.10.7 and 3.9.14 and later).
- **`get_time()`** reads `24:00:00Z` as midnight at the end of the day,
  which ADES allows. It refuses what a `datetime` cannot hold exactly: a
  leap second (`23:59:60`), and a fraction finer than a microsecond. ADES
  allows at most six digits of fraction in an ordinary time, but any in a
  leap second. Use `get()` for the text.
- `validate_document()` compares times exactly, without `datetime`: leap
  seconds and every digit of a fraction count.

### Fields of each record type

```python
ades.always_required_fields("optical")      # ("mode", "stn", "obsTime", "ra", "dec", "astCat")
ades.allowed_fields("optical")              # every field ADES defines for it, in order
ades.allowed_fields("optical", "submit")    # those a submission may have
ades.allowed_fields("observatory")
```

Both come from `adesmaster.xml`, so a caller need not keep its own lists.
They take a record type or any ADES element with fields, and raise
`ValueError` for anything else.

- **`always_required_fields()` is what is always required, not all that
  is required.** It leaves out requirements met by one of several
  alternatives: the identifier, an offset pair, radar's `doppler` or
  `delay` with its uncertainty, and the fields an optional group requires
  once present (`mag` and `band`, an observer's location). An optical
  record with exactly these fields is invalid: it has no identifier. It is
  read from the schemas `validate_document()` uses, for contexts and blocks
  too: `ades.always_required_fields("telescope")` is `("design",
  "aperture", "detector")`.
- **`allowed_fields(element, schema)`**: with no schema, every field ADES
  defines; with `"submit"`, those a submission may have, leaving out what
  the MPC fills in (`obsID`, `trkID`, residuals...); with `"general"`,
  those of processed observations. The last two are read from the schemas
  `validate_document()` uses, and follow changes to `adesmaster.xml` as
  they do. An element ADES defines that a schema leaves out gives `()`;
  today both schemas have every element with fields.

`validate_document()` is the authority on a document.

## Where things are in the file

`record.source` says where a record is, in the file the user wrote:

```python
str(record.source)          # "line 12" for PSV, "record 3, line 40" for XML
record.source.line          # 12
record.source.record        # 3: its position among the records
record.source.header_line   # PSV: the line of the keyword header naming its fields
doc.source_of(element)      # the same for any element of doc.tree
```

For PSV, a field's line is its record's line. Line numbers are exact past
line 65,535, where lxml's own line numbers stop.

## Errors

`ades.read()` raises `ades.AdesError` when it cannot read the document
without losing part of it. `error.line` is the line, where there is one, and
`error.message` the problem without it; `str(error)` gives both. It is a
`RuntimeError`.

Besides malformed XML, a DOCTYPE, a root other than `<ades>`, an empty
document, and text that cannot be decoded, PSV is refused when:

- a `#` or `!` line has no element name, or an invalid one;
- a value has characters XML does not allow (control characters);
- a data row has more values than its keyword header names;
- a keyword header names a field twice (one value would hide the other;
  `psvtoxml` refuses this too);
- a keyword header has no data rows;
- the header names fields that match no record type.

A data row with fewer values than its header names is read, with the
missing trailing fields absent, as empty values are.

A wrong argument raises `TypeError` (a `source` of the wrong type) or
`ValueError` (an unknown `format`).

## Validating

```python
report = ades.validate_document(doc, "submit")   # or "general"; doc may also be
                                                  # anything read() takes
report.ok                     # True if the document has no error
report.error_count            # errors in the whole document
for issue in report.issues:   # the issues, in file order
    print(issue)              # "line 16: Element 'ra': ..."
```

- **Schemas.** `"submit"` is for submissions to the MPC; `"general"` for
  observations it has processed. Both are the XSDs built from
  `adesmaster.xml`, as `valsubmit.py` and `valgeneral.py` use, and the
  schema errors are the same, as the tests check for every test input.
- **Every error is found**, not only the first, so a submitter can fix
  everything at once.
- **`max_reported_issues=N`** reports at most N issues, and then
  `report.truncated` is True. It limits the report, not the work: every
  issue is still found, so that `ok`, `error_count` and `warning_count`
  always describe the whole document.
- **Versions.** Both schemas are for ADES 2022
  (`ades.validator.versions()`). A document of another version, such as
  2017, is read, but validating it gives one error, `rule` `"version"`:
  "version 2017: this package validates ADES 2022 only". The 2022 schema
  is not applied to it, as its other errors would say nothing useful.
  v2017 documents cannot be validated as v2017.
- **Nothing is printed or written**, unlike the command-line validators.
- A document `read()` refuses raises `AdesError`, as `read()` does.
- The report is immutable: `issues` is a tuple, and `ok` and the counts
  are fixed when it is made.

Each `Issue` has:

| Attribute | |
|---|---|
| `rule` | `"xsd"` for an error of the schema, `"version"` for a version the schemas do not accept, or the name of a check below |
| `code` | for `"xsd"`, libxml2's name for the error, such as `"SCHEMAV_CVC_PATTERN_VALID"`; `"ADES_VERSION"` for `"version"`; for a check, its name |
| `severity` | `"error"` or `"warning"`; warnings leave `report.ok` True |
| `message` | what is wrong; for `"xsd"`, lxml's message, as the validators print it |
| `field` | the element concerned: `"ra"`, `"optical"`, `"obsContext"`, `"ades"`; `{namespace}name` for an element in a namespace |
| `value` | its text, for a field with a value; otherwise `None` |
| `record` | the position of the record it belongs to, or `None` |
| `source` | where it is in the file that was read (see above) |
| `path` | the element's path in `doc.tree`, as lxml writes it: `/ades/obsBlock/obsData/optical[3]/ra` |

`str(issue)` is `"line 16: Element 'ra': ..."` for PSV, and
`"record 2, line 40: ..."` for XML, with `warning:` before the message of a
warning. `report.errors` and `report.warnings` select the reported issues.

`rule`, the names of the checks and the attributes above are part of the
API. The `"xsd"` codes and messages come from libxml2, and may change with
it: filter on `code` rather than `message`.

### Where a PSV error is

lxml reports errors against the XML a PSV file is converted to, which the
user never sees. `validate_document()` reports them in the PSV file
instead:

- an error in a field (`ra` out of range) is on the record's data line;
- an error in a whole record (a required value left empty) is on the
  record's data line too, and `issue.source.header_line` is the line of the
  keyword header naming its fields;
- an error in an `obsContext` (a missing section, a bad `aperture`) is on
  the `#` or `!` line concerned, or the block's first `#` line;
- an error in the whole document (its `version`) is on line 1.

### Checks beyond the XSD

Some rules span more than one field or record, and an XSD cannot express
them. These are checked in Python. Each has a kind: **standard**, a rule
of ADES itself, or **policy**, a rule about what to accept, which a user of
the package may set differently: a simulation may well have observations
in the future. `ades.validator.CHECKS` maps each name to its kind.

| Rule | Kind | |
|---|---|---|
| `duplicate-obsID` | standard | two records have the same `obsID`. Only under `"general"`: `"submit"` refuses any `obsID`, which the MPC assigns |
| `obsTime-future` | policy | `obsTime` is later than `as_of=`, a `datetime` or an ADES time; now if not given. Give it for results that do not depend on when validation runs |
| `obsTime-too-early` | policy | `obsTime` is earlier than `earliest=`. Not checked without it |

- **Only the standard checks run by default.** Policy checks run when
  named: `checks=["duplicate-obsID", "obsTime-future"]`, or
  `checks=tuple(ades.validator.CHECKS)` for all; `checks=()` runs the
  schema alone. So by default a valid document stays valid whenever it is
  validated.
- Their issues are **errors under `"submit"` and warnings under
  `"general"`**.
- A `datetime` without a time zone is taken as UTC, and times are reported
  in UTC with their fraction of a second.

Other rules are already errors of the schema, under both: a record that
identifies neither its object (`permID`, `provID` or `artSat`) nor its
tracklet (`trkSub` or `trkID`); half of an `ra`/`dec` or offset pair; an
impossible date. `read()` refuses a PSV keyword header naming a field twice.

### The command-line validators

`valsubmit.py`, `valgeneral.py` and the others validate through the same
schema code, and report the same schema errors, but they do not run the
checks above. With the default checks the two agree on whether a document
is valid: the one standard check, `duplicate-obsID`, only ever warns. With
the policy checks they can disagree: for an `obsTime` in the future,
`validate_document(doc, "submit", checks=["obsTime-future"])` gives an
error where `valsubmit.py` says OK. `ades.validate` is still the module of
the `validate.py` command.

### Accepting a submission

```python
import ades

def check_submission(data: bytes) -> dict:
    try:
        doc = ades.read(data)
    except ades.AdesError as e:
        # the file cannot be read without losing part of it
        return {"accepted": False, "errors": [{"line": e.line, "message": e.message}]}
    report = ades.validate_document(
        doc, "submit", checks=["obsTime-future"], max_reported_issues=100)
    return {
        "accepted": report.ok,
        "error_count": report.error_count,
        "errors": [
            {"line": i.source.line, "record": i.record, "field": i.field,
             "rule": i.rule, "code": i.code, "message": i.message}
            for i in report.errors
        ],
        "warnings": [str(i) for i in report.warnings],
    }
```

## Writing

```python
doc = ades.read(pathlib.Path("submission.psv"))
doc.to_xml()     # the XML text psvtoxml writes for this file
doc.to_psv()     # the PSV text, in the layout xmltopsv writes
```

Both return a `str` ending in a newline. **Nothing is lost silently**:
what a format cannot hold is refused with `AdesError`, never dropped.

| Writing | What is kept |
|---|---|
| XML or PSV → `to_xml()` | the tree: every element, value, attribute and comment. Reading it back gives the same tree, apart from indentation |
| PSV → `to_psv()` | every record, its context, and every value |
| XML → `to_psv()` | every record, its context, and every non-empty value; comments are left out, as they are not data. Anything else PSV cannot hold is refused (below) |

Empty fields are not written to PSV, which cannot tell an empty field from
an absent one. Values are written without surrounding blanks, as `read()`
compares them.

- **`to_xml()`** is indented, with an XML declaration naming UTF-8: encode
  it as UTF-8 to write a file. It is the text `psvtoxml` writes with its
  default UTF-8.
- **`to_psv()`** lays the fields out in columns as `xmltopsv` does, and
  for every file `xmltopsv` can convert it writes the same text. It
  raises `AdesError`, with the line of the element concerned in the file
  that was read, for:
  - a stand-alone residual (`opticalResidual`, `radarResidual`), which has
    no PSV format, an unknown record type, or record types mixed in one
    `obsData`;
  - a field named twice in a record (`xmltopsv` keeps the last value), a
    field holding other elements, such as `localUse` with content
    (`xmltopsv` drops it), an attribute, or an `obsBlock` with no records
    (its context would join the next block's);
  - a value PSV cannot delimit: a `|` in a field, or a line break in any
    value;
  - an `<ades>` element with no version;
  - a value its column cannot hold, such as text in a number field.

  Columns are aligned on the decimal point for the fields whose type in
  `adesmaster.xml` is a number. `xmltopsv` also aligns a text field whose
  first value has a ".", and then fails on text without one, such as a
  `ref` of `Ann. Dearborn Obs. 4, 11, 9`; `to_psv()` writes those files.

Writing 100,000 observations takes about 1 second as PSV and 0.1 seconds
as XML.

### MPC 80-column format (obs80)

```python
doc.to_obs80()                    # the text xmltompc80col writes
doc.to_obs80(header=False)        # without COD, CON, OBS... (--noHeader)
doc.to_obs80(low_precision=True)  # xmltompc80col --lowPrec
record.obs80_lines()              # the lines of one record, a list
```

obs80 holds only part of ADES: the lines leave out every field it has no
column for, so this is the one writer that loses data by design. For
every file `xmltompc80col` can convert, `to_obs80()` writes the same
text. `record.obs80_lines()` gives one line, or two: a radar record
always has two, and an optical record has a second line for the position
of a roving observer (`sys` `WGS84`) or a satellite (`ICRF_AU`,
`ICRF_KM`).

Both raise `AdesError`, with the line of the record concerned, for:

- a record type obs80 has no format for: `offset`, and the stand-alone
  residuals (`xmltompc80col` reports these on standard output and leaves
  them out);
- a record missing a field obs80 needs, such as `astCat`;
- a value obs80 cannot hold or has no code for, such as a designation it
  cannot pack (a `trkSub` of 9 characters) or an unknown `mode`.

For an 8-character `trkSub`, `packUtil` prints a warning to standard
error and drops the first character, as `xmltompc80col` does.

**From fields in a dict.** A program that holds the fields of an
observation, not an ADES document (from a database, say), can make its
lines with `ades.obs80writer`:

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

They return a list of lines and raise `RuntimeError` for a value obs80
cannot hold, and `KeyError` for a missing field obs80 needs.
`xmltompc80col.printOpticalLine()` and `printRadarLine()` still print the
same lines to `xmltompc80col.encodedout`.

Two lines were wrong in `xmltompc80col` and are fixed, in the command
too:

- **Radar `ref`**: written as given (`MPC 12345`), which pushed the
  receiver out of its columns; it is now packed (`12345`), as in optical
  lines.
- **Roving observer altitude** (`pos3`, `sys` `WGS84`): written as given,
  so `2100.5` took more than its 5 columns. It is now rounded to whole
  metres (`2101`); an altitude that does not fit in 5 columns raises an
  error.

### Changing a document

Change a document by changing its tree with lxml, through
`record.element` or `doc.tree`. `to_xml()` and `to_psv()` write the tree
as it is when called:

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

- **Each `Record` is a snapshot** of its element when it was made:
  `record["mag"]` does not follow a change to `record.element`. Call
  `doc.records()` again for records that do.
- **`doc.updated()`** gives a document for the tree as it is now: record
  numbers, and the records issues and sources name, follow added and
  removed records. Use it to validate a changed document. Elements added
  to the tree have no line of their own; their source is the line of the
  nearest element that was read.
- **Changes are not checked as they are made.** A field must go where
  ADES orders it among its siblings for the XML to validate (`remarks`
  comes after the measurement, before any residual fields); PSV puts
  fields in its own order.

## Where the API and the command-line tools differ

The command-line tools keep their behaviour, as scripts rely on it. In a
few places the API is stricter or more forgiving:

| Input | `ades.read()` | `psvtoxml` |
|---|---|---|
| PSV starting with a byte-order mark | read | refused: "first line of PSV must specify version" |
| PSV keyword header with no data rows | refused: the header would be dropped | accepted; the header is dropped |

| Input | `ades.validate_document()` | `valsubmit.py`, `valgeneral.py` |
|---|---|---|
| A document of version 2017 | one error: the version | every error of the 2022 schema, the version among them |
| XML without an XML declaration | not reported: it is optional in XML, and PSV has none | a notice, "has no XML declaration"; the result is unchanged |
| Two records with the same `obsID`, under `"general"` | a warning; still valid | not checked |
| An `obsTime` in the future, or too early | with the policy checks asked for: an error under `"submit"`, a warning under `"general"` | not checked |

| Input | `doc.to_psv()` | `xmltopsv` |
|---|---|---|
| A comment inside a value, `<ra>325.5<!-- -->89699</ra>` | written whole: `325.589699` | cut at the comment: `325.5` |
| A field named twice, `localUse` content, an attribute, or a `\|` or line break in a value | refused | written, keeping one value, dropping the rest, or garbling the line |
| A text field with several ".", such as a `ref` of `Ann. Dearborn Obs. 4, 11, 9` | written | refused |
| XML comments between elements | left out | fails |

| Input | `doc.to_obs80()` | `xmltompc80col` |
|---|---|---|
| An `offset` or stand-alone residual record | refused | reported on standard output, left out |
| A record missing a field obs80 needs | `AdesError` naming the field and the record's line | `KeyError` |
| A comment inside a value | written whole | cut at the comment |
| An `obsBlock` with no records, after one with records | the earlier records written once | written again |

## Public API and stability

The supported library API is what `ades` exports, its `__all__`:

| Name | What it is |
|---|---|
| `read()` | read XML or PSV into an `AdesDocument` |
| `validate_document()` | validate a document, giving a `ValidationReport` of `Issue`s |
| `AdesDocument`, `Record`, `ObsContext`, `Source`, `ObjectId` | a document and its records, contexts, sources and designations |
| `Issue`, `ValidationReport` | the results of validating |
| `AdesError` | raised for a document that cannot be read or written |
| `always_required_fields()`, `allowed_fields()` | field lists from `adesmaster.xml` |
| `__version__` | the package's version, such as `"1.0.0"` (`"unknown"` in a checkout that was never built) |

The command-line tools (`valsubmit.py`, `psvtoxml.py` and the others),
and the existing functions of their modules (`psvtoxml.psvtoxml()`,
`valsubmit.valsubmit()` and the rest), remain supported for
compatibility. So do `ades.obs80writer.opticalLines()` and
`radarLines()`, with the precision constants `PREC_TIME`, `PREC_RA`,
`PREC_DEC` and their `LOW_PREC_` forms, for obs80 lines from fields held
in a dict. Everything else in `ades.*` is internal and may change in
any release. `VERSIONING.md` says which version number each kind of
change needs.

## Threads and large files

Separate calls of `ades.read()`, `ades.validate_document()`,
`to_xml()`, `to_psv()` and `to_obs80()` may run in parallel threads: each thread
validates with its own copy of the schemas, and writing keeps its state in
the call. A document should be used by one thread at a time.

Reading a PSV file takes about 5 seconds per 100,000 observations, and
holds the XML tree plus one source entry per observation and context line.
