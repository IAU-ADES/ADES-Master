"""Record's accessors, and the field lists from adesmaster.xml (#103 step 4)"""

import datetime
import pathlib
import sys
from decimal import Decimal

import pytest

import ades
from ades import adesutility
from ades.fields import DESIGNATION_FIELDS, POSITION_FIELDS

INPUT_DIR = pathlib.Path(__file__).resolve().parent / "input"
UTC = datetime.timezone.utc

VALUES = {
    "permID": "433", "provID": "2022 KW", "artSat": "2019-029A", "trkSub": "t1",
    "mode": "CCD", "stn": "F51", "obsTime": "2023-07-06T00:17:43.77Z",
    "ra": "215.1", "dec": "-10.2", "astCat": "Gaia2", "obsCenter": "Jupiter",
    "deltaRA": "12.5", "deltaDec": "-3.25", "dist": "12.5", "pa": "271.0",
    "raStar": "42.1", "decStar": "5.9", "trx": "253", "rcv": "253", "frq": "8560",
    "delay": "1234.5678", "rmsDelay": "0.25", "obsSubID": "s1", "obsID": "a1b2c3",
}
CONTEXT = ("<obsContext><observatory><mpcCode>F51</mpcCode></observatory>"
           "<submitter><name>A</name></submitter><observers><name>A</name></observers>"
           "<measurers><name>A</name></measurers><telescope><design>reflector</design>"
           "<aperture>2.2</aperture><detector>CCD</detector></telescope></obsContext>")
# the fields that complete each record type, with its always required fields
MEASUREMENT = {"optical": (), "offset": ("deltaRA", "deltaDec"),
               "occultation": ("deltaRA", "deltaDec"), "radar": ("delay", "rmsDelay")}


def document(record_type, names, **values):
    """A document with one record, which has the fields names and values"""
    values = {**{name: VALUES[name] for name in names}, **values}
    order = ades.allowed_fields(record_type)
    body = "".join("<{0}>{1}</{0}>".format(n, values[n]) for n in sorted(values, key=order.index))
    record = "<{0}>{1}</{0}>".format(record_type, body)
    if record_type != "radar":
        record = "<obsBlock>{}<obsData>\n{}</obsData></obsBlock>".format(CONTEXT, record)
    return ades.read('<ades version="2022">{}</ades>'.format(record))


def record(record_type="optical", names=(), **values):
    return next(document(record_type, names, **values).records())


def valid(record_type, names, schema="general"):
    return ades.validate_document(document(record_type, names), schema).ok


def complete(record_type):
    return {*ades.always_required_fields(record_type), *MEASUREMENT[record_type]}


# ----------------------------------------------------------------------
# designations and positions


@pytest.mark.parametrize("ids, expected", [
    ({"permID": "433", "provID": "1898 DQ", "trkSub": "t1"}, ("permID", "433")),
    ({"provID": "2022 KW", "artSat": "2019-029A"}, ("provID", "2022 KW")),
    ({"artSat": "2019-029A"}, ("artSat", "2019-029A")),
    ({"permID": " ", "provID": "", "trkSub": "t1"}, None),
])
def test_designation(ids, expected):
    assert record(**ids).designation() == expected


@pytest.mark.parametrize("record_type, names, kind, fields", [
    ("optical", "ra dec", "absolute", ("ra", "dec")),
    ("optical", "ra", None, None),
    ("offset", "deltaRA deltaDec", "offset", ("deltaRA", "deltaDec")),
    ("offset", "deltaRA", None, None),  # half a pair, which validation refuses
    ("occultation", "raStar decStar dist pa", "offset", ("dist", "pa")),
    ("radar", "delay rmsDelay", None, None),
])
def test_position(record_type, names, kind, fields):
    rec = record(record_type, names.split())
    assert (rec.position_kind(), rec.position_fields()) == (kind, fields)


# ----------------------------------------------------------------------
# typed values


@pytest.mark.parametrize("getter, text, value", [
    ("get_float", "+40.61177", 40.61177), ("get_float", ".5", 0.5), ("get_float", " 12 ", 12.0),
    ("get_float", "1.5E-3", 0.0015), ("get_float", "0e-400", 0.0), ("get_float", "1e-320", 1e-320),
    ("get_decimal", "215.100000", Decimal("215.100000")), ("get_decimal", "1e309", Decimal("1E+309")),
    ("get_int", "+3", 3), ("get_int", "-14", -14), ("get_int", "007", 7),
    ("get_time", "2023-07-06T00:17:43.77Z", datetime.datetime(2023, 7, 6, 0, 17, 43, 770000, UTC)),
    ("get_time", "2023-07-06T00:17:43Z", datetime.datetime(2023, 7, 6, 0, 17, 43, 0, UTC)),
    ("get_time", "2023-07-06T00:17:43.12345600Z",
     datetime.datetime(2023, 7, 6, 0, 17, 43, 123456, UTC)),
    ("get_time", "2023-12-31T24:00:00.0Z", datetime.datetime(2024, 1, 1, tzinfo=UTC)),
])
def test_typed_values(getter, text, value):
    found = getattr(record(remarks=text), getter)("remarks")
    assert (found, str(found)) == (value, str(value))  # str: a Decimal keeps its last zeros


