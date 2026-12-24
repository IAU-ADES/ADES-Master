"""Write ADES records as MPC 80-column (obs80) lines.

This is the code of xmltompc80col.  It keeps its state in an Obs80Writer,
not in module globals, so several threads can run conversions at the same
time.  xmltompc80col.xmltompc80col(), AdesDocument.to_obs80() and
Record.obs80_lines() all use it.

    lines = []
    Obs80Writer().write(tree.getroot(), lines.append)

opticalLines(fields) and radarLines(fields) make the lines of one record
from a dict of its fields.  Use them when you have the fields but no ADES
document.  Each returns a list of one or two lines, without newlines.  A
radar record always has two lines.  An optical record from a roving
observer or a satellite has a second line with the observer's position.

obs80 holds only some of ADES, so the lines leave out the fields it has no
column for.  The errors are the same as in xmltompc80col.  A value that
obs80 cannot hold (such as a designation packUtil cannot pack) raises a
RuntimeError.  A record missing a field that obs80 needs raises another
error, such as KeyError.  Obs80Writer(strict=True), which
AdesDocument.to_obs80() uses, raises a RuntimeError for these too.  It also
raises one for a record type that obs80 has no format for (offset,
residuals).  xmltompc80col reports these on standard output and skips them
(see Obs80Writer).  When an error is raised, writer.element is the element
being written.
"""

from __future__ import annotations

import decimal
from typing import Callable, Dict, Iterator, List, Mapping, Optional

from ades import adesutility
from ades import packUtil
from ades import sexVals
from ades._xmltext import own_text
from ades.xmlutility import getElementTagText

__all__ = ["Obs80Writer", "opticalLines", "radarLines", "bandconv",
           "PREC_TIME", "PREC_RA", "PREC_DEC", "LOW_PREC_TIME", "LOW_PREC_RA", "LOW_PREC_DEC"]

# The precision of the time, ra and dec in an optical line, for a record
# that gives no precTime, precRA or precDec.  Each is a string: the size of
# one unit in the last digit written.  The first line has the defaults of
# xmltompc80col, the second the values for --lowPrec.
PREC_TIME, PREC_RA, PREC_DEC = "1", "0.001", "0.01"
LOW_PREC_TIME, LOW_PREC_RA, LOW_PREC_DEC = "10", "0.01", "0.1"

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


def _missing(record_type, fields, error: KeyError) -> str:
    """Explain a KeyError raised while making a record's lines: a field
    obs80 needs is missing, or a value (a mode, for example) has no obs80
    code"""
    key = error.args[0] if error.args else None
    if key in fields.values():
        return "a value obs80 has no code for: {!r}".format(key)
    return "<{}> has no {}, which obs80 needs".format(record_type, key)


def _get(d, key, val):
    return d[key] if key in d else val


def _altitude(pos3: str) -> str:
    """The 5 columns of a WGS84 altitude, in whole metres.

    ADES allows a fraction of a metre, but obs80 does not.  The obs80
    column has room for 5 characters.  xmltompc80col used to write the
    value as given, so the rest of the line moved out of its columns.
    """
    try:
        metres = decimal.Decimal(pos3.strip())
    except decimal.InvalidOperation:
        raise RuntimeError("invalid pos3 {!r} for an obs80 roving observer line".format(pos3)) from None
    if not metres.is_finite():
        raise RuntimeError("invalid pos3 {!r} for an obs80 roving observer line".format(pos3))
    text = str(int(metres.quantize(decimal.Decimal(1), rounding=decimal.ROUND_HALF_UP)))
    if len(text) > 5:
        raise RuntimeError("pos3 {} does not fit the 5 columns of an obs80 roving "
                           "observer line".format(pos3))
    return "{0:>5s}".format(text)


