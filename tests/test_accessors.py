"""Convenience accessors: identifiers, positions, typed values, field lists (#103 step 4)"""

import datetime
import decimal
import pathlib

import pytest

import ades
from ades import adesutility, validator
from ades.fields import IDENTIFIER_FIELDS, POSITION_FIELDS

TESTS_DIR = pathlib.Path(__file__).resolve().parent
INPUT_DIR = TESTS_DIR / "input"

HEAD = "# version=2022\n# observatory\n! mpcCode F51\n"
UTC = datetime.timezone.utc


def record(fields, values):
    """The one record of a PSV document with these fields and values"""
    (rec,) = ades.read(HEAD + "|".join(fields) + "\n" + "|".join(values) + "\n").records()
    return rec


def optical(**extra):
    fields = {"mode": "CCD", "stn": "F51", "obsTime": "2023-07-06T00:17:43.77Z",
              "ra": "215.1", "dec": "-10.2", "astCat": "Gaia2"}
    ids = {k: extra.pop(k) for k in list(extra) if k in IDENTIFIER_FIELDS}
    fields.update(extra)
    fields = {**ids, **fields}
    return record(list(fields), list(fields.values()))


# ----------------------------------------------------------------------
# object_id()


@pytest.mark.parametrize("ids, expected", [
    ({"permID": "433"}, ("permID", "433")),
    ({"permID": "433", "provID": "1898 DQ"}, ("permID", "433")),
    ({"provID": "2022 KW"}, ("provID", "2022 KW")),
    ({"provID": "2022 KW", "trkSub": "t1"}, ("provID", "2022 KW")),
    ({"artSat": "2019-029A"}, ("artSat", "2019-029A")),
    ({"trkSub": "t1"}, ("trkSub", "t1")),
    ({"permID": " ", "provID": "", "trkSub": "t1"}, ("trkSub", "t1")),
], ids=lambda v: str(v))
def test_object_id(ids, expected):
    assert optical(**ids).object_id() == expected
    assert optical(**ids).object_id().field == expected[0]


def test_object_id_none():
    rec = record(["mode", "stn", "obsTime", "ra", "dec", "astCat"],
                 ["CCD", "F51", "2023-07-06T00:17:43.77Z", "215.1", "-10.2", "Gaia2"])
    assert rec.object_id() is None


def test_object_id_of_every_test_input():
    for path in sorted(INPUT_DIR.glob("*.xml")) + sorted(INPUT_DIR.glob("*.psv")):
        try:
            doc = ades.read(path)
        except ades.AdesError:
            continue
        for rec in doc.records():
            object_id = rec.object_id()
            assert object_id is not None, (path.name, rec)
            assert rec[object_id.field].strip() == object_id.value


# ----------------------------------------------------------------------
# position_kind() and position_fields()

MIXED = """# version=2022
# observatory
! mpcCode F51
permID|mode|stn|obsTime|ra|dec|astCat
433|CCD|F51|2023-07-06T00:17:43.77Z|215.1|-10.2|Gaia2
permID|mode|stn|obsTime|obsCenter|deltaRA|deltaDec
433|CCD|F51|2023-07-07T01:00:00Z|Jupiter|12.5|-3.25
permID|mode|stn|obsTime|obsCenter|dist|pa
433|CCD|F51|2023-07-07T01:00:00Z|Jupiter|12.5|271.0
permID|mode|stn|obsTime|raStar|decStar|deltaRA|deltaDec|astCat
319|OCC|F51|2010-10-22T12:22:12.59Z|42.1|5.9|0.1|0.2|Gaia2
permID|mode|stn|obsTime|obsCenter|deltaRA|deltaDec
433|CCD|F51|2023-07-07T01:00:00Z|Jupiter|12.5|
permID|trx|rcv|obsTime|frq|delay|rmsDelay|com
101955|-14|-14|2018-11-01T12:00:00Z|8560|1234.5678|0.25|1
"""


