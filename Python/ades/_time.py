"""ADES times: yyyy-mm-ddThh:mm:ss(.s+)Z, in UTC.

parse_time() converts an ADES time to a datetime.  It refuses a time that
a datetime cannot hold exactly.  time_key() and key_of() give keys for
exact comparisons.  The keys put any ADES time and any datetime in the
correct order.  This includes leap seconds, which a datetime cannot
represent, and fractions finer than a microsecond.

The TimeType of adesmaster.xml accepts three kinds of time:
- an ordinary time with at most six digits of fraction;
- 24:00:00 with a zero fraction, which means midnight at the end of the day;
- a leap second, 23:59:60, with any fraction.
The XSD decides if a time is valid.  These functions only read it.
"""

from __future__ import annotations

import datetime
import decimal
import re
from typing import Optional, Tuple

__all__ = ["parse_time", "time_key", "key_of", "format_time"]

# Only ASCII digits: \d would also match the digits of other writing systems
_TIME = re.compile(
    r"^([0-9]{4})-([0-9]{2})-([0-9]{2})T([0-9]{2}):([0-9]{2}):([0-9]{2})(?:\.([0-9]+))?Z$")

TimeKey = Tuple[datetime.datetime, decimal.Decimal]

_UTC = datetime.timezone.utc
_DAY = datetime.timedelta(days=1)
# 9999-12-31T24:00:00Z is a valid xsd:dateTime, but a datetime cannot hold
# the next day.  So its key is the last minute that a datetime can hold,
# with seconds 61.  This comes after every second of that minute, because
# the seconds of a time are always below 61.
_LAST_MINUTE = datetime.datetime(9999, 12, 31, 23, 59, tzinfo=_UTC)
_AFTER_LAST_MINUTE = decimal.Decimal(61)


def _fields(text: str):
    """Return (the minute as an aware datetime, the seconds as a Decimal).

    Raise ValueError if text is not an ADES time.
    """
    match = _TIME.match(text)
    if not match:
        raise ValueError("not an ADES time, yyyy-mm-ddThh:mm:ss(.s+)Z")
    year, month, day, hour, minute, second, fraction = match.groups()
    seconds = decimal.Decimal(second + "." + (fraction or "0"))
    end_of_day = hour == "24"
    if end_of_day and (minute != "00" or seconds != 0):
        raise ValueError("24 is an hour only in 24:00:00, the end of the day")
    try:
        when = datetime.datetime(int(year), int(month), int(day),
                                 0 if end_of_day else int(hour), int(minute), tzinfo=_UTC)
    except ValueError as e:  # for example 30 February, or hour 25
        raise ValueError("not a date: " + str(e)) from None
    if seconds >= 61:
        raise ValueError("not a time: second {}".format(second))
    if end_of_day:
        if when.date() == datetime.date.max:
            return _LAST_MINUTE, _AFTER_LAST_MINUTE
        when += _DAY
    return when, seconds


def parse_time(text: str) -> datetime.datetime:
    """An ADES time as an aware UTC datetime.

    24:00:00 is midnight at the end of the day.  Raises ValueError, with
    the reason, for text that is not an ADES time.  Also raises it for a
    time that a datetime cannot hold exactly: a leap second (23:59:60), or
    a fraction finer than a microsecond.
    """
    minute, seconds = _fields(text)
    if seconds == _AFTER_LAST_MINUTE:
        raise ValueError("the end of 9999-12-31, after the last day a datetime can hold")
    if seconds >= 60:
        raise ValueError("a leap second, which datetime cannot represent")
    microseconds = seconds * 1000000
    if microseconds != microseconds.to_integral_value():
        raise ValueError("finer than a microsecond, which datetime cannot hold")
    return minute + datetime.timedelta(microseconds=int(microseconds))


def time_key(text: str) -> Optional[TimeKey]:
    """A key that puts ADES times in exact order, or None if text is not one.

    A leap second comes after the last instant of its minute and before
    the next minute.  Every digit of a fraction counts.
    """
    try:
        return _fields(text.strip())
    except ValueError:
        return None


def key_of(when: datetime.datetime) -> TimeKey:
    """The key of a datetime, which you can compare with a key from time_key().

    A naive datetime (one without a time zone) is UTC.
    """
    if when.tzinfo is None:
        when = when.replace(tzinfo=_UTC)
    when = when.astimezone(_UTC)
    seconds = decimal.Decimal(when.second) + decimal.Decimal(when.microsecond) / 1000000
    return when.replace(second=0, microsecond=0), seconds


def format_time(when: datetime.datetime) -> str:
    """A datetime as an ADES time, in UTC, with the fraction it has"""
    if when.tzinfo is None:
        when = when.replace(tzinfo=_UTC)
    when = when.astimezone(_UTC)
    fraction = ".{:06d}".format(when.microsecond).rstrip("0") if when.microsecond else ""
    return when.strftime("%Y-%m-%dT%H:%M:%S") + fraction + "Z"
