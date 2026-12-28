"""Write ADES records as MPC 80-column (obs80) lines.

This is the code of xmltompc80col.  It keeps its state in an Obs80Writer,
not in module globals, so several threads can use it at the same time.

opticalLines(fields) and radarLines(fields) make the lines of one record
from a dict of its fields.  obs80 has no column for many ADES fields, so
the lines leave these out.
"""

from __future__ import annotations

import decimal
from typing import Iterator, List, Mapping

from ades import packUtil, sexVals
from ades._treewriter import TreeWriter
from ades.adesutility import applyPaddingAndJustification

__all__ = ["Obs80Writer", "opticalLines", "radarLines", "bandconv"]

# The precision of the time, ra and dec, for a record that has no precTime,
# precRA or precDec: the default, and with --lowPrec
PRECISION = ("1", "0.001", "0.01")
LOW_PRECISION = ("10", "0.01", "0.1")

# This set of band-conversion maps captures the subset of bands that need special
# handling when creating an obs80 string. By default, single-character ADES bands
# are passed through unmodified, and multi-character ADES bands are mapped to
# the second character (e.g., `Sg` => `g`). Currently, all of the exceptions in
# this table are two-character bands where we use the first character instead of
# the second, but this table can be used to define any mapping that needs to take
# precedence over the default logic.
bandconv = {
    "Vj": "V",
    "VR": "V",
    "Rc": "R",
    "Rj": "R",
    "Ic": "I",
    "Bj": "B",
    "Uj": "U",
    "Gb": "G",
    "Gr": "G",
}

# ADES sys: (code of the first line, code of the second line, its units)
_SYS_CODES = {"WGS84": ("V", "v", "1 "), "ICRF_AU": ("S", "s", "2 "), "ICRF_KM": ("S", "s", "1 ")}


def opticalLines(fields: Mapping[str, str], low_precision: bool = False) -> List[str]:
    """The obs80 lines of an optical or occultation record, from its fields.

    It returns two lines for a roving observer or a satellite, and one line
    for any other record.  low_precision=True is xmltompc80col --lowPrec.
    Raises RuntimeError for a value that obs80 cannot hold, and KeyError
    for a missing field that obs80 needs.
    """
    return list(_opticalLines(fields, LOW_PRECISION if low_precision else PRECISION))


def radarLines(fields: Mapping[str, str]) -> List[str]:
    """The two obs80 lines of a radar record, from its fields.  It raises
    the same errors as opticalLines()."""
    return list(_radarLines(fields))


def _altitude(pos3):
    """A WGS84 altitude in whole metres, in the 5 columns that obs80 has for it"""
    try:
        metres = int(decimal.Decimal(pos3).quantize(1, decimal.ROUND_HALF_UP))
    except (decimal.InvalidOperation, ValueError):
        metres = None
    if metres is None or len(str(metres)) > 5:
        raise RuntimeError("pos3 {!r} is not an altitude that fits the 5 columns of an obs80 "
                           "roving observer line".format(pos3))
    return "{:>5d}".format(metres)


def _point(text, width, column):
    """text in width columns, with its decimal point in column"""
    return applyPaddingAndJustification(text, width, "D", column)[0]


def _packedID(item):
    return packUtil.packTupleID(tuple(item.get(name) for name in ("permID", "provID", "trkSub")))


def _opticalLines(item, precision) -> Iterator[str]:
    if item.get("artSat") is not None:  # then ignore other designation info
        packedID = item["artSat"].rjust(12)
    else:
        packedID = _packedID(item)
    notes = item.get("notes", " ")[0]  # restrict to length of 1
    (precTime, precRA, precDec) = (
        float(item.get(name, default))
        for name, default in zip(("precTime", "precRA", "precDec"), precision))
    sexDate = sexVals.isoToSexDate(item["obsTime"], precTime)
    if item["stn"] == "275":
        (ra, dec) = (item["raStar"], item["decStar"])
    elif item["stn"] == "244":  # This has not been tested because at the moment we don't have any data
        (ra, dec) = (item["raStar"] + item["deltaRA"], item["decStar"] + item["deltaDec"])
    else:
        (ra, dec) = (item["ra"], item["dec"])
    position = sexVals.decRaToSexRa(ra, precRA) + sexVals.degDeclToSexDecl(dec, precDec)
    mag = _point(item.get("mag", ""), 5, 3)[0:5]  # restrict to length of 5

    # Map ADES to obs80 band specifiers. If the ADES band is listed in the
    # `bandconv` table, use that value. Otherwise, the default logic is: use
    # single-character ADES bands as-is; for multi-character bands, use the
    # second character.
    band = item.get("band", " ")
    band = bandconv.get(band) or (band[1] if len(band) > 1 else band)

    # map astCat to single-character packing
    astCat = item["astCat"]
    astCat = packUtil.rCatCodes[astCat] if astCat.strip() in packUtil.rCatCodes else " "
    end = packUtil.packRef(item.get("ref", " ")) + item["stn"]

    if item.get("prog"):  # This changes the meaning of the notes field
        notes = packUtil.unpackProgID(item["prog"])
    start = packedID + item.get("disc", " ") + notes

    if item.get("deprecated"):
        code = item["deprecated"]  # right now just X
    elif "pos1" in item:
        if item["sys"] not in _SYS_CODES:  # illegal for 80-column format
            raise RuntimeError("Illegal sys " + item["sys"] + " for MPC 80-Col")
        code = _SYS_CODES[item["sys"]][0]
    elif "subFrm" in item:
        code = "A"
    else:
        code = packUtil.reverseCodeDict[item["mode"]]
    yield start + code + sexDate + position + "         " + mag + band + astCat + end

    if "pos1" in item and item["sys"] in _SYS_CODES:  # a rover or satellite has a second line
        (_, code, units) = _SYS_CODES[item["sys"]]
        if item["sys"] == "WGS84":
            pos = (_point(item["pos1"], 11, 4)[0:11] + _point(item["pos2"], 11, 4)[0:11]
                   + _altitude(item["pos3"]) + " " * 10 + astCat)
        else:
            column = 3 if item["sys"] == "ICRF_AU" else 7
            pos = "".join(packUtil.unPackSigned(item[name], 11, column)[0:11] + " "
                          for name in ("pos1", "pos2", "pos3")) + "  "
        yield start + code + sexDate + units + pos + end