def test_positions():
    found = [(r.type, r.position_kind(), r.position_fields()) for r in ades.read(MIXED).records()]
    assert found == [
        ("optical", "absolute", ("ra", "dec")),
        ("offset", "offset", ("deltaRA", "deltaDec")),
        ("offset", "offset", ("dist", "pa")),
        ("occultation", "offset", ("deltaRA", "deltaDec")),
        ("offset", None, None),  # half a pair: validation rejects it
        ("radar", None, None),
    ]


# ----------------------------------------------------------------------
# typed values


@pytest.mark.parametrize("text, value", [
    ("215.1", 215.1), ("+40.61177", 40.61177), ("-0.5", -0.5), (".5", 0.5),
    ("12", 12.0), ("1.5E-3", 0.0015), ("  7.25 ", 7.25),
])
def test_get_float(text, value):
    assert optical(mag=text).get_float("mag") == value


@pytest.mark.parametrize("text", ["abc", "nan", "inf", "-Infinity", "1,5", "1.2.3", "0x10"])
def test_get_float_refuses(text):
    rec = optical(mag=text)
    with pytest.raises(ades.AdesError) as excinfo:
        rec.get_float("mag")
    assert excinfo.value.line == 5
    assert excinfo.value.message == "mag of record 1: {!r} is not a number".format(text)


def test_absent_or_empty_is_none():
    rec = optical(mag="", nStars="")
    for get in (rec.get_float, rec.get_decimal, rec.get_int, rec.get_time):
        assert get("mag") is None
        assert get("rmsMag") is None  # absent


def test_get_decimal_keeps_every_digit():
    rec = optical(ra="215.100000")
    assert rec.get_decimal("ra") == decimal.Decimal("215.100000")
    assert str(rec.get_decimal("ra")) == "215.100000"
    with pytest.raises(ades.AdesError):
        optical(ra="x").get_decimal("ra")


@pytest.mark.parametrize("text, value", [("183", 183), ("+3", 3), ("-14", -14), ("007", 7)])
def test_get_int(text, value):
    assert optical(nStars=text).get_int("nStars") == value


@pytest.mark.parametrize("text", ["1.0", "1e3", "twelve"])
def test_get_int_refuses(text):
    with pytest.raises(ades.AdesError, match="not an integer"):
        optical(nStars=text).get_int("nStars")


@pytest.mark.parametrize("text, value", [
    ("2023-07-06T00:17:43.77Z", datetime.datetime(2023, 7, 6, 0, 17, 43, 770000, UTC)),
    ("2023-07-06T00:17:43Z", datetime.datetime(2023, 7, 6, 0, 17, 43, 0, UTC)),
    ("2023-07-06T00:17:43.123456Z", datetime.datetime(2023, 7, 6, 0, 17, 43, 123456, UTC)),
    ("2023-07-06T00:17:43.12345600Z", datetime.datetime(2023, 7, 6, 0, 17, 43, 123456, UTC)),
])
def test_get_time(text, value):
    rec = optical(obsTime=text)
    assert rec.get_time() == value
    assert rec.get_time("obsTime").tzinfo is UTC


@pytest.mark.parametrize("text, reason", [
    ("2023-07-06 00:17:43Z", "not an ADES time"),
    ("2023-07-06T00:17:43", "not an ADES time"),
    ("2023-07-06T00:17:43+00:00", "not an ADES time"),
    ("2023-02-30T00:00:00Z", "not a date"),
    ("2016-12-31T23:59:60Z", "leap second"),
    ("2023-07-06T00:17:43.1234567Z", "finer than a microsecond"),
])
def test_get_time_refuses(text, reason):
    with pytest.raises(ades.AdesError) as excinfo:
        optical(obsTime=text).get_time()
    assert reason in excinfo.value.message
    assert excinfo.value.message.startswith("obsTime of record 1: ")
    assert excinfo.value.line == 5


