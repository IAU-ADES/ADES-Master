"""What adesmaster.xml says about the fields of each record type.

    ades.required_fields("optical")   # ('mode', 'stn', 'obsTime', 'ra', 'dec', 'astCat')
    ades.allowed_fields("optical")    # every field an optical record may have, in order

So that callers stop keeping their own lists, which can drift from the
standard.  See doc/python-api.md.
"""

from __future__ import annotations

from typing import Tuple

__all__ = ["required_fields", "allowed_fields", "IDENTIFIER_FIELDS", "POSITION_FIELDS"]

#: The fields that identify what a record observed, in the order
#: Record.object_id() prefers them: permID, then provID (adesmaster.xml's
#: MPCID group), or artSat; failing those, trkSub names an unidentified
#: tracklet.
IDENTIFIER_FIELDS = ("permID", "provID", "artSat", "trkSub")

#: The pairs of fields that give a position, and its kind: ra/dec in an
#: optical record, and an offset, rectangular or polar (adesmaster.xml's
#: OffsetVal group), in offset and occultation records.
POSITION_FIELDS = (
    ("absolute", ("ra", "dec")),
    ("offset", ("deltaRA", "deltaDec")),
    ("offset", ("dist", "pa")),
)


def _tables():
    from ades import adesutility

    return adesutility.getAdesTables()


def required_fields(element: str) -> Tuple[str, ...]:
    """The fields an element must have, in the order ADES puts them.

    element is a record type ("optical", "radar", ...) or any other ADES
    element with fields, such as "observatory".  Fields of which one of
    several must be present are not listed: a record's identifier
    (IDENTIFIER_FIELDS), an offset (POSITION_FIELDS), and radar's doppler
    or delay.  Raises ValueError for an element ADES does not define.
    """
    allowed, required, _ = _tables()
    if element not in allowed or not allowed[element]:
        raise ValueError("{!r} is not an ADES element with fields".format(element))
    return tuple(required.get(element, ()))


def allowed_fields(element: str) -> Tuple[str, ...]:
    """Every field an element may have, in the order ADES puts them.

    Some are allowed only outside submissions to the MPC (obsID, trkID,
    the residuals...), which the submit schema refuses: ades.validate_document()
    is the authority on a document.  Raises ValueError for an element
    ADES does not define.
    """
    allowed = _tables()[0]
    if element not in allowed or not allowed[element]:
        raise ValueError("{!r} is not an ADES element with fields".format(element))
    return tuple(allowed[element])