def _opticalLines(item, precTime, precRA, precDec) -> Iterator[str]:
    permID = _get(item, "permID", None)
    provID = _get(item, "provID", None)
    trkSub = _get(item, "trkSub", None)
    artSat = _get(item, "artSat", None)
    if artSat is not None:
        packedID = artSat.rjust(12, " ")  # If artSat is present then ignore other designation info
    else:
        packedID = packUtil.packTupleID((permID, provID, trkSub))
    disc = _get(item, "disc", " ")
    notes = _get(item, "notes", " ")
    notes = notes[0]  # restrict to length of 1
    precTime = float(_get(item, "precTime", precTime))
    precRa = float(_get(item, "precRA", precRA))
    precDec = float(_get(item, "precDec", precDec))
    sexDate = sexVals.isoToSexDate(item["obsTime"], precTime)
    if item["stn"] == "275":
        sexRa = sexVals.decRaToSexRa(item["raStar"], precRa)
        sexDecl = sexVals.degDeclToSexDecl(item["decStar"], precDec)
    elif item["stn"] == "244":  # This has not been tested because at the moment we don't have any data
        sexRa = sexVals.decRaToSexRa(item["raStar"] + item["deltaRA"], precRa)
        sexDecl = sexVals.degDeclToSexDecl(item["decStar"] + item["deltaDec"], precDec)
    else:
        sexRa = sexVals.decRaToSexRa(item["ra"], precRa)
        sexDecl = sexVals.degDeclToSexDecl(item["dec"], precDec)
    mag = adesutility.applyPaddingAndJustification(_get(item, "mag", ""), 5, "D", 3)[0]
    mag = mag[0:5]  # restrict to length of 5

    # Map ADES to obs80 band specifiers. If the ADES band is listed in the
    # `bandconv` table, use that value. Otherwise, the default logic is: use
    # single-character ADES bands as-is; for multi-character bands, use the
    # second character.
    band = _get(item, "band", " ")
    new_band = bandconv.get(band)
    if new_band:
        band = new_band
    elif len(band) > 1:
        band = band[1]

    # map astCat to single-character packing
    astCat = item["astCat"]
    if astCat.strip() not in packUtil.rCatCodes:
        astCat = " "
    else:
        astCat = packUtil.rCatCodes[item["astCat"]]
    packedref = packUtil.packRef(_get(item, "ref", " "))

    prog = _get(item, "prog", None)
    if prog:  # This changes the meaning of the notes field
        notes = packUtil.unpackProgID(prog)

    deprecated = _get(item, "deprecated", None)
    if deprecated:
        code = deprecated  # right now just X
    elif "pos1" in item:  # this is a rover or satellite so write second line
        if item["sys"] == "WGS84":
            code = "V"
        elif item["sys"] == "ICRF_AU":
            code = "S"
        elif item["sys"] == "ICRF_KM":
            code = "S"
        else:  # illegal for 80-column format
            raise RuntimeError("Illegal sys " + item["sys"] + " for MPC 80-Col")
    elif "subFrm" in item:
        code = "A"
    else:
        code = packUtil.reverseCodeDict[item["mode"]]

    yield (packedID + disc + notes + code + sexDate + sexRa + sexDecl
           + "         " + mag + band + astCat + packedref + item["stn"])

    if "pos1" in item:  # this is a rover or satellite so write second line
        if item["sys"] == "WGS84":
            pos1 = adesutility.applyPaddingAndJustification(item["pos1"], 11, "D", 4)[0]
            pos2 = adesutility.applyPaddingAndJustification(item["pos2"], 11, "D", 4)[0]
            pos3 = _altitude(item["pos3"]) + " "
            yield (packedID + disc + notes + "v" + sexDate + "1 " + pos1[0:11] + pos2[0:11]
                   + pos3 + "         " + astCat + packedref + item["stn"])
        elif item["sys"] in ("ICRF_AU", "ICRF_KM"):
            (decimals, units) = (3, "2 ") if item["sys"] == "ICRF_AU" else (7, "1 ")
            pos = [packUtil.unPackSigned(item[p], 11, decimals)[0:11] for p in ("pos1", "pos2", "pos3")]
            yield (packedID + disc + notes + "s" + sexDate + units + pos[0] + " " + pos[1]
                   + " " + pos[2] + " " + "  " + packedref + item["stn"])


