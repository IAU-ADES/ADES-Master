"""Convenience accessors: identifiers, positions, typed values, field lists (#103 step 4)"""

import datetime
import decimal
import pathlib

import pytest

import ades
from ades import adesutility, psvtoxml, validator
from ades._time import key_of, time_key
from ades.fields import DESIGNATION_FIELDS, IDENTIFIER_FIELDS, POSITION_FIELDS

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
    ("2023-07-06T24:00:00Z", datetime.datetime(2023, 7, 7, 0, 0, 0, 0, UTC)),
    ("2023-12-31T24:00:00.000000Z", datetime.datetime(2024, 1, 1, 0, 0, 0, 0, UTC)),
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
    ("2023-07-06T24:00:00.000001Z", "24 is an hour only in 24:00:00"),
    ("2023-07-06T24:01:00Z", "24 is an hour only in 24:00:00"),
    ("2023-07-06T25:00:00Z", "not a date"),
    ("\u0662023-07-06T00:00:00Z", "not an ADES time"),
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


@pytest.mark.parametrize("obs_time, as_of, future", [
    ("2016-12-31T23:59:60.5Z", "2016-12-31T23:59:59.999999Z", True),
    ("2016-12-31T23:59:60.5Z", "2017-01-01T00:00:00Z", False),
    ("2016-12-31T23:59:59.9999991Z", "2016-12-31T23:59:59.999999Z", True),
    ("2016-12-31T23:59:59.9999990Z", "2016-12-31T23:59:59.999999Z", False),
    ("2016-12-31T24:00:00Z", "2016-12-31T23:59:59.999999Z", True),
    ("2016-12-31T24:00:00Z", "2017-01-01T00:00:00Z", False),
])
def test_validator_compares_times_exactly(obs_time, as_of, future):
    """leap seconds, midnight at 24:00:00 and fractions finer than a
    microsecond, which get_time() refuses, are compared exactly"""
    text = HEAD + "permID|mode|stn|obsTime|ra|dec|astCat\n" + \
        "433|CCD|F51|{}|215.1|-10.2|Gaia2\n".format(obs_time)
    rules = {i.rule for i in ades.validate_document(text, "general", as_of=as_of).issues}
    assert ("obsTime-future" in rules) == future
    early = ades.validate_document(text, "general", as_of="2100-01-01T00:00:00Z",
                                   earliest=as_of).issues
    assert ("obsTime-too-early" in {i.rule for i in early}) == (not future and obs_time != as_of
                                                                and time_key(obs_time) < time_key(as_of))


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


# what the constants claim, checked by validating documents against the
# general schema, rather than against the flattened tables

VALUES = {
    "permID": "433", "provID": "2022 KW", "artSat": "2019-029A", "trkSub": "t1",
    "mode": "CCD", "stn": "F51", "obsTime": "2023-07-06T00:17:43.77Z",
    "ra": "215.1", "dec": "-10.2", "astCat": "Gaia2", "obsCenter": "Jupiter",
    "deltaRA": "12.5", "deltaDec": "-3.25", "dist": "12.5", "pa": "271.0",
    "raStar": "42.1", "decStar": "5.9", "trx": "253", "rcv": "253", "frq": "8560",
    "delay": "1234.5678", "rmsDelay": "0.25", "doppler": "-1234.5", "rmsDoppler": "0.5",
    "obsSubID": "s1", "obsID": "a1b2c3",
}
CONTEXT = ("<obsContext><observatory><mpcCode>F51</mpcCode></observatory>"
           "<submitter><name>A</name></submitter><observers><name>A</name></observers>"
           "<measurers><name>A</name></measurers><telescope><design>reflector</design>"
           "<aperture>2.2</aperture><detector>CCD</detector></telescope></obsContext>")


def xml_record(record_type, fields):
    order = ades.allowed_fields(record_type)
    body = "".join("<{0}>{1}</{0}>".format(f, VALUES[f]) for f in sorted(fields, key=order.index))
    record = "<{0}>{1}</{0}>".format(record_type, body)
    if record_type == "radar":
        return '<ades version="2022">{}</ades>'.format(record)
    return '<ades version="2022"><obsBlock>{}<obsData>{}</obsData></obsBlock></ades>'.format(
        CONTEXT, record)


def general_ok(record_type, fields):
    return ades.validate_document(xml_record(record_type, fields), "general", checks=()).ok


