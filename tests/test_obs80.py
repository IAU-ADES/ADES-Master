"""obs80 in memory: doc.to_obs80(), record.obs80_lines(), obs80writer"""

import io
import pathlib
from concurrent.futures import ThreadPoolExecutor

import pytest

import ades
from ades import obs80writer, xmltompc80col
from golden_cases import GOLDEN_DIR, golden_output_name, read_output
from test_validator import READABLE, name_of
from test_xmltompc80col_columns import RADAR, ROVER

INPUT_DIR = pathlib.Path(__file__).resolve().parent / "input"
OPTICAL = {k: v for k, v in ROVER.items() if k not in ("sys", "ctr", "pos1", "pos2", "pos3")}
HEADER_KEYS = ("COD ", "CON ", "OBS ", "MEA ", "TEL ", "COM ")

# What to_obs80() refuses: the line of the record, and the message
REFUSALS = {
    "obs_ITF_trksub.xml": (42, "invalid trkSub /022KW"),
    "standaloneResidual.xml": (3, "obs80 has no format for <opticalResidual> records"),
    "trksub_9chars.xml": (45, "invalid trkSub gf00360dc"),
    "obs_multiple_errors.xml": (42, "illegal decRaToSexRa input '999.589699'"),
    "unknown_record.xml": (42, "Cannot have tag bogus in obsData"),
}


def golden(path):
    return read_output(GOLDEN_DIR / golden_output_name(
        "xmltompc80col/" + path.relative_to(INPUT_DIR).as_posix())).decode("utf-8")


def document(tag, fields, more=""):
    record = "".join("<{0}>{1}</{0}>".format(k, v) for k, v in fields.items())
    return ades.read('<ades version="2022"><obsBlock><obsContext><submitter><name>A. Person</name>'
                     "<institution>Somewhere</institution></submitter></obsContext><obsData>\n"
                     "<{0}>{1}</{0}></obsData></obsBlock>{2}</ades>".format(tag, record, more))


# ----------------------------------------------------------------------
# the lines that xmltompc80col writes


@pytest.mark.parametrize("path", [p for p in READABLE if p.suffix == ".xml"], ids=name_of)
def test_to_obs80(path):
    doc = ades.read(path)
    if path.name in REFUSALS:
        with pytest.raises(ades.AdesError) as excinfo:
            doc.to_obs80()
        line, message = REFUSALS[path.name]
        assert excinfo.value.line == line and message in excinfo.value.message
        return
    text = doc.to_obs80()
    assert text == golden(path)
    lines = [line for record in doc.records() for line in record.obs80_lines()]
    assert lines == [line for line in text.splitlines() if not line.startswith(HEADER_KEYS)]
    assert lines == doc.to_obs80(header=False).splitlines()


def test_low_precision():
    doc = document("optical", OPTICAL)
    (line,) = doc.to_obs80(header=False).splitlines()
    (low,) = doc.to_obs80(header=False, low_precision=True).splitlines()
    assert line[15:56] == "2024 01 02.12784308 13 49.629-12 20 44.44"
    assert low[15:56] == "2024 01 02.12784 08 13 49.63 -12 20 44.4 "
    (record,) = doc.records()
    assert record.obs80_lines(low_precision=True) == [low]


@pytest.mark.parametrize("tag, fields, count", [
    ("optical", OPTICAL, 1), ("optical", ROVER, 2), ("radar", RADAR, 2)])
def test_lines_from_a_dict(tag, fields, count, monkeypatch):
    lines = (obs80writer.radarLines if tag == "radar" else obs80writer.opticalLines)(fields)
    assert [len(line) for line in lines] == [80] * count
    doc = document(tag, fields)
    assert doc.to_obs80().splitlines() == ["CON A. Person, Somewhere"] + lines
    # the functions that print
    monkeypatch.setattr(xmltompc80col, "encodedout", io.StringIO(), raising=False)
    (xmltompc80col.printRadarLine if tag == "radar" else xmltompc80col.printOpticalLine)(fields)
    assert xmltompc80col.encodedout.getvalue().splitlines() == lines


def test_low_precision_from_a_dict():
    assert obs80writer.opticalLines(OPTICAL, low_precision=True) == document(
        "optical", OPTICAL).to_obs80(header=False, low_precision=True).splitlines()


# ----------------------------------------------------------------------
# where to_obs80() differs from xmltompc80col


@pytest.mark.parametrize("change, message", [
    ({"mode": "XYZ"}, "obs80 has no code for 'XYZ'"),
    ({"astCat": ""}, "<optical> has no astCat, which obs80 needs"),
])
def test_refusals(change, message):
    doc = document("optical", {**OPTICAL, **change})
    for write in (doc.to_obs80, next(doc.records()).obs80_lines):
        with pytest.raises(ades.AdesError) as excinfo:
            write()
        assert str(excinfo.value) == "line 2: cannot write obs80: " + message


def test_a_value_with_a_comment_is_read_whole():
    commented = document("optical", {**OPTICAL, "ra": "123.45<!-- note -->6789"})
    assert commented.to_obs80() == document("optical", OPTICAL).to_obs80()


def test_records_are_written_once():
    """xmltompc80col writes them again after an obsBlock with no records"""
    empty = "<obsBlock><obsContext/></obsBlock>"
    assert document("optical", OPTICAL, empty).to_obs80() == document("optical", OPTICAL).to_obs80()


def test_parallel_writing():
    paths = [INPUT_DIR / name for name in ("obs_v2022.xml", "319.xml", "obs.xml",
                                           "trksub_sub.xml", "band_conversions.xml")]
    with ThreadPoolExecutor(8) as pool:
        assert list(pool.map(lambda path: ades.read(path).to_obs80(), paths * 20)) == [
            golden(path) for path in paths] * 20
