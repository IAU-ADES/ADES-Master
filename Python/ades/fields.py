"""What adesmaster.xml says about the fields of each record type.

    ades.always_required_fields("optical")      # ('mode', 'stn', 'obsTime', 'ra', 'dec', 'astCat')
    ades.allowed_fields("optical")              # every field ADES defines for it, in order
    ades.allowed_fields("optical", "submit")    # those a submission may have

With these, callers do not need their own lists of fields.  Such lists
can become different from the standard.  See doc/python-api.md.
"""

from __future__ import annotations

import threading
import types
from typing import Dict, List, Optional, Tuple

__all__ = [
    "always_required_fields", "allowed_fields",
    "DESIGNATION_FIELDS", "IDENTIFIER_FIELDS", "POSITION_FIELDS",
]

#: The fields that give the designation of the observed object, in the
#: order Record.designation() tries them: permID, then provID
#: (adesmaster.xml's MPCID group), then artSat.
DESIGNATION_FIELDS = ("permID", "provID", "artSat")

#: The fields that can identify what an optical record observed: a
#: designation, or trkSub for an unidentified tracklet.  An optical record
#: needs at least one of them.  A radar record needs a designation.
IDENTIFIER_FIELDS = DESIGNATION_FIELDS + ("trkSub",)

_OFFSET = (("offset", ("deltaRA", "deltaDec")), ("offset", ("dist", "pa")))

#: For each record type that has a measured position: the kinds of
#: position and their pairs of fields.  An optical record has ra/dec.
#: Offset and occultation records have an offset, either rectangular or
#: polar (adesmaster.xml's OffsetVal group).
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

    This is not every field the element requires.  Sometimes the element
    must have one of several fields.  No single one of them is always
    required, so this list leaves them out.  For example, an optical record
    with exactly these fields is invalid, because it has no identifier.
    The list leaves out:

    - the identifier (one of IDENTIFIER_FIELDS; a radar record needs a
      designation);
    - the offset of an offset or occultation record (deltaRA and deltaDec,
      or dist and pa);
    - radar's doppler and rmsDoppler, or delay and rmsDelay;
    - the fields an optional group requires when it is present (mag and
      band in photometry, and those of an observer's location).

    element is a record type ("optical", "radar", ...) or any other ADES
    element with fields, such as "observatory" (mpcCode) or "obsContext".
    Raises ValueError for an element ADES does not define.  The fields
    come from the schemas that ades.validate_document() uses.  Both schemas
    give the same result here.  ades.validate_document() decides whether a
    document is valid.
    """
    _check(element)
    submit = _schema_fields("submit")[1].get(element, ())
    general = set(_schema_fields("general")[1].get(element, ()))
    return tuple(name for name in submit if name in general)


def allowed_fields(element: str, schema: Optional[str] = None) -> Tuple[str, ...]:
    """The fields an element may have, in the order ADES puts them.

    With schema None: every field adesmaster.xml defines for the element.
    With "submit": the fields a submission to the MPC may have.  These
    leave out the fields the MPC fills in (obsID, trkID, residuals...).
    With "general": the fields of observations the MPC has processed.
    For "submit" and "general" it reads the schemas that
    ades.validate_document() uses.  Raises ValueError for an element ADES
    does not define, or for an unknown schema.

    If ADES defines the element but the schema leaves it out, the result
    is ().  Today both schemas have every element with fields.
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
        """the elements under node.  With required, only those that are
        always required: not optional, and not inside anything optional or
        inside a choice"""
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
                if not required:  # no single alternative is always required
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
    """(the fields of each element in schema, those it always requires).
    Built once, and built again when adesmaster.xml or the schema's XSLT
    changes, like the schemas."""
    from ades import adesutility

    stamps = adesutility.getSchemaStamps(adesutility.schemaxslts[schema],
                                         adesutility.adesmaster)
    with _lock:
        entry = _schema_tables.get(schema)
        if entry is None or entry[0] != stamps:
            entry = _schema_tables[schema] = (stamps, _build_schema_fields(schema))
        return entry[1]