@pytest.mark.parametrize("getter, text, reason", [
    *[("get_float", text, "not a number") for text in
      ("abc", "nan", "-Infinity", "1,5", "1.2.3", "0x10", "\u0661\u0662")],  # Arabic-Indic digits
    ("get_float", "-1e309", "too large for a float"),
    ("get_float", "1e-400", "too small for a float"),
    ("get_decimal", "1e999999999999999999999999", "too large an exponent"),
    *[("get_int", text, "not an integer") for text in ("1.0", "1e3", "x", "\u0661\u0662")],
    *[("get_time", text, "not an ADES time") for text in
      ("2023-07-06 00:17:43Z", "2023-07-06T00:17:43", "2023-07-06T00:17:43+00:00")],
    ("get_time", "2023-02-30T00:00:00Z", "not a date"),
    *[("get_time", text, "not a time of day") for text in
      ("2023-07-06T25:00:00Z", "2023-07-06T24:00:00.1Z", "2023-07-06T12:00:60Z")],
    ("get_time", "2016-12-31T23:59:60Z", "a leap second"),
    ("get_time", "2023-07-06T00:17:43.1234567Z", "finer than a microsecond"),
    ("get_time", "9999-12-31T24:00:00Z", "after the last day"),
])
def test_values_that_cannot_be_converted(getter, text, reason):
    with pytest.raises(ades.AdesError) as excinfo:
        getattr(record(remarks=text), getter)("remarks")
    assert excinfo.value.line == 2
    assert excinfo.value.message.startswith("remarks of record 1: {!r} is ".format(text))
    assert reason in excinfo.value.message


@pytest.mark.skipif(not hasattr(sys, "get_int_max_str_digits"), reason="int() has no limit here")
def test_an_int_with_too_many_digits():
    with pytest.raises(ades.AdesError):
        record(remarks="9" * 5000).get_int("remarks")


@pytest.mark.parametrize("getter", ["get_float", "get_decimal", "get_int", "get_time"])
def test_absent_or_empty_is_none(getter):
    rec = record(mag="")
    assert getattr(rec, getter)("mag") is None
    assert getattr(rec, getter)("rmsMag") is None


# ----------------------------------------------------------------------
# field lists.  The tests check them by validating documents


def test_field_lists():
    allowed, required, _ = adesutility.getAdesTables()
    for element, names in allowed.items():
        if names:
            everything, general, submit = (
                ades.allowed_fields(element, schema) for schema in (None, "general", "submit"))
            assert everything == tuple(names)
            assert set(submit) <= set(general) == set(everything)
            assert submit == tuple(name for name in general if name in submit)  # the same order
    for element in ades.reader.RECORD_TYPES:
        assert ades.always_required_fields(element) == tuple(required[element])
    assert ades.always_required_fields("obsContext") == (
        "observatory", "submitter", "measurers", "telescope")
    assert ades.always_required_fields("telescope") == ("design", "aperture", "detector")


@pytest.mark.parametrize("element", ["obsBlock", "obsContext", "observatory", "submitter",
                                     "measurers", "telescope"])
def test_always_required_fields_of_contexts(element):
    for name in ades.allowed_fields(element):
        doc = ades.read(INPUT_DIR / "obs_v2022.xml")
        holder = next(doc.tree.iter(element))
        found = holder.findall(name)
        for child in found:
            holder.remove(child)
        if found:
            assert ades.validate_document(doc, "general").ok == (
                name not in ades.always_required_fields(element)), name


@pytest.mark.parametrize("record_type", ades.reader.RECORD_TYPES)
def test_always_required_fields_of_records(record_type):
    names = complete(record_type)
    assert not valid(record_type, names)  # they are not enough: no identifier
    for identifier in DESIGNATION_FIELDS:
        assert valid(record_type, names | {identifier})
    assert valid(record_type, names | {"trkSub"}) == (record_type != "radar")
    for name in ades.always_required_fields(record_type):
        assert not valid(record_type, names - {name} | {"permID"}), name


@pytest.mark.parametrize("record_type", ["offset", "occultation"])
def test_position_fields_are_the_pairs_of_the_schema(record_type):
    names = {*ades.always_required_fields(record_type), "permID"}
    for _, pair in POSITION_FIELDS[record_type]:
        assert valid(record_type, names | set(pair))
        assert not valid(record_type, names | {pair[0]})


def test_submit_leaves_out_what_the_mpc_fills_in():
    names = complete("optical") | {"permID"}
    assert valid("optical", names | {"obsSubID"}, "submit")
    assert not valid("optical", names | {"obsID"}, "submit")
    assert "obsSubID" in ades.allowed_fields("optical", "submit")
    assert "obsID" not in ades.allowed_fields("optical", "submit")


def test_unknown_elements_and_schemas():
    for element in ("nosuch", "ra", ""):
        for function in (ades.allowed_fields, ades.always_required_fields):
            with pytest.raises(ValueError, match="not an ADES element with fields"):
                function(element)
    with pytest.raises(ValueError, match="schema"):
        ades.allowed_fields("optical", "strict")
