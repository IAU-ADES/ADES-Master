#!/usr/bin/env python3
# 
# valsubmit checks the submit xml format
# Usage: valsubmit <xml data file>
#    ./valsubmit newsubmit.xml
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
from ades import convertutility

#
# This script validates an xml file against six different
# xsd files generated from xslt.  
#
# Usage:
#   ./valsubmit <xml to validate>
#

#
# adesmaster.xml is the master xml file describing the format
#

def valsubmit(xmlfile, all_errors=False, report=True):
  """ valsubmit(xmlfile, all_errors=False, report=True)

      Validates xmlfile against the submit schema and returns a
      valutility.ValidationResult (result.ok, result.errors).

      With report=True (the default) the result is also printed and
      written to valsubmit.file in the current directory, reporting
      only the first error unless all_errors is True.  Pass
      report=False to get the result alone.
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
  #
  # the schema is built on first use and cached
  #
  schemas = {"submit": adesutility.getSchemaViaXSLT(adesutility.schemaxslts['submit'])}
  return run_validator(xmlfile, schemas, "valsubmit.file" if report else None, all_errors)
  
def main():
  # construct argument parser for a validation tool (input only)
  parser = convertutility.validation_parser(
    description='Validate XML against submit schema', 
    input_help="XML file to check against schema",
  )

  args = parser.parse_args()

  # create callable
  call = lambda i, o : valsubmit(i, args.report_all_errors)
  # call function with filename arguments
  convertutility.call_with_files(call, args)


# --------------------------------------------------------
if __name__ == '__main__':
  main()
