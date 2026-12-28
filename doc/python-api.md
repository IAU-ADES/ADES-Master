# Reading ADES from Python

`iau-ades` reads ADES XML and PSV into memory. The command-line tools use
the same code, so both read ADES in the same way.

> **Reading is not validating.** `ades.read()` accepts any document that it
> can read without losing part of it. The document may still be invalid
> ADES, for example with a required field missing.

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

## Read-only

Do not change `doc.tree`: records and sources describe the file as it was
read. A later version will add a way to write documents.

## Where the API and the command-line tools differ

The command-line tools keep their behaviour, because scripts depend on it.

| Input | `ades.read()` | `psvtoxml` |
|---|---|---|
| PSV starting with a byte-order mark | read | refused |
| PSV keyword header with no data rows | refused | accepted; the header is dropped |

## Threads and large files

Separate calls can run at the same time in different threads. Use each
document in only one thread at a time.

Reading a PSV file takes about 1 second per 100,000 observations.
