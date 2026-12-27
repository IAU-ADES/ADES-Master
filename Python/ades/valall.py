#!/usr/bin/env python3
#
# valall checks all six xslt converters
# Usage: valall <xml data file>
#    ./valall newsubmit.xml
#
#
# __future__ imports for Python 3 compliance in Python 2
# 
from __future__ import absolute_import, division, print_function
from __future__ import unicode_literals
#
# end of __future__ imports
#


import traceback
import sys
import argparse

from ades import adesutility
from ades.valutility import run_validator
from ades.valutility import validate_xslts, validate_xml_declaration  # noqa: F401 (kept for outside code)
from ades import convertutility

#
# This script validates an xml file against six different
# xsd files generated from xslt.  
#
# Usage:
#   ./valall.py <xml to validate>
#

#
# adesmaster.xml is the master xml file describing the format
#

def valall(xmlfile, all_errors=False, report=True):
  """ valall(xmlfile, all_errors=False, report=True)

      Validates xmlfile against all the schemas and returns a
      valutility.ValidationResult (ok, errors, schemas).  With report=True,
      it also prints the report and writes it to valall.file in the current
      directory.  all_errors reports every error, not only the first.
  """
  #
  # Six xsd schemas are built, in pairs designed to be favored
  # for machine reading and human reading.  Both items in a pair
  # are functionally identical for validation
  #
  #       machine              human
  #    submitxsd.xslt       submithumanxsd.xslt    -- submissions only
  #    generalxsd.xslt      generalhumanxsd.xslt   -- both
  #
  #
  schemas = {name: adesutility.getSchema(name) for name in adesutility.schemaxslts}
  return run_validator(xmlfile, schemas, "valall.file" if report else None, all_errors)

def main():
  # construct argument parser for a validation tool (input only)
  parser = convertutility.validation_parser(
    description='Validate XML against all schemas', 
    input_help="XML file to check against schema"
  )
  args = parser.parse_args()
  # create callable
  call = lambda i, o : valall(i, args.report_all_errors)
  # call function with filename arguments
  convertutility.call_with_files(call, args)

# --------------------------------------------------------------
if __name__ == '__main__':
  main()