MEASUREMENT = {"optical": (), "offset": ("deltaRA", "deltaDec"),
               "occultation": ("deltaRA", "deltaDec"), "radar": ("delay", "rmsDelay")}


@pytest.mark.parametrize("record_type", ades.reader.RECORD_TYPES)
def test_required_fields_are_required_and_not_enough(record_type):
    required = set(ades.required_fields(record_type))
    complete = required | set(MEASUREMENT[record_type]) | {"permID"}
    assert general_ok(record_type, complete)
    for field in required:
        assert not general_ok(record_type, complete - {field}), field
    assert not general_ok(record_type, complete - {"permID"})  # no identifier


@pytest.mark.parametrize("record_type", ["optical", "offset", "occultation"])
@pytest.mark.parametrize("identifier", IDENTIFIER_FIELDS)
def test_each_identifier_is_enough_for_optical_types(record_type, identifier):
    fields = set(ades.required_fields(record_type)) | set(MEASUREMENT[record_type])
    assert general_ok(record_type, fields | {identifier})


@pytest.mark.parametrize("designation", DESIGNATION_FIELDS)
def test_radar_needs_a_designation(designation):
    fields = set(ades.required_fields("radar")) | set(MEASUREMENT["radar"])
    assert general_ok("radar", fields | {designation})
    assert not general_ok("radar", fields | {"trkSub"})


@pytest.mark.parametrize("record_type", ["offset", "occultation"])
def test_position_fields_are_the_schemas_pairs(record_type):
    base = set(ades.required_fields(record_type)) | {"permID"}
    pairs = [pair for _, pair in POSITION_FIELDS[record_type]]
    assert pairs == [("deltaRA", "deltaDec"), ("dist", "pa")]
    for pair in pairs:
        assert general_ok(record_type, base | set(pair))
        assert not general_ok(record_type, base | {pair[0]})  # half a pair
    assert not general_ok(record_type, base)  # no offset


def test_optical_position_is_ra_dec_and_no_offset():
    assert POSITION_FIELDS["optical"] == (("absolute", ("ra", "dec")),)
    assert {"ra", "dec"} <= set(ades.required_fields("optical"))
    assert not {"deltaRA", "deltaDec", "dist", "pa"} & set(ades.allowed_fields("optical"))
    assert "radar" not in POSITION_FIELDS


# ----------------------------------------------------------------------
# allowed_fields() by schema


@pytest.mark.parametrize("element", list(ades.reader.RECORD_TYPES)
                         + ["opticalResidual", "radarResidual", "observatory", "obsContext"])
def test_allowed_fields_by_schema(element):
    everything = ades.allowed_fields(element)
    general = ades.allowed_fields(element, "general")
    submit = ades.allowed_fields(element, "submit")
    assert set(general) == set(everything)
    assert set(submit) <= set(general)
    assert [f for f in general if f in submit] == list(submit)  # same order


def test_submit_leaves_out_what_the_mpc_fills_in():
    submit = ades.allowed_fields("optical", "submit")
    for field in ("obsID", "trkID", "trkMPC", "resRA", "localUse"):
        assert field in ades.allowed_fields("optical", "general")
        assert field not in submit
    assert {"permID", "trkSub", "obsSubID", "ra", "remarks"} <= set(submit)


def test_submit_fields_validate():
    """a submit field is accepted by the submit schema, a general-only one is not"""
    base = set(ades.required_fields("optical")) | {"permID"}
    ok = lambda fields: ades.validate_document(
        xml_record("optical", fields), "submit", checks=()).ok
    assert ok(base | {"obsSubID"})
    assert not ok(base | {"obsID"})


def test_allowed_fields_bad_schema():
    with pytest.raises(ValueError, match="schema"):
        ades.allowed_fields("optical", "strict")
    with pytest.raises(ValueError, match="not an ADES element"):
        ades.allowed_fields("nosuch", "submit")


# ----------------------------------------------------------------------
# designation(), and object_id() is not a key across files


def test_designation_and_object_id():
    assert optical(permID="433", trkSub="t1").designation() == ("permID", "433")
    assert optical(trkSub="t1").designation() is None
    assert optical(trkSub="t1").object_id() == ("trkSub", "t1")


def test_same_trksub_in_two_submissions_is_not_one_object():
    first, second = optical(trkSub="t1"), optical(trkSub="t1")
    assert first.object_id() == second.object_id()  # a label, not a key
    assert first.designation() is None and second.designation() is None


