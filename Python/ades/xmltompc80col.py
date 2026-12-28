#!/usr/bin/env python3

from ades import adesutility
from ades import convertutility
from ades import packUtil, sexVals  # noqa: F401  (code outside may import them from here)
from ades.obs80writer import Obs80Writer, _opticalLines, _radarLines, bandconv  # noqa: F401


def xmltompc80col(xmlfile, mpcencdoing="utf-8", mpcfile=None):
    """xmltompc80col(xmlfile, mpcencdoing="utf-8", mpcfile=None)

    Converts the ADES XML file xmlfile to MPC 80-column format, in mpcfile.
    If mpcfile is None, it writes to the open file encodedout, a module
    variable that the caller must set first, as before mpcfile existed.
    """
    if mpcfile is None:
        _convert(xmlfile, encodedout)
    else:
        with open(mpcfile, "w", encoding=mpcencdoing) as out:
            _convert(xmlfile, out)


def _convert(xmlfile, out):
    root = adesutility.readXML(xmlfile).getroot()
    _newWriter().write(root, lambda line: print(line, file=out))


def _newWriter():
    """An Obs80Writer with the settings of this module, which main() changes"""
    writer = Obs80Writer(header=not noHeader)
    writer.precision = (defaultPrecTime, defaultPrecRA, defaultPrecDec)
    return writer


# Backward compatibility: do not remove.
#
# These functions did the conversion before Obs80Writer.  Code outside this
# package may still use them, so they stay as wrappers.  They print to
# encodedout, and share one Obs80Writer.  Do not call them from two threads
# at the same time.  New code should use xmltompc80col(), AdesDocument.to_obs80(),
# or opticalLines() and radarLines() of ades.obs80writer.
_legacyWriter = None


def _writer():
    global _legacyWriter
    settings = _newWriter()
    if _legacyWriter is None:
        _legacyWriter = settings
    _legacyWriter.header, _legacyWriter.precision = settings.header, settings.precision
    _legacyWriter.emit = lambda line: print(line, file=encodedout)
    return _legacyWriter


def setFromElementDictList(element, allowedElementDict):
    """makes a set from the allowedElementDict list for element"""
    return set(allowedElementDict[element])


def hasKeyOrVal(d, key, val):
    """regularize missing keys for xml
    Inputs:
       d: a dictionary
       key: a key
       val: if key is not present
    Output:
       either d[key] or val if key not in d
    Errors:  RuntimeError if types are wrong
    """
    if key in d:
        return d[key]
    else:
        return val


def printOpticalLine(item):
    """prints the obs80 lines of an optical record, from a dictionary of its fields"""
    for line in _opticalLines(item, (defaultPrecTime, defaultPrecRA, defaultPrecDec)):
        print(line, file=encodedout)


def printRadarLine(item):
    """prints the obs80 lines of a radar record, from a dictionary of its fields"""
    for line in _radarLines(item):
        print(line, file=encodedout)


def processAdesElement(element, allowedObsDataSet, allowedAdesSet, allowedObsBlockSet):
    _writer().processAdesElement(element)


def processObsBlock(element, allowedObsBlockSet, allowedObsDataSet):
    _writer().processObsBlock(element)


def processObsContext(element):
    writer = _writer()
    writer.header = True  # as before: only processObsBlock() looks at noHeader
    writer.processObsContext(element)


def processDataElement(first, element):
    _writer().processDataElement(first, element)


def printDataDicts():
    _writer().printDataDicts()


noHeader = False
# Set obs80 precision constants
defaultPrecTime = "1"
defaultPrecRA = "0.001"
defaultPrecDec = "0.01"


def main():
    # Input arguments
    # construct argument parser for a conversion tool
    parser = convertutility.conversion_parser(
        description="Convert ADES XML to MPC obs80 format.",
        input_help="XML file name",
        output_help="obs80 file name",
    )
    parser.add_argument(
        "--lowPrec",
        action="store_true",
        help="Export Time, RA, and DEC in lower precision.",
    )
    parser.add_argument(
        "--noHeader",
        action="store_true",
        help="Do not export ADES obsContext information to obs80 header.",
    )
    args = parser.parse_args()

    global noHeader
    noHeader = args.noHeader

    if args.lowPrec:
        global defaultPrecTime
        defaultPrecTime = "10"
        global defaultPrecRA
        defaultPrecRA = "0.01"
        global defaultPrecDec
        defaultPrecDec = "0.1"

    # create callable
    def call(i, o):
        xmltompc80col(i, args.output_encoding, mpcfile=o)

    # call function with filename arguments
    convertutility.call_with_files(call, args)


# --- Start executable code -----------------------------
if __name__ == "__main__":
    main()
