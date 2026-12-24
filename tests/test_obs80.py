"""obs80 in memory: doc.to_obs80(), record.obs80_lines(), obs80writer"""

import pathlib
from concurrent.futures import ThreadPoolExecutor

import pytest

import ades
from ades import obs80writer, xmltompc80col
from golden_cases import GOLDEN_DIR, golden_output_name, read_output
from script_runner import run_script

TESTS_DIR = pathlib.Path(__file__).resolve().parent
INPUT_DIR = TESTS_DIR / "input"
BAD_DIR = INPUT_DIR / "bad"

HEADER_KEYS = ("COD ", "CON ", "OBS ", "MEA ", "TEL ", "COM ")

# What to_obs80() refuses, with the line of the record.  xmltompc80col fails
# on all of these except standaloneResidual.xml.  For that file it reports
# the residuals on standard output and leaves them out.
OBS80_REFUSALS = {
    "obs_ITF_trksub.xml": (42, "invalid trkSub /022KW"),
    "standaloneResidual.xml": (3, "obs80 has no format for <opticalResidual> records"),
    "trksub_9chars.xml": (45, "invalid trkSub gf00360dc"),
    "obs_multiple_errors.xml": (42, "illegal decRaToSexRa input '999.589699'"),
    "unknown_record.xml": (42, "Cannot have tag bogus in obsData"),
}
UNREADABLE = {"doctype.xml", "empty.xml"}
XML_INPUTS = [p for p in sorted(INPUT_DIR.glob("*.xml")) + sorted(BAD_DIR.glob("*.xml"))
              if p.name not in UNREADABLE]


def _golden(path):
    """xmltompc80col's output for the input file path, as text"""
    path = pathlib.Path(path)
    if not path.is_absolute():
        path = INPUT_DIR / path
    case = "xmltompc80col/" + path.relative_to(INPUT_DIR).as_posix()
    return read_output(GOLDEN_DIR / golden_output_name(case)).decode("utf-8")


def _optical(**extra):
    fields = {"permID": "433", "mode": "CCD", "stn": "568", "obsTime": "2024-01-02T03:04:05.6Z",
              "ra": "123.456789", "dec": "-12.345678", "astCat": "Gaia2", "mag": "15.2",
              "band": "G"}
    fields.update(extra)
    return fields


def _radar(**extra):
    fields = {"permID": "101955", "obsTime": "2024-01-02T03:04:05Z", "trx": "253",
              "rcv": "251", "delay": "245.123456789", "rmsDelay": "1.0",
              "doppler": "-12345.6789", "rmsDoppler": "0.1", "frq": "8560.0",
              "com": "1", "ref": "MPC 12345"}
    fields.update(extra)
    return fields


def _document(records_xml):
    return ades.read(
        "<ades version=\"2022\"><obsBlock><obsContext><observatory><mpcCode>568</mpcCode>"
        "</observatory><submitter><name>A. Person</name><institution>Somewhere</institution>"
        "</submitter></obsContext><obsData>" + records_xml + "</obsData></obsBlock></ades>")


def _record_xml(tag, fields):
    return "<{0}>{1}</{0}>".format(
        tag, "".join("<{0}>{1}</{0}>".format(k, v) for k, v in fields.items()))


# ----------------------------------------------------------------------
# to_obs80() writes what xmltompc80col writes


@pytest.mark.parametrize("path", XML_INPUTS, ids=lambda p: p.name)
def test_to_obs80_matches_xmltompc80col(path):
    doc = ades.read(path)
    if path.name in OBS80_REFUSALS:
        line, message = OBS80_REFUSALS[path.name]
        with pytest.raises(ades.AdesError) as e:
            doc.to_obs80()
        assert e.value.line == line and message in e.value.message
        return
    assert doc.to_obs80() == _golden(path)


@pytest.mark.parametrize("path", XML_INPUTS, ids=lambda p: p.name)
def test_record_lines_are_the_documents_lines(path):
    """record.obs80_lines(), in order, are to_obs80() without the header lines"""
    doc = ades.read(path)
    if path.name in OBS80_REFUSALS:
        return
    lines = [line for record in doc.records() for line in record.obs80_lines()]
    assert lines == [line for line in doc.to_obs80().splitlines()
                     if not line.startswith(HEADER_KEYS)]
    assert doc.to_obs80(header=False).splitlines() == lines


def test_header_lines():
    doc = _document(_record_xml("optical", _optical()))
    lines = doc.to_obs80().splitlines()
    assert lines[:2] == ["COD 568", "CON A. Person, Somewhere"]
    assert len(lines) == 3 and len(lines[2]) == 80


def test_low_precision():
    doc = _document(_record_xml("optical", _optical()))
    (line,) = doc.to_obs80(header=False).splitlines()
    (low,) = doc.to_obs80(header=False, low_precision=True).splitlines()
    assert line[15:32] == "2024 01 02.127843"
    assert low[15:32] == "2024 01 02.12784 "
    assert line[32:56] == "08 13 49.629-12 20 44.44"
    assert low[32:56] == "08 13 49.63 -12 20 44.4 "
    (record,) = doc.records()
    assert record.obs80_lines(low_precision=True) == [low]


