# Reading ADES from Python

`ades.read()`, in `iau-ades`, reads ADES XML and PSV into memory. The
command-line converters use the same code, so every tool that reads ADES in
this way reads it in the same way.

> **Reading is not validating.** `ades.read()` succeeds for any document it
> can read without losing part of it. That does not mean that the document
> is valid ADES, or that the MPC will accept it. For example, a record may
> miss required fields, have impossible values, or have an unknown type.
> Validation is a separate step.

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

## Read-only

An `AdesDocument` is a view of the file as it was read. Do not change
`doc.tree`: records, record numbers and sources describe the file as it was
read. The `fields` of a `Record` are a copy, made when the record was
created. A later version will add a way to write documents.

## Where the API and the command-line tools differ

The command-line tools keep their behaviour, because scripts depend on it.
In a few places, the API is stricter or accepts more:

| Input | `ades.read()` | `psvtoxml` |
|---|---|---|
| PSV starting with a byte-order mark | read | refused: "first line of PSV must specify version" |
| PSV keyword header with no data rows | refused: the header would be dropped | accepted; the header is dropped |

## Threads and large files

Separate calls of `ades.read()` share no data, so they can run at the same
time in different threads. Use each document in only one thread at a time.

Reading a PSV file takes about 5 seconds per 100,000 observations. It keeps
in memory the XML tree, plus one source entry for each observation and
each context line.
