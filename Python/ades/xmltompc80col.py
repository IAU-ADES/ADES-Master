#!/usr/bin/env python3
#
# __future__ imports for Python 3 compliance in Python 2
#
from __future__ import absolute_import, division, print_function
from __future__ import unicode_literals

#
# end of __future__ imports
#

from ades import adesutility
from ades import convertutility
from ades import obs80writer
from ades.obs80writer import Obs80Writer, bandconv  # noqa: F401  (bandconv was defined here)
from ades import packUtil, sexVals  # noqa: F401  (not used here: kept for code that imports them from this module)

# The code is in ades/obs80writer.py.  It keeps its state in an
# Obs80Writer, so several threads can run conversions at the same time.
# This module keeps the interface of xmltompc80col.


def hasKeyOrVal(d, key, val):
    """regularize missing keys for xml
    Inputs:
       d: a dictionary
       key: a key
       val: if key is not present
    Output:
       either d[key] or val if key not in d
    """
    if key in d:
        return d[key]
    else:
        return val


def printOpticalLine(item):
    """printOpticalLine decodes and prints an optical element
    Input:
       item:  a dictionary of optical sub-elements
    Output: None
    Side Effects:  prints mpc 80-column line on encodedout

    obs80writer.opticalLines(item) returns the lines instead.
    """
    for line in obs80writer._opticalLines(item, defaultPrecTime, defaultPrecRA, defaultPrecDec):
        print(line, file=encodedout)


def printRadarLine(item):
    """printRadarLine decodes and prints a radar element
    Input:
       item:  a dictionary of radar sub-elements
    Output: None
    Side Effects:  prints mpc 80-column line on encodedout

    obs80writer.radarLines(item) returns the lines instead.
    """
    for line in obs80writer._radarLines(item):
        print(line, file=encodedout)


# Backward compatibility: do not remove.
#
# Before Obs80Writer, the functions below did the conversion.  They
# printed to the module variable encodedout and kept their state in the
# module.  Code outside this package may still call them, so we keep them
# as thin wrappers around one shared Obs80Writer.  As before, they read
# noHeader and the default precisions each time they are called.  As
# before, two threads must not call them at the same time.  New code
# should use xmltompc80col(), Obs80Writer or AdesDocument.to_obs80().
# tests/test_legacy_names.py checks that they print what xmltompc80col()
# writes.
_legacyWriter = None


def _writer():
    global _legacyWriter
    if _legacyWriter is None:
        _legacyWriter = Obs80Writer()
    _legacyWriter.header = not noHeader
    _legacyWriter.precs = (defaultPrecTime, defaultPrecRA, defaultPrecDec)
    _legacyWriter.emit = lambda line: print(line, file=encodedout)
    return _legacyWriter


def setFromElementDictList(element, allowedElementDict):
    """makes a set from the allowedElementDict list for element"""
    return set(allowedElementDict[element])


def processAdesElement(element, allowedObsDataSet, allowedAdesSet, allowedObsBlockSet):
    writer = _writer()
    writer.allowedObsDataSet = set(allowedObsDataSet)
    writer.allowedAdesSet = set(allowedAdesSet)
    writer.allowedObsBlockSet = set(allowedObsBlockSet)
    writer.processAdesElement(element)


def processObsBlock(element, allowedObsBlockSet, allowedObsDataSet):
    writer = _writer()
    writer.allowedObsBlockSet = set(allowedObsBlockSet)
    writer.allowedObsDataSet = set(allowedObsDataSet)
    writer.processObsBlock(element)


def processDataElement(first, element):
    _writer().processDataElement(first, element)


def printDataDicts():
    _writer().printDataDicts()


def processObsContext(element):
    """prints obsContext in MPC 80-col format on encodedout"""
    _writer().processObsContext(element)


# ----------------------------------------------------------------------
# Main routine
def xmltompc80col(xmlfile, mpcencdoing="utf-8", mpcfile=None):
    """xmltompc80col(xmlfile, mpcencdoing="utf-8", mpcfile=None)

    Converts the ADES XML file xmlfile to MPC 80-column format.  It writes
    the result to mpcfile, in the encoding mpcencdoing.

    If mpcfile is None, it writes to encodedout, an open file in the module.
    The caller must set encodedout first.  main() used it in this way
    before mpcfile existed.

    It reads the module's noHeader, defaultPrecTime, defaultPrecRA and
    defaultPrecDec each time it is called.  main() sets them from
    --noHeader and --lowPrec.
    """
    writer = Obs80Writer(header=not noHeader, precTime=defaultPrecTime,
                         precRA=defaultPrecRA, precDec=defaultPrecDec)
    if mpcfile is None:
        out = encodedout
        writer.write(adesutility.readXML(xmlfile).getroot(), lambda line: print(line, file=out))
        return
    with open(mpcfile, "w", encoding=mpcencdoing) as out:  # opened before the XML is read, as before
        writer.write(adesutility.readXML(xmlfile).getroot(), lambda line: print(line, file=out))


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
