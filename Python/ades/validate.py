#!/usr/bin/env python3
# 
# Validates an xml file against a schema
#
# Usage:
#  ./validate.py <schema> <xml file>
#
#  ./validate.py submit.xsd  newsubmit.xml
#
#
# This program uses xmlutility but shows how to 
# do the same task making direct lxml calls.
#
# __future__ imports for Python 3 compliance in Python 2
# 
from __future__ import absolute_import, division, print_function
from __future__ import unicode_literals
#
# end of __future__ imports
#

#import lxml.etree
import traceback
from ades.xmlutility import readXML
from ades.xmlutility import XMLtoSchema
import sys
import argparse

from ades import adesutility
from ades.valutility import run_validator
from ades import convertutility

#
# Read in the schema
#
#schemaxml = lxml.etree.parse(sys.argv[1])
#schema  = lxml.etree.XMLSchema(schemaxml)

def validate(schemafile, xmlfile, all_errors=False, report=True):
    """ validate(schemafile, xmlfile, all_errors=False, report=True)

        Validates xmlfile against the XSD file schemafile and returns a
        valutility.ValidationResult (result.ok, result.errors), whose
        schema is named by schemafile.

        With report=True (the default) the result is also printed and
        written to validate.file in the current directory, reporting
        only the first error unless all_errors is True.  Pass
        report=False to get the result alone.
    """
    schemas = {schemafile: adesutility.getSchema(schemafile)}
    return run_validator(xmlfile, schemas, "validate.file" if report else None, all_errors)
    
def main():
    # construct argument parser for a validation tool (input only)
    parser = argparse.ArgumentParser(
        description='Validate XML', 
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("schemafile", type=str, help="Schema definition file")
    parser = convertutility.validation_parser(parser, input_help="XML file to check against schema")

    args = parser.parse_args()
    # create callable
    call = lambda i, o : validate(args.schemafile, i, args.report_all_errors)
    # call function with filename arguments
    convertutility.call_with_files(call, args)


class _CallableModule(sys.modules[__name__].__class__):
    """ades.validate(doc, schema="submit") calls ades.validator.validate.

    This module is also ades.validate, the name under which the in-memory
    validator is offered; validate.validate() above is unchanged.
    """

    def __call__(self, document, schema="submit", **kwargs):
        from ades.validator import validate as validate_document

        return validate_document(document, schema, **kwargs)


sys.modules[__name__].__class__ = _CallableModule


# -------------------------------------------------------------------
if __name__ == '__main__':
    main()
