"""The fields of each ADES element, from adesmaster.xml.

    ades.always_required_fields("optical")      # ('mode', 'stn', 'obsTime', 'ra', 'dec', 'astCat')
    ades.allowed_fields("optical")              # every field ADES defines for it, in order
    ades.allowed_fields("optical", "submit")    # those a submission may have

See doc/python-api.md.
"""

from __future__ import annotations

import functools
import types
from typing import Dict, Optional, Tuple

from ades import adesutility

__all__ = ["always_required_fields", "allowed_fields", "DESIGNATION_FIELDS", "POSITION_FIELDS"]

# In the order that Record.designation() tries them
DESIGNATION_FIELDS = ("permID", "provID", "artSat")

_OFFSET = (("offset", ("deltaRA", "deltaDec")), ("offset", ("dist", "pa")))
# For each record type with a measured position: (kind, pair of fields)
POSITION_FIELDS = types.MappingProxyType({
    "optical": (("absolute", ("ra", "dec")),),
    "offset": _OFFSET,
    "occultation": _OFFSET,
})


def always_required_fields(element: str) -> Tuple[str, ...]:
    """The fields that an element always requires, in the order of ADES.

    This is not everything it requires.  Where one of several fields is
    enough, such as an identifier, none of them is in this list.
    Raises ValueError for an element that has no fields in ADES.
    """
    allowed_fields(element)
    return tuple(name for name, always in _schema_fields("submit")[element].items() if always)


def allowed_fields(element: str, schema: Optional[str] = None) -> Tuple[str, ...]:
    """The fields that an element may have, in the order of ADES.

    schema: "submit" for submissions to the MPC, "general" for observations
        that the MPC has processed, or None for every field in ADES.
    Raises ValueError for an element that has no fields in ADES.
    """
    if schema not in (None, "submit", "general"):
        raise ValueError("schema must be None, 'submit' or 'general', not {!r}".format(schema))
    names = adesutility.getAdesTables()[0].get(element)
    if not names:
        raise ValueError("{!r} is not an ADES element with fields".format(element))
    return tuple(names if schema is None else _schema_fields(schema).get(element, ()))


@functools.lru_cache(maxsize=None)
def _schema_fields(schema: str) -> Dict[str, Dict[str, bool]]:
    """{element: {field: whether the element always requires it}}"""
    xsd = adesutility.XMLtoXSLT(adesutility.readXML(adesutility.schemaxslts[schema]))(
        adesutility.readXML(adesutility.adesmaster)).getroot()
    named = {node.get("name"): node for node in xsd.iterchildren("{*}complexType", "{*}group")}

    def walk(node, required=True):
        for child in node.iterchildren("*"):
            kind = child.tag.rpartition("}")[2]
            always = required and kind != "choice" and child.get("minOccurs") != "0"
            if kind == "element":
                yield child.get("ref") or child.get("name"), always
            else:
                yield from walk(named.get(child.get("ref"), child), always)

    fields: Dict[str, Dict[str, bool]] = {}
    for element in xsd.iter("{*}element"):
        if element.get("name"):
            names = fields.setdefault(element.get("name"), {})
            for name, always in walk(named.get(element.get("type"), element)):
                names[name] = names.get(name, False) or always
    return fields
