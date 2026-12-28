"""ades.checks: checks beyond the ADES standard (#103 decision 9)"""

import datetime

import pytest

import ades
from ades import checks
from test_validator import FIELDS, HEAD, ROW

OBS_TIME = "2023-07-06T00:17:43.77Z"
UTC = datetime.timezone.utc


def with_times(*times):
    return HEAD + FIELDS + "".join(ROW.replace(OBS_TIME, t) for t in times)


def test_future_obstimes(monkeypatch):
    monkeypatch.setattr(checks, "_now", lambda: datetime.datetime(2025, 1, 1, tzinfo=UTC))
    text = with_times(OBS_TIME, "2025-01-01T00:00:00.5Z", "2025-01-01T00:00:00Z")
    (issue,) = checks.future_obstimes(text)
    assert isinstance(issue, ades.Issue)
    assert (issue.rule, issue.code, issue.field, issue.value, issue.record) == (
        "obsTime-future", "obsTime-future", "obsTime", "2025-01-01T00:00:00.5Z", 2)
    assert issue.path == "/ades/obsBlock/obsData/optical[2]/obsTime"
    assert str(issue) == "line 16: obsTime 2025-01-01T00:00:00.5Z is later than 2025-01-01T00:00:00Z"
    assert checks.future_obstimes(ades.read(text)) == [issue]
    assert ades.validate_document(text).ok  # not part of validation
    # absent or malformed: validate_document() reports it
    assert checks.future_obstimes(with_times("", "2093-02-30T00:00:00Z")) == []


@pytest.mark.parametrize("as_of, margin, limit", [
    ("2023-07-06T00:17:43.77Z", 0, None),
    ("2023-07-06T00:17:43.76Z", 0, "2023-07-06T00:17:43.76Z"),
    ("2023-07-06T00:12:43.77Z", 4, "2023-07-06T00:16:43.77Z"),
    ("2023-07-06T00:12:43.77Z", 5, None),
    (datetime.datetime(2023, 7, 6, 0, 17, 43), 0, "2023-07-06T00:17:43Z"),  # UTC
    (datetime.datetime(2023, 7, 6, 2, 17, 43, tzinfo=datetime.timezone(datetime.timedelta(hours=2))),
     0, "2023-07-06T00:17:43Z"),
    (datetime.datetime.max, 1, None),
])
def test_as_of_and_margin(as_of, margin, limit):
    found = checks.future_obstimes(with_times(OBS_TIME), as_of=as_of,
                                   margin=datetime.timedelta(minutes=margin))
    assert [i.message for i in found] == (
        ["obsTime {} is later than {}".format(OBS_TIME, limit)] if limit else [])


def test_bad_arguments():
    with pytest.raises(ValueError, match="not an ADES time"):
        checks.future_obstimes(with_times(OBS_TIME), as_of="last year")
    with pytest.raises(ValueError, match="margin"):
        checks.future_obstimes(with_times(OBS_TIME), margin=datetime.timedelta(seconds=-1))


@pytest.mark.parametrize("obs_time, as_of, future", [
    ("2016-12-31T23:59:60.5Z", "2016-12-31T23:59:59.999999Z", True),
    ("2016-12-31T23:59:60.5Z", "2017-01-01T00:00:00Z", False),
    ("2016-12-31T23:59:59.9999991Z", "2016-12-31T23:59:59.999999Z", True),
    ("2016-12-31T23:59:59.9999990Z", "2016-12-31T23:59:59.999999Z", False),
    ("2016-12-31T24:00:00Z", "2016-12-31T23:59:59.999999Z", True),
    ("2016-12-31T24:00:00Z", "2017-01-01T00:00:00Z", False),
    ("9999-12-31T24:00:00Z", "9999-12-31T23:59:59.999999Z", True),
])
def test_times_are_compared_exactly(obs_time, as_of, future):
    """leap seconds, 24:00:00, and fractions finer than a microsecond"""
    assert bool(checks.future_obstimes(with_times(obs_time), as_of=as_of)) == future
