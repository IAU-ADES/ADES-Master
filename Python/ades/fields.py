"""What adesmaster.xml says about the fields of each record type.

    ades.always_required_fields("optical")      # ('mode', 'stn', 'obsTime', 'ra', 'dec', 'astCat')
    ades.allowed_fields("optical")              # every field ADES defines for it, in order
    ades.allowed_fields("optical", "submit")    # those a submission may have

So that callers stop keeping their own lists, which can drift from the
standard.  See doc/python-api.md.
"""

from __future__ import annotations

import threading
import types
from typing import Dict, List, Optional, Tuple

__all__ = [
    "always_required_fields", "allowed_fields",
    "DESIGNATION_FIELDS", "IDENTIFIER_FIELDS", "POSITION_FIELDS",
]

#: The fields that designate the object observed, in the order
#: Record.designation() prefers them: permID, then provID (adesmaster.xml's
#: MPCID group), or artSat.
DESIGNATION_FIELDS = ("permID", "provID", "artSat")

#: The fields that can identify what an optical record observed: a
#: designation or, for an unidentified tracklet, trkSub.  At least one is
#: required in an optical record; a radar record needs a designation.
IDENTIFIER_FIELDS = DESIGNATION_FIELDS + ("trkSub",)

_OFFSET = (("offset", ("deltaRA", "deltaDec")), ("offset", ("dist", "pa")))

#: For each record type with a measured position, its kinds and pairs of
#: fields: ra/dec in an optical record, and an offset, rectangular or polar
#: (adesmaster.xml's OffsetVal group), in offset and occultation records.
POSITION_FIELDS = types.MappingProxyType({
    "optical": (("absolute", ("ra", "dec")),),
    "offset": _OFFSET,
    "occultation": _OFFSET,
})


def _tables():
    from ades import adesutility

    return adesutility.getAdesTables()


def _check(element: str) -> None:
    allowed = _tables()[0]
    if element not in allowed or not allowed[element]:
        raise ValueError("{!r} is not an ADES element with fields".format(element))


def always_required_fields(element: str) -> Tuple[str, ...]:
    """The fields an element always requires, in the order ADES puts them.

    Not every field the element requires: one of several alternatives is
    required too, and those are left out because no one of them is
    required on its own.  An optical record with exactly these fields is
    invalid, as it has no identifier.  Left out:

    - the identifier (IDENTIFIER_FIELDS: one of them; a radar record needs
      a designation);
    - the offset of an offset or occultation record (deltaRA and deltaDec,
      or dist and pa);
    - radar's doppler and rmsDoppler, or delay and rmsDelay;
    - the fields an optional group requires once present (mag and band in
      photometry, and those of an observer's location).

    element is a record type ("optical", "radar", ...) or any other ADES
    element with fields, such as "observatory" (mpcCode) or "obsContext".
    Raises ValueError for an element ADES does not define.  Read from the
    schemas ades.validate_document() uses, which agree on it; that is the
    authority on a document.
    """
    _check(element)
    submit = _schema_fields("submit")[1].get(element, ())
    general = set(_schema_fields("general")[1].get(element, ()))
    return tuple(name for name in submit if name in general)


def allowed_fields(element: str, schema: Optional[str] = None) -> Tuple[str, ...]:
    """The fields an element may have, in the order ADES puts them.

    schema None gives every field adesmaster.xml defines for it; "submit"
    those a submission to the MPC may have, which leaves out those the MPC
    fills in (obsID, trkID, residuals...); "general" those of observations
    the MPC has processed.  The last two are read from the schemas
    ades.validate_document() uses.  Raises ValueError for an element ADES
    does not define, or an unknown schema.

    With a schema, an element ADES defines but that schema leaves out
    gives (), where an element ADES does not define raises ValueError.
    Today both schemas have every element with fields.
    """
    _check(element)
    if schema is None:
        return tuple(_tables()[0][element])
    from ades.validator import SCHEMAS

    if schema not in SCHEMAS:
        raise ValueError("schema must be None or one of {}, not {!r}".format(SCHEMAS, schema))
    return _schema_fields(schema)[0].get(element, ())


# ----------------------------------------------------------------------
# fields by schema, read from the XSDs built from adesmaster.xml

_XSD = "{http://www.w3.org/2001/XMLSchema}"
_lock = threading.Lock()


def _build_schema_fields(schema: str) -> Tuple[Dict[str, Tuple[str, ...]],
                                                Dict[str, Tuple[str, ...]]]:
    """(the fields each element may have, those it always requires)"""
    from ades import adesutility

    root = adesutility.getSchemaTreeViaXSLT(adesutility.schemaxslts[schema],
                                            adesutility.adesmaster).getroot()
    complex_types = {t.get("name"): t for t in root.iterchildren(_XSD + "complexType")}
    groups = {g.get("name"): g for g in root.iterchildren(_XSD + "group")}

    def collect(node, names: List[str], required: bool) -> None:
        """the elements under node; with required, only those always
        required: not optional, nor under anything optional or a choice"""
        for child in node:
            if required and child.get("minOccurs") == "0":
                continue
            if child.tag == _XSD + "element":
                name = child.get("ref") or child.get("name")
                if name and name not in names:
                    names.append(name)
            elif child.tag == _XSD + "group" and child.get("ref"):
                collect(groups[child.get("ref")], names, required)
            elif child.tag == _XSD + "choice":
                if not required:  # no one alternative is always required
                    collect(child, names, required)
            elif child.tag in (_XSD + "sequence", _XSD + "all", _XSD + "complexType",
                               _XSD + "complexContent", _XSD + "extension"):
                collect(child, names, required)

    fields: Dict[str, Tuple[str, ...]] = {}
    always: Dict[str, Tuple[str, ...]] = {}
    for declaration in root.iter(_XSD + "element"):
        name = declaration.get("name")
        if not name:
            continue
        if declaration.get("type"):
            body = complex_types.get(declaration.get("type"))
        else:
            body = declaration.find(_XSD + "complexType")
        if body is None:
            continue
        names: List[str] = []
        collect(body, names, False)
        if names:
            fields[name] = tuple(names)
            needed: List[str] = []
            collect(body, needed, True)
            always[name] = tuple(needed)
    return fields, always


_schema_tables: Dict[str, tuple] = {}


def _schema_fields(schema: str):
    """(the fields of each element in schema, those it always requires),
    built once, and again when
    adesmaster.xml or the schema's XSLT changes, as the schemas are."""
    from ades import adesutility

    stamps = adesutility.getSchemaStamps(adesutility.schemaxslts[schema],
                                         adesutility.adesmaster)
    with _lock:
        entry = _schema_tables.get(schema)
        if entry is None or entry[0] != stamps:
            entry = _schema_tables[schema] = (stamps, _build_schema_fields(schema))
        return entry[1]