def _radarLines(item) -> Iterator[str]:
    permID = _get(item, "permID", None)
    provID = _get(item, "provID", None)
    trkSub = _get(item, "trkSub", None)
    packedID = packUtil.packTupleID((permID, provID, trkSub))
    disc = _get(item, "disc", " ")
    notes = _get(item, "notes", " ")
    precTime = 1  # fixed for radar
    sexDate = sexVals.isoToSexDate(item["obsTime"], precTime)
    packedref = packUtil.packRef(_get(item, "ref", " "))

    doppler = _get(item, "doppler", "               ")
    doppler = packUtil.unPackSigned(doppler, 16, 12)
    doppler = doppler[0:11] + doppler[12:]  # remove '.'

    rmsDoppler = _get(item, "rmsDoppler", "               ")
    rmsDoppler = adesutility.applyPaddingAndJustification(rmsDoppler, 16, "D", 12)[0]
    rmsDoppler = rmsDoppler[0:11] + rmsDoppler[12:]  # remove '.'

    delay = _get(item, "delay", "               ")
    # delay is in seconds in ADES. So decimal (to be dropped) is 6th character...
    delay = adesutility.applyPaddingAndJustification(delay, 16, "D", 6)[0]
    delay = delay[0:5] + delay[6:]  # remove '.'

    rmsDelay = _get(item, "rmsDelay", "              ")
    rmsDelay = adesutility.applyPaddingAndJustification(rmsDelay, 15, "D", 11)[0]
    rmsDelay = rmsDelay[0:10] + rmsDelay[11:]  # remove '.'

    frq = _get(item, "frq", "       ")
    frq = adesutility.applyPaddingAndJustification(frq, 7, "D", 6)[0]
    frq = frq[0:5] + frq[6:]  # remove '.'

    # what was observed: com 0 (the default) means the surface, 1 the centre of mass
    scval = _get(item, "com", "0")
    if scval not in ("0", "1"):
        raise RuntimeError("invalid com {!r} for obs80: must be 0 or 1".format(scval))
    sc = "S" if scval == "0" else "C"

    # ref is packed, as in an optical line.  xmltompc80col used to write
    # ref as given, so rcv moved out of its columns.
    yield (packedID + disc + notes + "R" + sexDate + delay + doppler + frq
           + item["trx"] + " " + packedref + item["rcv"])
    yield (packedID + disc + notes + "r" + sexDate + sc + rmsDelay + rmsDoppler
           + "      " + item["trx"] + " " + packedref + item["rcv"])


def opticalLines(fields: Mapping[str, str], precTime: str = PREC_TIME,
                 precRA: str = PREC_RA, precDec: str = PREC_DEC) -> List[str]:
    """The obs80 lines of an optical or occultation record.

    fields maps each ADES field name to its value, as in a document.
    Some fields are required, for example obsTime, ra, dec, stn and astCat.
    The others are optional.  precTime, precRA and precDec are used when
    fields does not give its own.  Pass LOW_PREC_TIME, LOW_PREC_RA and
    LOW_PREC_DEC to get the same as xmltompc80col --lowPrec.  Returns one
    line, or two for a roving observer (sys WGS84) or a satellite
    (ICRF_AU, ICRF_KM).

    Raises RuntimeError for a value obs80 cannot hold, and KeyError for a
    missing field obs80 needs.
    """
    return list(_opticalLines(fields, precTime, precRA, precDec))


def radarLines(fields: Mapping[str, str]) -> List[str]:
    """The two obs80 lines of a radar record.

    fields maps each ADES field name to its value, as in a document.
    Raises RuntimeError for a value obs80 cannot hold, and KeyError for a
    missing field obs80 needs.
    """
    return list(_radarLines(fields))


