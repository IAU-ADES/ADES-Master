"""Checks beyond the ADES standard, for applications that want them.

These checks are not rules of ADES, and validate_document() does not run
them.  Each function returns a list of ades.Issue, as validate_document()
does, so an application can report both together.  See doc/python-api.md.
"""

from __future__ import annotations

import datetime
import os
from typing import List, Union

from ades._time import UTC, format_time, parse_time, time_key
from ades.reader import AdesDocument, read
from ades.validator import Issue, element_paths

__all__ = ["future_obstimes"]


def future_obstimes(
    document: Union[AdesDocument, str, bytes, os.PathLike],
    *,
    as_of: Union[str, datetime.datetime, None] = None,
    margin: datetime.timedelta = datetime.timedelta(0),
) -> List[Issue]:
    """The records whose obsTime is later than as_of + margin.

    document: an AdesDocument, or anything that ades.read() takes.
    as_of: a datetime or an ADES time.  None means now.  A datetime
        without a time zone is UTC.
    margin: how far after as_of an obsTime may be, because an observer's
        clock may be wrong.

    Returns one Issue for each such record, in file order, with rule and
    code "obsTime-future".  It skips an obsTime that is absent or
    malformed: validate_document() reports those.
    """
    if margin < datetime.timedelta(0):
        raise ValueError("margin must not be negative: {}".format(margin))
    if not isinstance(document, AdesDocument):
        document = read(document)
    try:
        limit = format_time(_as_datetime(as_of) + margin)
    except OverflowError:  # after the last datetime, so no time is later
        return []

    limit_key = time_key(limit)
    late = [record for record in document.records()
            if _is_later(record.get("obsTime", ""), limit_key)]
    paths = element_paths(document.tree) if late else {}
    return [Issue("obsTime-future", "obsTime-future",
                  "obsTime {} is later than {}".format(record["obsTime"], limit),
                  "obsTime", record["obsTime"], record.source.record, record.source,
                  paths[record.element.find("obsTime")]) for record in late]


def _is_later(text: str, limit) -> bool:
    try:
        return time_key(text) > limit
    except ValueError:  # absent or malformed: the XSD reports it
        return False


def _as_datetime(as_of: Union[str, datetime.datetime, None]) -> datetime.datetime:
    if as_of is None:
        return _now()
    if isinstance(as_of, str):
        return parse_time(as_of)
    return as_of if as_of.tzinfo else as_of.replace(tzinfo=UTC)


def _now() -> datetime.datetime:
    return datetime.datetime.now(UTC)
