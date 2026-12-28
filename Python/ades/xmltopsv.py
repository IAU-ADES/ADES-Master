#!/usr/bin/env python3
from ades import convertutility
from ades import adesutility
from ades.psvwriter import PSVWriter
from ades.adesutility import applyPaddingAndJustification  # noqa: F401  (see below)


def xmltopsv(xmlfile, psvfile, psvencoding="UTF-8"):
   """ converts the XML file xmlfile to the PSV file psvfile, with ades.psvwriter """
   inputTree = adesutility.readXML(xmlfile)
   with open(psvfile, 'w', encoding=psvencoding) as out:
      PSVWriter().write(inputTree.getroot(), lambda line: print(line, file=out))


# Backward compatibility: do not remove.
#
# These functions did the conversion before PSVWriter.  Code outside this
# package may still use them, so they stay as wrappers around one shared
# PSVWriter.  They print to encodedout.  Do not call them from two threads
# at the same time.  New code should use xmltopsv() or AdesDocument.to_psv().
encodedout = None   # None is standard output
_legacyWriter = None

def _writer():
   global _legacyWriter
   if _legacyWriter is None:
      _legacyWriter = PSVWriter()
      _legacyWriter.emit = lambda line: print(line, file=encodedout)
   return _legacyWriter

def setFromElementDictList(element):
   """ makes a set from the allowedElementDict list for element """
   return set(adesutility.getAdesTables()[0][element])

def processAdesElement(element):
   _writer().processAdesElement(element)

def processObsBlock(element):
   _writer().processObsBlock(element)

def processObsContext(element):
   _writer().processObsContext(element)

def processDataElement(first, element):
   _writer().processDataElement(first, element)

def printDataDicts():
   _writer().printDataDicts()

def __getattr__(name):
   """ the tables and sets that this module used to load at import """
   sets = {'allowedObsDataSet': 'obsData', 'allowedObsBlockSet': 'obsBlock',
           'allowedAdesSet': 'ades'}
   if name in sets:
      return setFromElementDictList(sets[name])
   if name in adesutility.TABLES:
      return getattr(adesutility, name)
   raise AttributeError("module " + repr(__name__) + " has no attribute " + repr(name))


def main():
   # construct argument parser for a conversion tool
   parser = convertutility.conversion_parser(description="Convert ADES XML to PSV")
   args = parser.parse_args()
   # create callable
   call = lambda i, o : xmltopsv(i, o, psvencoding=args.output_encoding)
   # call function with filename arguments
   convertutility.call_with_files(call, args)

if __name__ == "__main__":
   main()
