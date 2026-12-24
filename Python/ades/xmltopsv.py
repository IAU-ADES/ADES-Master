#!/usr/bin/env python3
#
# __future__ imports for Python 3 compliance in Python 2
#
from __future__ import absolute_import, division, print_function
from __future__ import unicode_literals
#
# end of __future__ imports
#

import sys
import argparse

from ades import convertutility
from ades import adesutility
from ades.psvwriter import PSVWriter
from ades.adesutility import applyPaddingAndJustification  # noqa: F401  (kept: see below)


def xmltopsv(xmlfile, psvfile, psvencoding="UTF-8"):
   """ xmltopsv(xmlfile, psvfile, psvencoding="UTF-8")

       Converts the XML file xmlfile to the PSV file psvfile.
       ades.psvwriter.PSVWriter writes the PSV, and AdesDocument.to_psv()
       uses it too.  If the conversion fails, psvfile keeps the lines
       written before the failure, as before.
   """
   inputTree = adesutility.readXML(xmlfile)
   with open(psvfile, 'w', encoding=psvencoding) as encodedout:
      PSVWriter().write(inputTree.getroot(), lambda line: print(line, file=encodedout))


#
# Backward compatibility: do not remove.
#
# Before PSVWriter, the functions below did the conversion.  They printed
# to the module variable encodedout and kept their state in the module.
# Code outside this package may still call them.  So we keep them as thin
# wrappers around one shared PSVWriter.  We also keep the tables that the
# module had (allowedElementDict, allowedObsDataSet, and others).
# __getattr__ below now loads them the first time they are used.  As
# before, two threads must not call these functions at the same time.
# New code should use xmltopsv(), PSVWriter or AdesDocument.to_psv().
# tests/test_legacy_names.py checks that they print what xmltopsv()
# writes.
#
encodedout = None   # where the functions below print; None is standard output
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
   """ the ADES tables and sets that this module loaded at import.  Now
       they are loaded the first time they are used.
   """
   tables = ('allowedElementDict', 'requiredElementDict', 'psvFormatDict')
   if name in tables:
      return adesutility.getAdesTables()[tables.index(name)]
   sets = {'allowedObsDataSet': 'obsData', 'allowedObsBlockSet': 'obsBlock',
           'allowedAdesSet': 'ades'}
   if name in sets:
      return setFromElementDictList(sets[name])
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