def _radarLines(item) -> Iterator[str]:
    start = _packedID(item) + item.get("disc", " ") + item.get("notes", " ")
    sexDate = sexVals.isoToSexDate(item["obsTime"], 1)  # precision fixed for radar
    packedref = packUtil.packRef(item.get("ref", " "))

    # each number is written without its '.'
    doppler = packUtil.unPackSigned(item.get("doppler", " " * 15), 16, 12)
    doppler = doppler[0:11] + doppler[12:]
    rmsDoppler = _point(item.get("rmsDoppler", " " * 15), 16, 12)
    rmsDoppler = rmsDoppler[0:11] + rmsDoppler[12:]
    # delay is in seconds in ADES. So decimal (to be dropped) is 6th character...
    delay = _point(item.get("delay", " " * 15), 16, 6)
    delay = delay[0:5] + delay[6:]
    rmsDelay = _point(item.get("rmsDelay", " " * 14), 15, 11)
    rmsDelay = rmsDelay[0:10] + rmsDelay[11:]
    frq = _point(item.get("frq", " " * 7), 7, 6)
    frq = frq[0:5] + frq[6:]

    com = item.get("com", "0")  # no good default
    if com not in ("0", "1"):
        raise RuntimeError("invalid com {!r} for obs80: must be 0 or 1".format(com))
    end = item["trx"] + " " + packedref + item["rcv"]
    yield start + "R" + sexDate + delay + doppler + frq + end
    yield start + "r" + sexDate + "SC"[int(com)] + rmsDelay + rmsDoppler + "      " + end


# The obsContext sections that obs80 has: the start of the line, and the
# fields it holds.  The first three have a line for each field.
_LINE_PER_FIELD = {"comment": ("COM ", ("line",)), "observatory": ("COD ", ("mpcCode",)),
                   "telescope": ("TEL ", ("name",))}
_ONE_LINE = {"submitter": ("CON ", ("name", "institution")), "observers": ("OBS ", ("name",)),
             "measurers": ("MEA ", ("name",))}


class Obs80Writer(TreeWriter):
    """Obs80Writer writes ADES XML trees as obs80, one line at a time.

    header=False is xmltompc80col --noHeader, and low_precision=True is
    --lowPrec.  strict=False works as xmltompc80col.  strict=True, for
    AdesDocument.to_obs80(), writes the same lines, but it raises
    RuntimeError for every record that obs80 cannot hold, and writes the
    records of an obsBlock only once.
    """

    def __init__(self, strict: bool = False, header: bool = True, low_precision: bool = False):
        super().__init__(strict)
        self.header = header
        self.precision = LOW_PRECISION if low_precision else PRECISION

    def writeRecord(self, element, emit) -> None:
        """Write the lines of one record"""
        self.emit = emit
        self.processDataElement(True, element)
        self.printDataDicts()

    def processDataElement(self, first, element):
        if first:
            self.dataDicts = []
        self.dataDicts.append((element, self._fields(element)))

    def printDataDicts(self):
        for (self.element, fields) in self.dataDicts:
            tag = self.element.tag
            if tag in ("optical", "occultation"):  # may be rover or converted offset or occultation
                lines = _opticalLines(fields, self.precision)
            elif tag == "radar":
                lines = _radarLines(fields)
            elif self.strict:
                raise RuntimeError("obs80 has no format for <{}> records".format(tag))
            else:
                print("Error: can't process " + tag + " elements in mpc80")
                continue
            for line in self._checked(lines, fields) if self.strict else lines:
                self.emit(line)
        if self.strict:
            self.dataDicts = []

    def _checked(self, lines, fields) -> List[str]:
        """All the lines, or a RuntimeError that explains why there are none"""
        try:
            return list(lines)
        except KeyError as e:
            if e.args[0] in fields.values():
                raise RuntimeError("obs80 has no code for {!r}".format(e.args[0])) from e
            raise RuntimeError("<{}> has no {}, which obs80 needs".format(
                self.element.tag, e.args[0])) from e
        except (ValueError, IndexError, TypeError) as e:
            raise RuntimeError("a value obs80 cannot hold: {}".format(e)) from e

    def processObsContext(self, element):
        if not self.header:
            return
        for section in self._children(element):
            start, names = {**_LINE_PER_FIELD, **_ONE_LINE}.get(section.tag, ("", ()))
            values = [text for (tag, text) in map(self._tagText, self._children(section))
                      if tag in names]
            if section.tag in _ONE_LINE:
                values = [", ".join(values)]
            for value in values:
                self.emit(start + value)