def test_refusals_name_the_record():
    doc = _document(_record_xml("optical", _optical()) + _record_xml("optical", _optical(mode="XYZ")))
    with pytest.raises(ades.AdesError, match="obs80 has no code for: 'XYZ'"):
        doc.to_obs80()
    missing = _optical()
    del missing["astCat"]
    doc = _document(_record_xml("optical", missing))
    with pytest.raises(ades.AdesError, match="<optical> has no astCat, which obs80 needs") as e:
        doc.to_obs80()
    assert e.value.line == 1
    (record,) = doc.records()
    with pytest.raises(ades.AdesError, match="<optical> has no astCat"):
        record.obs80_lines()


def test_offset_records_are_refused():
    doc = ades.read(INPUT_DIR / "standaloneResidual.xml")
    with pytest.raises(ades.AdesError, match="no format for <opticalResidual>"):
        doc.to_obs80()


def test_comments_are_skipped():
    """xmltompc80col reads the text before a comment; to_obs80() reads the value whole"""
    doc = _document(_record_xml("optical", _optical(ra="123.45<!-- note -->6789")))
    expected = _document(_record_xml("optical", _optical())).to_obs80()
    assert doc.to_obs80() == expected


def test_records_are_written_once():
    """xmltompc80col writes a block's records again after a block with no records"""
    xml = ("<ades version=\"2022\"><obsBlock><obsData>" + _record_xml("optical", _optical())
           + "</obsData></obsBlock><obsBlock><obsContext><observatory><mpcCode>568</mpcCode>"
           "</observatory></obsContext></obsBlock></ades>")
    lines = ades.read(xml).to_obs80().splitlines()
    assert len(lines) == 2 and lines[1] == "COD 568"


def test_concurrent_writing():
    names = ["obs_v2022.xml", "319.xml", "obs.xml", "trksub_sub.xml", "band_conversions.xml"]
    expected = {name: _golden(name) for name in names}

    def write(n):
        name = names[n % len(names)]
        return name, ades.read(INPUT_DIR / name).to_obs80()

    with ThreadPoolExecutor(8) as pool:
        for name, text in pool.map(write, range(100)):
            assert text == expected[name]


def test_xmltompc80col_is_no_longer_serialized():
    assert not hasattr(xmltompc80col.xmltompc80col, "__wrapped__")
    assert "dataDicts" not in vars(xmltompc80col)


# ----------------------------------------------------------------------
# opticalLines() and radarLines(), for fields held in a dict


def test_optical_lines_from_a_dict():
    doc = _document(_record_xml("optical", _optical()))
    assert obs80writer.opticalLines(_optical()) == doc.to_obs80(header=False).splitlines()
    low = obs80writer.opticalLines(_optical(), obs80writer.LOW_PREC_TIME,
                                   obs80writer.LOW_PREC_RA, obs80writer.LOW_PREC_DEC)
    assert low == doc.to_obs80(header=False, low_precision=True).splitlines()


def test_print_functions_still_print(tmp_path, monkeypatch):
    """xmltompc80col.printOpticalLine and printRadarLine print what the line functions return"""
    out = tmp_path / "out"
    with open(out, "w") as f:
        monkeypatch.setattr(xmltompc80col, "encodedout", f, raising=False)
        xmltompc80col.printOpticalLine(_optical())
        xmltompc80col.printRadarLine(_radar())
    assert out.read_text().splitlines() == obs80writer.opticalLines(_optical()) + obs80writer.radarLines(_radar())


# ----------------------------------------------------------------------
# radar: the reference is packed (xmltompc80col wrote it as given)


def test_radar_lines():
    lines = obs80writer.radarLines(_radar())
    assert len(lines) == 2
    for line, kind in zip(lines, "Rr"):
        assert len(line) == 80
        assert line[14] == kind
        assert line[68:72] == "253 "
        assert line[72:77] == "12345"  # "MPC 12345", packed
        assert line[77:80] == "251"
    assert lines[1][32] == "C"  # com 1: the centre of mass
    assert obs80writer.radarLines(_radar(com="0"))[1][32] == "S"


def test_radar_in_a_document_and_the_command(tmp_path):
    doc = _document(_record_xml("radar", _radar()))
    assert doc.to_obs80(header=False).splitlines() == obs80writer.radarLines(_radar())
    xml = tmp_path / "radar.xml"
    xml.write_text(doc.to_xml(), encoding="utf-8")
    obs = tmp_path / "radar.obs"
    run_script("xmltompc80col.py", xml, obs, check=True)
    assert obs.read_text(encoding="utf-8") == doc.to_obs80()


def test_radar_com_must_be_0_or_1():
    with pytest.raises(RuntimeError, match="invalid com '2'"):
        obs80writer.radarLines(_radar(com="2"))


# ----------------------------------------------------------------------
# roving observers: the altitude is whole metres in 5 columns


def _rover(pos3):
    return _optical(sys="WGS84", ctr="399", pos1="-110.123456", pos2="31.987654", pos3=pos3)


@pytest.mark.parametrize("pos3, columns", [
    ("2100", " 2100"), ("2100.4", " 2100"), ("2100.5", " 2101"), ("-12", "  -12"),
    ("99999", "99999"), ("0.2", "    0"),
])
def test_rover_altitude(pos3, columns):
    first, second = obs80writer.opticalLines(_rover(pos3))
    assert first[14] == "V" and second[14] == "v"
    assert len(second) == 80
    assert second[56:61] == columns


@pytest.mark.parametrize("pos3", ["100000", "-10000", "high", "nan"])
def test_rover_altitude_that_does_not_fit(pos3):
    with pytest.raises(RuntimeError, match="pos3"):
        obs80writer.opticalLines(_rover(pos3))
