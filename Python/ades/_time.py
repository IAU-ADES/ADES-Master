"""ADES times: yyyy-mm-ddThh:mm:ss(.s+)Z, in UTC.

The XSD decides if a time is valid.  These functions only read it.
"""

from __future__ import annotations

import datetime
import re
from decimal import Decimal
from typing import Tuple

UTC = datetime.timezone.utc
_TIME = re.compile(r"(\d{4}-\d\d-\d\d)T(\d\d):(\d\d):(\d\d(?:\.\d+)?)Z", re.ASCII)


def time_key(text: str) -> Tuple[int, Decimal]:
    """(day number, seconds of the day): keys that sort ADES times exactly.

    They include what a datetime cannot hold: leap seconds, and fractions
    finer than a microsecond.  24:00:00 is the start of the next day.
    Raises ValueError, with the reason, for text that is not an ADES time.
    """
    match = _TIME.fullmatch(text.strip())
    if not match:
        raise ValueError("not an ADES time, yyyy-mm-ddThh:mm:ss(.s+)Z")
    date, hour, minute, second = match.groups()
    try:
        day = datetime.date.fromisoformat(date).toordinal()
    except ValueError as e:  # for example 30 February
        raise ValueError("not a date: {}".format(e)) from None
    seconds = 3600 * int(hour) + 60 * int(minute) + Decimal(second)
    if hour == "24" and seconds == 86400:
        return day + 1, Decimal(0)
    leap = (hour, minute) == ("23", "59") and 60 <= Decimal(second) < 61
    if int(hour) > 23 or int(minute) > 59 or (Decimal(second) >= 60 and not leap):
        raise ValueError("not a time of day")
    return day, seconds


def parse_time(text: str) -> datetime.datetime:
    """An ADES time as an aware UTC datetime.  Raises ValueError for text
    that is not one, and for a time that a datetime cannot hold exactly."""
    day, seconds = time_key(text)
    if seconds >= 86400:
        raise ValueError("a leap second, which a datetime cannot hold")
    microseconds = seconds * 1000000
    if microseconds % 1:
        raise ValueError("finer than a microsecond, which a datetime cannot hold")
    if day > datetime.date.max.toordinal():
        raise ValueError("after the last day that a datetime can hold")
    midnight = datetime.datetime.fromordinal(day).replace(tzinfo=UTC)
    return midnight + datetime.timedelta(microseconds=int(microseconds))


def format_time(when: datetime.datetime) -> str:
    """An aware datetime as an ADES time"""
    text = when.astimezone(UTC).replace(tzinfo=None).isoformat()
    return (text.rstrip("0") if "." in text else text) + "Z"