def test_radar_trksub_alone_is_read_but_not_valid():
    with_designation = xml_record("radar", set(ades.required_fields("radar"))
                                  | set(MEASUREMENT["radar"]) | {"permID"})
    xml = with_designation.replace("<permID>433</permID>", "<trkSub>t1</trkSub>")
    (record,) = ades.read(xml).records()
    assert record.object_id() == ("trkSub", "t1")
    assert record.designation() is None
    assert ades.validate_document(with_designation, "general", checks=()).ok
    (issue,) = ades.validate_document(xml, "general", checks=()).issues
    assert issue.field == "trkSub"


# ----------------------------------------------------------------------
# positions follow the record type


def test_position_of_a_malformed_record_follows_its_type():
    xml = '<ades version="2022"><radar><permID>1</permID><trx>-14</trx><rcv>-14</rcv>' \
          "<obsTime>2018-11-01T12:00:00Z</obsTime><ra>1</ra><dec>2</dec>" \
          "<deltaRA>1</deltaRA><deltaDec>2</deltaDec><frq>8560</frq></radar>" \
          '<optical><permID>1</permID><deltaRA>1</deltaRA><deltaDec>2</deltaDec></optical>' \
          '</ades>'
    radar, optical_ = ades.read(xml).records()
    assert (radar.position_kind(), radar.position_fields()) == (None, None)
    assert (optical_.position_kind(), optical_.position_fields()) == (None, None)


def test_occultation_with_a_polar_offset():
    text = HEAD + "permID|mode|stn|obsTime|raStar|decStar|dist|pa|astCat\n" \
        "319|OCC|F51|2010-10-22T12:22:12.59Z|42.1|5.9|0.3|271.5|Gaia2\n"
    (record,) = ades.read(text).records()
    assert (record.position_kind(), record.position_fields()) == ("offset", ("dist", "pa"))
    assert record.get_float("dist") == 0.3 and record.get_float("pa") == 271.5


def test_xml_and_psv_give_the_same_accessor_results(tmp_path):
    psv = tmp_path / "mixed.psv"
    half_pair = ("permID|mode|stn|obsTime|obsCenter|deltaRA|deltaDec\n"
                 "433|CCD|F51|2023-07-07T01:00:00Z|Jupiter|12.5|\n")
    assert half_pair in MIXED
    psv.write_text(MIXED.replace(half_pair, ""))
    xml = tmp_path / "mixed.xml"
    psvtoxml.psvtoxml(str(psv), str(xml))

    def results(path):
        out = []
        for r in ades.read(path).records():
            out.append((r.type, r.object_id(), r.designation(), r.position_kind(),
                        r.position_fields(), r.get_time(),
                        [r.get_decimal(f) for f in r.position_fields() or ()]))
        return out

    assert results(psv) == results(xml)
    assert len(results(psv)) == 5


# ----------------------------------------------------------------------
# numbers a float, Decimal or int cannot hold, and digits of other scripts


@pytest.mark.parametrize("text, reason", [
    ("1e309", "too large for a float"),
    ("-1e309", "too large for a float"),
    ("1e-400", "too small for a float"),
    ("\u0661\u0662", "not a number"),  # Arabic-Indic digits
    ("\uff11.5", "not a number"),  # a fullwidth digit
])
def test_get_float_refuses_what_it_cannot_hold(text, reason):
    with pytest.raises(ades.AdesError, match=reason):
        optical(mag=text).get_float("mag")


@pytest.mark.parametrize("text, value", [("0e-400", 0.0), ("1e-320", 1e-320), ("-0.0", -0.0)])
def test_get_float_zero_and_subnormal(text, value):
    assert optical(mag=text).get_float("mag") == value


def test_get_decimal_keeps_huge_exponents_or_refuses():
    assert optical(mag="1e309").get_decimal("mag") == decimal.Decimal("1E+309")
    with pytest.raises(ades.AdesError, match="too large an exponent"):
        optical(mag="1e999999999999999999999999999999999999").get_decimal("mag")


def test_get_int_refuses_what_int_cannot_read():
    with pytest.raises(ades.AdesError) as excinfo:
        optical(nStars="9" * 5000).get_int("nStars")
    assert excinfo.value.line == 5
    with pytest.raises(ades.AdesError, match="not an integer"):
        optical(nStars="\u0661\u0662").get_int("nStars")
