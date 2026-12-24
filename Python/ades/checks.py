"""Checks beyond the ADES standard, for applications that want them.

These checks are not rules of ADES, and validate_document() does not run
them.  A document that fails one is still valid ADES.  They are here
because more than one application (the MPC's ingest, an observer's
pipeline) wants them.  Without them, each application would write its own.

    issues = ades.checks.future_obstimes(doc)    # obsTime later than now
    for issue in issues:
        print(issue)    # "line 16: obsTime 2027-01-03T04:05:06Z is later than ..."

Each function returns a list of ades.Issue.  Each issue gives its place in
the file in the same way as the errors of validate_document(), so an
application can report both together.  See doc/python-api.md.
"""

from __future__ import annotations

import datetime
import os
from typing import List, Union

from ades._time import format_time, key_of, parse_time, time_key
from ades.reader import AdesDocument, read
from ades.validator import Issue, _Paths

__all__ = ["future_obstimes"]

TimeArgument = Union[str, datetime.datetime, None]


def future_obstimes(
    document: Union[AdesDocument, str, bytes, os.PathLike],
    *,
    as_of: TimeArgument = None,
    margin: datetime.timedelta = datetime.timedelta(0),
) -> List[Issue]:
    """The records whose obsTime is later than as_of + margin.

    document: an AdesDocument, or anything that ades.read() takes.
    as_of: the time to compare with, as a datetime or an ADES time.  None
        means now.  Give a time if the results must not depend on when the
        check runs.  A datetime without a time zone is UTC.
    margin: how far after as_of an obsTime may be, for example a few
        minutes because an observer's clock may be wrong.  A timedelta
        that is not negative.

    Returns one Issue for each such record, with rule and code
    "obsTime-future", in file order.  This function does not report an
    obsTime that is absent or malformed: validate_document() does that.
    It compares times exactly, including leap seconds, 24:00:00 and
    fractions finer than a microsecond.
    """
    if not isinstance(margin, datetime.timedelta):
        raise TypeError("margin must be a datetime.timedelta, not {}".format(
            type(margin).__name__))
    if margin < datetime.timedelta(0):
        raise ValueError("margin must not be negative: {}".format(margin))
    as_of = _time_argument("as_of", as_of) or _now()
    if not isinstance(document, AdesDocument):
        document = read(document)

    try:
        limit = key_of(as_of + margin)
    except OverflowError:  # after the last datetime, so no time is later
        return []
    shown = format_time(as_of + margin)
    paths = _Paths(document.tree)
    issues = []
    for record in document.records():
        text = record.get("obsTime")
        when = time_key(text) if text is not None else None
        if when is None or when <= limit:  # absent or malformed: the XSD reports it
            continue
        element = record.element.find("obsTime")
        source = document.source_of(element)
        issues.append(Issue(
            "obsTime-future", "obsTime-future",
            "obsTime {} is later than {}".format(text, shown),
            "obsTime", text, source.record, source, paths.path_of(element)))
    return issues


def _time_argument(name: str, value: TimeArgument):
    if value is None:
        return None
    if isinstance(value, str):
        try:
            return parse_time(value.strip())
        except ValueError as e:
            raise ValueError("{} is not an ADES time ({}): {!r}".format(name, e, value)) from None
    if isinstance(value, datetime.datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=datetime.timezone.utc)  # ADES times are UTC
        return value.astimezone(datetime.timezone.utc)
    raise TypeError("{} must be a datetime, an ADES time or None, not {}".format(
        name, type(value).__name__))


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)