def test_typed_value_error_in_xml_names_the_record():
    xml = ('<ades version="2022">\n<obsBlock><obsContext/><obsData>\n'
           "<optical><permID>1</permID></optical>\n"
           "<optical><permID>2</permID>\n<nStars>x</nStars></optical>\n"
           "</obsData></obsBlock></ades>\n")
    second = list(ades.read(xml).records())[1]
    with pytest.raises(ades.AdesError) as excinfo:
        second.get_int("nStars")
    assert str(excinfo.value) == "line 4: nStars of record 2: 'x' is not an integer"


def test_validator_still_compares_leap_seconds_and_fine_fractions(monkeypatch):
    """validate_document() compares the times get_time() refuses: a leap second as the
    last microsecond of its minute, and a fraction cut to microseconds"""
    fixed = datetime.datetime(2016, 12, 31, 23, 59, 59, tzinfo=UTC)
    monkeypatch.setattr(validator, "_now", lambda: fixed)
    head = HEAD + "permID|mode|stn|obsTime|ra|dec|astCat\n"

    def rules(obs_time):
        text = head + "433|CCD|F51|{}|215.1|-10.2|Gaia2\n".format(obs_time)
        return {i.rule for i in ades.validate_document(text, "general").issues}

    assert "obsTime-future" in rules("2016-12-31T23:59:60.5Z")
    assert "obsTime-future" not in rules("2016-12-31T23:59:58.9999999Z")
    assert "obsTime-future" in rules("2016-12-31T23:59:59.0000019Z")


# ----------------------------------------------------------------------
# required_fields() and allowed_fields(), and the constants, from adesmaster.xml


@pytest.mark.parametrize("element", list(ades.reader.RECORD_TYPES)
                         + ["opticalResidual", "radarResidual", "observatory", "telescope"])
def test_field_lists_are_the_master_tables(element):
    allowed, required, _ = adesutility.getAdesTables()
    assert ades.allowed_fields(element) == tuple(allowed[element])
    assert ades.required_fields(element) == tuple(required[element])
    assert set(ades.required_fields(element)) <= set(ades.allowed_fields(element))


def test_required_optical():
    assert ades.required_fields("optical") == ("mode", "stn", "obsTime", "ra", "dec", "astCat")


@pytest.mark.parametrize("element", ["nosuch", "ra", "", "ades"[:0]])
def test_unknown_element(element):
    with pytest.raises(ValueError, match="not an ADES element with fields"):
        ades.allowed_fields(element)
    with pytest.raises(ValueError):
        ades.required_fields(element)


@pytest.mark.parametrize("record_type", ades.reader.RECORD_TYPES)
def test_identifier_fields_agree_with_adesmaster(record_type):
    """allowed in every record type, in the order object_id() prefers them, and
    never required on their own (one of them is: a choice)"""
    allowed = ades.allowed_fields(record_type)
    assert [f for f in allowed if f in IDENTIFIER_FIELDS] == list(IDENTIFIER_FIELDS)
    assert not set(IDENTIFIER_FIELDS) & set(ades.required_fields(record_type))


def test_position_fields_agree_with_adesmaster():
    pairs = {kind_pair[1]: kind_pair[0] for kind_pair in POSITION_FIELDS}
    required = {t: set(ades.required_fields(t)) for t in ades.reader.RECORD_TYPES}
    allowed = {t: set(ades.allowed_fields(t)) for t in ades.reader.RECORD_TYPES}
    assert {"ra", "dec"} <= required["optical"]
    for pair, kind in pairs.items():
        if kind == "offset":
            for record_type in ("offset", "occultation"):
                assert set(pair) <= allowed[record_type]
                assert not set(pair) & required[record_type]  # a choice of two pairs
            assert not set(pair) & allowed["optical"]
    assert not any(set(pair) & allowed["radar"] for pair in pairs)