class Obs80Writer(object):
    """Obs80Writer writes ADES XML trees as obs80, one line at a time.

    header=False leaves out the COD, CON, OBS, MEA, TEL and COM lines made
    from each obsContext (xmltompc80col --noHeader).  precTime, precRA and
    precDec are the precisions for records that do not give their own.

    Strictness.  strict=False works like xmltompc80col, defects included.
    strict=True writes the same lines, with these differences:

    - It raises a RuntimeError for a record type that obs80 has no format
      for (offset, the residuals).  xmltompc80col reports these on
      standard output and leaves them out.
    - It raises a RuntimeError for a record missing a field obs80 needs,
      or for a value it cannot read.  xmltompc80col raises KeyError or
      ValueError.
    - It skips XML comments, which are not data.
    - It writes the records of an obsBlock once.  xmltompc80col writes
      them again after an obsBlock with no records.
    - It reads a value with a comment in it as a whole.  xmltompc80col
      reads only the text before the comment.
    """

    def __init__(self, strict: bool = False, header: bool = True,
                 precTime: str = PREC_TIME, precRA: str = PREC_RA, precDec: str = PREC_DEC):
        (allowedElementDict, _required, _psvFormat) = adesutility.getAdesTables()
        self.allowedObsDataSet = set(allowedElementDict["obsData"])
        self.allowedObsBlockSet = set(allowedElementDict["obsBlock"])
        self.allowedAdesSet = set(allowedElementDict["ades"])
        self.strict = strict
        self.header = header
        self.precs = (precTime, precRA, precDec)
        self.emit: Optional[Callable[[str], None]] = None  # called with each line, without its newline
        self.element = None  # the element being written
        self.dataDicts: List[tuple] = []  # (element name, fields, element) of each record not yet written

    def write(self, root, emit: Callable[[str], None]) -> None:
        """write(root, emit) writes the tree under the <ades> element root,
        calling emit with each line"""
        self.emit = emit
        self.processAdesElement(root)

    def _children(self, element):
        if self.strict:
            return [child for child in element if isinstance(child.tag, str)]
        return list(element)

    def _tagText(self, element):
        if self.strict:
            return (element.tag, own_text(element).strip())
        return getElementTagText(element)

    def processAdesElement(self, element):
        self.element = element
        if element.tag != "ades":
            raise RuntimeError("Root element must be ades for PSV conversion")

        self.dataDicts = []
        lastDataTagType = None  # the records are written when the next block starts
        first = True
        for child in self._children(element):
            tag = child.tag
            if tag not in self.allowedAdesSet:
                self.element = child
                raise RuntimeError("tag " + tag + " not allowed in ades")

            if tag == "obsBlock":
                self.printDataDicts()
                self.processObsBlock(child)  # do not print data dicts inside
                lastDataTagType = tag
            else:  # must be allowed non-obsBlock data element
                if tag != lastDataTagType:
                    self.printDataDicts()
                    lastDataTagType = tag
                    first = True
                self.processDataElement(first, child)
                first = False

        self.printDataDicts()  # push out the last one

    def processObsBlock(self, element):
        first = True
        obsDataType = None
        for child in self._children(element):
            tag = child.tag
            self.element = child
            if tag not in self.allowedObsBlockSet:
                raise RuntimeError("Cannot have tag " + tag + " in obsBlock")
            elif tag == "obsContext" and self.header:
                self.processObsContext(child)
            elif tag == "obsData":
                for grandchild in self._children(child):
                    tag = grandchild.tag
                    self.element = grandchild
                    if first:
                        obsDataType = tag
                        if tag not in self.allowedObsDataSet:
                            raise RuntimeError("Cannot have tag " + tag + " in obsData")
                    elif tag != obsDataType:
                        raise RuntimeError("Cannot mix tag " + tag + " with tag "
                                           + obsDataType + "in obsData")
                    self.processDataElement(first, grandchild)
                    first = False

    def processDataElement(self, first, element):
        subDict: Dict[str, str] = {}
        for child in self._children(element):
            (childtag, childtext) = self._tagText(child)
            if childtext:  # localUse, which has no text, is left out
                subDict[childtag] = childtext
        if first:
            self.dataDicts = []
        self.dataDicts.append((element.tag, subDict, element))

    def printDataDicts(self):
        for (eType, item, element) in self.dataDicts:
            self.element = element
            if eType in ("optical", "occultation"):  # may be rover or converted offset or occultation
                lines = _opticalLines(item, *self.precs)
            elif eType == "radar":
                lines = _radarLines(item)
            elif self.strict:
                raise RuntimeError("obs80 has no format for <{}> records".format(eType))
            else:
                print("Error: can't process " + eType + " elements in mpc80")
                continue
            if self.strict:
                lines = self._checked(lines)
            for line in lines:
                self.emit(line)
        if self.strict:
            self.dataDicts = []

    def _checked(self, lines):
        try:
            return list(lines)
        except KeyError as e:
            fields = [d for (_t, d, el) in self.dataDicts if el is self.element][0]
            raise RuntimeError(_missing(self.element.tag, fields, e)) from e
        except (ValueError, IndexError, TypeError) as e:
            raise RuntimeError("a value obs80 cannot hold: {}".format(e)) from e

    def processObsContext(self, element):
        """the obsContext's header lines.  This depends on the tag type and
        is fragile"""
        emit = self.emit
        for i in self._children(element):
            (tag, text) = self._tagText(i)
            if tag == "comment":
                for j in self._children(i):  # each line is a separate COM entry
                    (childtag, childtext) = self._tagText(j)
                    if childtag == "line":
                        emit("COM " + childtext)
            elif tag == "observatory":  # right now the mpcCode sub-element is the one that matters
                for j in self._children(i):  # look for mpcCode -- ignore <name> for now
                    (childtag, childtext) = self._tagText(j)
                    if childtag == "mpcCode":
                        emit("COD " + childtext)
            elif tag == "telescope":  # right now the name sub-element is the one that matters
                for j in self._children(i):  # The name element has the original text
                    (childtag, childtext) = self._tagText(j)
                    if childtag == "name":
                        emit("TEL " + childtext)
            elif tag in ("submitter", "observers", "measurers"):
                names = []
                for j in self._children(i):
                    (childtag, childtext) = self._tagText(j)
                    if childtag == "name" or (tag == "submitter" and childtag == "institution"):
                        names.append(childtext)
                emit({"submitter": "CON ", "observers": "OBS ", "measurers": "MEA "}[tag]
                     + ", ".join(names))
            # anything else is not in obs80, and is left out
