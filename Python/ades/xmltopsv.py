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


def xmltopsv(xmlfile, psvfile, psvencoding="UTF-8"):
   """ xmltopsv(xmlfile, psvfile, psvencoding="UTF-8")

       Converts the XML file xmlfile to the PSV file psvfile.  The PSV is
       written by ades.psvwriter.PSVWriter, which AdesDocument.to_psv()
       uses too; a failure leaves what was written before it in psvfile,
       as it always has.
   """
   inputTree = adesutility.readXML(xmlfile)
   with open(psvfile, 'w', encoding=psvencoding) as encodedout:
      PSVWriter().write(inputTree.getroot(), lambda line: print(line, file=encodedout))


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