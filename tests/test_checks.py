"""ades.checks: checks beyond the ADES standard (#103 decision 9)"""

import datetime

import pytest

import ades
from ades import checks
from ades._time import key_of, time_key
from test_validator import FIELDS, HEAD, ROW

OBS_TIME = "2023-07-06T00:17:43.77Z"
UTC = datetime.timezone.utc


def with_times(*times):
    return HEAD + FIELDS + "".join(ROW.replace(OBS_TIME, t) for t in times)


@pytest.fixture
def now(monkeypatch):
    fixed = datetime.datetime(2025, 1, 1, tzinfo=UTC)
    monkeypatch.setattr(checks, "_now", lambda: fixed)
    return fixed


def test_future_obstimes(now):
    text = with_times(OBS_TIME, "2025-01-01T00:00:00.5Z", "2025-01-01T00:00:00Z")
    (issue,) = checks.future_obstimes(text)
    assert (issue.rule, issue.code, issue.field, issue.value) == (
        "obsTime-future", "obsTime-future", "obsTime", "2025-01-01T00:00:00.5Z")
    assert (issue.record, issue.source.line) == (2, 16)
    assert issue.path == "/ades/obsBlock/obsData/optical[2]/obsTime"
    assert str(issue) == "line 16: obsTime 2025-01-01T00:00:00.5Z is later than 2025-01-01T00:00:00Z"
    assert isinstance(issue, ades.Issue)


def test_not_part_of_validation(now):
    """validate_document() checks the standard only"""
    text = with_times("2093-01-01T00:00:00Z")
    assert ades.validate_document(text).ok
    assert len(checks.future_obstimes(text)) == 1


def test_takes_a_document_or_what_read_takes(now):
    text = with_times("2093-01-01T00:00:00Z")
    assert checks.future_obstimes(ades.read(text)) == checks.future_obstimes(text)
    assert ades.checks is checks


def test_as_of():
    text = with_times(OBS_TIME)
    assert checks.future_obstimes(text, as_of=OBS_TIME) == []
    (issue,) = checks.future_obstimes(text, as_of="2023-07-06T00:17:43.76Z")
    assert issue.message.endswith("is later than 2023-07-06T00:17:43.76Z")
    plus_two = datetime.timezone(datetime.timedelta(hours=2))
    as_of = datetime.datetime(2023, 7, 6, 2, 17, 43, 760000, plus_two)
    (issue,) = checks.future_obstimes(text, as_of=as_of)
    assert issue.message.endswith("is later than 2023-07-06T00:17:43.76Z")
    naive = datetime.datetime(2023, 7, 6, 0, 17, 43, 760000)  # UTC
    assert len(checks.future_obstimes(text, as_of=naive)) == 1


def test_margin():
    text = with_times(OBS_TIME)
    as_of = "2023-07-06T00:12:43.77Z"  # five minutes before
    assert len(checks.future_obstimes(text, as_of=as_of)) == 1
    (issue,) = checks.future_obstimes(text, as_of=as_of, margin=datetime.timedelta(minutes=4))
    assert issue.message.endswith("is later than 2023-07-06T00:16:43.77Z")
    assert checks.future_obstimes(text, as_of=as_of, margin=datetime.timedelta(minutes=5)) == []
    last = datetime.datetime.max.replace(tzinfo=UTC)
    assert checks.future_obstimes(text, as_of=last, margin=datetime.timedelta(days=1)) == []


def test_bad_arguments():
    with pytest.raises(TypeError, match="as_of"):
        checks.future_obstimes(with_times(OBS_TIME), as_of=1700000000)
    with pytest.raises(ValueError, match="as_of"):
        checks.future_obstimes(with_times(OBS_TIME), as_of="last year")
    with pytest.raises(TypeError, match="margin"):
        checks.future_obstimes(with_times(OBS_TIME), margin=300)
    with pytest.raises(ValueError, match="margin"):
        checks.future_obstimes(with_times(OBS_TIME), margin=datetime.timedelta(seconds=-1))


def test_malformed_obstime_is_left_to_the_xsd(now):
    assert checks.future_obstimes(with_times("2093-02-30T00:00:00Z")) == []


def test_many_are_linear():
    """20,000 issues: much faster than a search whose time grows as n squared"""
    import time

    doc = ades.read(with_times(*["2093-01-01T00:00:00Z"] * 20000))
    start = time.perf_counter()
    assert len(checks.future_obstimes(doc)) == 20000
    assert time.perf_counter() - start < 20


# the check compares times exactly: leap seconds, 24:00:00 and every digit


def test_time_keys_order_every_ades_time_exactly():
    times = [
        "2016-12-31T23:59:59Z",
        "2016-12-31T23:59:59.999999Z",
        "2016-12-31T23:59:59.9999991Z",
        "2016-12-31T23:59:60Z",
        "2016-12-31T23:59:60.5Z",
        "2016-12-31T23:59:60.9Z",
        "2016-12-31T24:00:00Z",
        "2017-01-01T00:00:00.0000001Z",
    ]
    keys = [time_key(t) for t in times]
    assert keys == sorted(keys) and len(set(keys)) == len(keys)
    assert time_key("2016-12-31T24:00:00Z") == time_key("2017-01-01T00:00:00Z")
    assert key_of(datetime.datetime(2016, 12, 31, 23, 59, 59, 999999, UTC)) == keys[1]
    assert time_key("2016-12-31T24:00:01Z") is None
    last = [time_key("9999-12-31T23:59:59.999999Z"), time_key("9999-12-31T23:59:60.5Z"),
            time_key("9999-12-31T24:00:00Z")]
    assert last == sorted(last) and len(set(last)) == 3
    assert time_key("9999-12-31T24:00:00Z") > key_of(datetime.datetime.max)


@pytest.mark.parametrize("obs_time, as_of, future", [
    ("2016-12-31T23:59:60.5Z", "2016-12-31T23:59:59.999999Z", True),
    ("2016-12-31T23:59:60.5Z", "2017-01-01T00:00:00Z", False),
    ("2016-12-31T23:59:59.9999991Z", "2016-12-31T23:59:59.999999Z", True),
    ("2016-12-31T23:59:59.9999990Z", "2016-12-31T23:59:59.999999Z", False),
    ("2016-12-31T24:00:00Z", "2016-12-31T23:59:59.999999Z", True),
    ("2016-12-31T24:00:00Z", "2017-01-01T00:00:00Z", False),
    # the end of the last day that a datetime can hold; xsd:dateTime allows it
    ("9999-12-31T24:00:00Z", "9999-12-31T23:59:59.999999Z", True),
    ("9999-12-31T23:59:59.999999Z", "9999-12-31T23:59:59.999999Z", False),
])
def test_compared_exactly(obs_time, as_of, future):
    """the check compares leap seconds, midnight at 24:00:00 and fractions
    finer than a microsecond; it does not skip or round them"""
    assert bool(checks.future_obstimes(with_times(obs_time), as_of=as_of)) == future
