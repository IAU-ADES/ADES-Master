"""xmltompc80col puts radar and roving observer records in the right columns.
No file in tests/input has such records."""

import pytest

from script_runner import run_script

RADAR = {"permID": "101955", "obsTime": "2024-01-02T03:04:05Z", "trx": "253", "rcv": "251",
         "delay": "245.123456789", "rmsDelay": "1.0", "doppler": "-12345.6789",
         "rmsDoppler": "0.1", "frq": "8560.0", "com": "1", "ref": "MPC 12345"}
ROVER = {"permID": "433", "mode": "CCD", "stn": "247", "sys": "WGS84", "ctr": "399",
         "pos1": "-110.123456", "pos2": "31.987654", "pos3": "2100",
         "obsTime": "2024-01-02T03:04:05.6Z", "ra": "123.456789", "dec": "-12.345678",
         "astCat": "Gaia2", "mag": "15.2", "band": "G"}


def _convert(tmp_path, tag, fields):
    """Convert a document with one record.  Returns (output lines, stderr)"""
    record = "".join("<{0}>{1}</{0}>".format(k, v) for k, v in fields.items())
    xml, obs = tmp_path / "in.xml", tmp_path / "out.obs"
    xml.write_text('<ades version="2022"><obsBlock><obsData><{0}>{1}</{0}></obsData></obsBlock>'
                   "</ades>".format(tag, record), encoding="utf-8")
    result = run_script("xmltompc80col.py", xml, obs, capture_output=True, text=True)
    assert (result.returncode == 0) == (not result.stderr)
    return obs.read_text(encoding="utf-8").splitlines(), result.stderr


@pytest.mark.parametrize("com, column", [("0", "S"), ("1", "C")])
def test_radar_columns(com, column, tmp_path):
    """ref is packed.  Before, it moved rcv out of columns 78-80"""
    lines, _ = _convert(tmp_path, "radar", dict(RADAR, com=com))
    assert [(len(line), line[14], line[68:]) for line in lines] == [
        (80, "R", "253 12345251"), (80, "r", "253 12345251")]
    assert lines[1][32] == column


def test_radar_com_must_be_0_or_1(tmp_path):
    _, stderr = _convert(tmp_path, "radar", dict(RADAR, com="2"))
    assert "invalid com '2' for obs80: must be 0 or 1" in stderr


@pytest.mark.parametrize("pos3, columns", [
    ("2100", " 2100"), ("2100.4", " 2100"), ("2100.5", " 2101"), ("-12", "  -12"),
    ("99999", "99999"), ("0.2", "    0"),
])
def test_rover_altitude(pos3, columns, tmp_path):
    """Before, a fraction of a metre moved the rest of the line"""
    (first, second), _ = _convert(tmp_path, "optical", dict(ROVER, pos3=pos3))
    assert first[14] == "V" and second[14] == "v"
    assert len(second) == 80 and second[56:61] == columns


@pytest.mark.parametrize("pos3", ["100000", "-10000", "high", "nan"])
def test_rover_altitude_that_does_not_fit(pos3, tmp_path):
    _, stderr = _convert(tmp_path, "optical", dict(ROVER, pos3=pos3))
    assert "RuntimeError: pos3 '{}' is not an altitude".format(pos3) in stderr
