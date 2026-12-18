# Reading and validating ADES from Python

`iau-ades` reads ADES XML and PSV into memory with `ades.read()`, and
validates it with `ades.validate()`. It is the same code the command-line
converters and validators use, so every tool that reads or validates ADES
this way does it the same way.

> **Reading is not validating.** `ades.read()` succeeds for any document it
> can read without losing part of it. That does not mean the document is
> valid ADES, or acceptable for submission to the MPC: a record may lack
> required fields, carry impossible values, or be of an unknown type.
> Validation is a separate step: `ades.validate()`, below.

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
report = ades.validate(doc, "submit")    # or "general"; doc may also be
                                          # anything read() takes
report.ok                                 # True if there is no error
for issue in report.issues:               # every issue, in file order
    print(issue)                          # "line 16: Element 'ra': ..."
```

- **Schemas.** `"submit"` is for submissions to the MPC; `"general"` for
  observations it has processed. Both are the XSDs built from
  `adesmaster.xml`, as `valsubmit.py` and `valgeneral.py` use; the errors
  are the same, as the tests check for every test input.
- **Every error is reported**, not only the first, so a submitter can fix
  everything at once. `max_issues=N` stops after N, and then
  `report.truncated` is True.
- **Versions.** Both schemas are for ADES 2022. A document of another
  version, such as 2017, is read, but its `version` attribute is an error,
  and so is whatever 2022 does not allow.
- **Nothing is printed or written**, unlike the command-line validators.
- A document `read()` refuses raises `AdesError`, as `read()` does.

Each `Issue` has:

| Attribute | |
|---|---|
| `rule` | `"xsd"` for an error of the schema, or the name of a check below |
| `severity` | `"error"` or `"warning"`; warnings leave `report.ok` True |
| `message` | what is wrong; for `"xsd"`, lxml's message, as the validators print it |
| `field` | the element concerned: `"ra"`, `"optical"`, `"obsContext"`, `"ades"` |
| `value` | its text, for a field with a value; otherwise `None` |
| `record` | the position of the record it belongs to, or `None` |
| `source` | where it is in the file that was read (see above) |
| `path` | the element's path in `doc.tree`: `/ades/obsBlock/obsData/optical[3]/ra` |

`str(issue)` is `"line 16: Element 'ra': ..."` for PSV, and
`"record 2, line 40: ..."` for XML, with `warning:` before the message of a
warning. `report.errors` and `report.warnings` select them.

### Where a PSV error is

lxml reports errors against the XML a PSV file is converted to, which the
user never sees. `validate()` reports them in the PSV file instead:

- an error in a field (`ra` out of range) is on the record's data line;
- an error in a whole record (a required value left empty) is on the
  record's data line too, and `issue.source.header_line` is the line of the
  keyword header naming its fields;
- an error in an `obsContext` (a missing section, a bad `aperture`) is on
  the `#` or `!` line concerned, or the block's first `#` line;
- an error in the whole document (its `version`) is on line 1.

### Checks beyond the XSD

Some rules span more than one field or record, and an XSD cannot express
them. These are checked in Python. Their issues are **errors under
`"submit"` and warnings under `"general"`**, and `rule` names them:

| Rule | |
|---|---|
| `duplicate-obsID` | two records have the same `obsID`. Only under `"general"`: `"submit"` refuses any `obsID`, which the MPC assigns |
| `obsTime-future` | `obsTime` is later than the time of validation |
| `obsTime-too-early` | `obsTime` is earlier than `earliest=`, a `datetime` (UTC if it has no time zone) or an ADES time such as `"1801-01-01T00:00:00Z"`. Not checked without it |

Other rules are already errors of the schema, under both: a record that
identifies neither its object (`permID`, `provID` or `artSat`) nor its
tracklet (`trkSub` or `trkID`); half of an `ra`/`dec` or offset pair; an
impossible date. `read()` refuses a PSV keyword header naming a field twice.

### `ades.validate`, the function and the module

`ades.validate` is also the module of the `validate.py` command, so code
that imports it keeps working: `from ades import validate` followed by
`validate.validate(schemafile, xmlfile)` still validates against an XSD
file. Calling `ades.validate(doc)` itself calls `validate()` above, which
also lives at `ades.validator.validate`.

## Read-only

An `AdesDocument` is a view of the file as it was read. Changing
`doc.tree` is not supported: records, record numbers and sources describe
the file as read, and a `Record`'s `fields` are a snapshot taken when the
record was created. Writing documents is planned for a later version.

## Where the API and the command-line tools differ

The command-line tools keep their behaviour, as scripts rely on it. In a
few places the API is stricter or more forgiving:

| Input | `ades.read()` | `psvtoxml` |
|---|---|---|
| PSV starting with a byte-order mark | read | refused: "first line of PSV must specify version" |
| PSV keyword header with no data rows | refused: the header would be dropped | accepted; the header is dropped |

## Threads and large files

Separate calls of `ades.read()` and `ades.validate()` may run in parallel
threads: each thread validates with its own copy of the schemas. A
document should be used by one thread at a time.

Reading a PSV file takes about 5 seconds per 100,000 observations, and
holds the XML tree plus one source entry per observation and context line.
