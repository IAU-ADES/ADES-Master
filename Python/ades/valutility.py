# __future__ imports for Python 3 compliance in Python 2
# 
from __future__ import absolute_import, division, print_function
from __future__ import unicode_literals

import traceback
import contextlib
import re
from typing import Dict, List, NamedTuple, Optional

from ades import adesutility

class SchemaError(NamedTuple):
    """One schema error, from lxml's error log"""
    line: int
    message: str
    path: Optional[str] = None   # /ades/obsBlock/obsData/optical[3]/ra
    type: Optional[str] = None   # libxml2's name for it: SCHEMAV_CVC_PATTERN_VALID

class SchemaResult(NamedTuple):
    """The result of validation against one schema"""
    name: str
    ok: bool
    errors: List[SchemaError]

class ValidationResult(NamedTuple):
    """What a validator found in one XML file.  A missing XML declaration
    does not make the file invalid."""
    xmlfile: str
    has_xml_declaration: bool
    schemas: Dict[str, SchemaResult]

    @property
    def ok(self):
        return all(result.ok for result in self.schemas.values())

    @property
    def errors(self):
        """Every SchemaError, as (schema name, error) pairs"""
        return [(name, error) for name, result in self.schemas.items() for error in result.errors]

def check_schema(schema_name, schema, candidate):
    """Validate candidate and return a SchemaResult.  Prints nothing"""
    ok = schema.validate(candidate)
    return SchemaResult(schema_name, ok, [] if ok else [
        SchemaError(e.line, e.message, e.path, e.type_name) for e in schema.error_log])

def run_validator(xmlfile, schemas, report_file, all_errors):
    """Validate xmlfile against schemas, a dict of name to schema.  Returns
    a ValidationResult.  If report_file is not None, also print the report
    and write it to report_file."""
    candidate = adesutility.readXML(xmlfile)
    results = {}
    with open(report_file, "w") if report_file else contextlib.nullcontext() as out:
        declaration = validate_xml_declaration(xmlfile, out)
        for name, schema in schemas.items():
            if out and validate_schema(name, schema, candidate, out, all_errors) is None:
                results[name] = SchemaResult(name, True, [])
            else:
                results[name] = check_schema(name, schema, candidate)
    return ValidationResult(xmlfile, declaration, results)

def format_schema_errors(schema):
    """Format every entry in a schema's error log as `  line N: message` lines.

    lxml fills error_log during validate(); assertValid() stops at the first
    invalid element and raises, so only one error is ever available there.
    """
    return "".join(
        "  line {}: {}\n".format(entry.line, entry.message)
        for entry in schema.error_log
    )

def validate_schema(schema_name, schema, candidate, out, all_errors=False):
    #
    # Check for validity -- prints errors on stdout if any are found
    #
    if all_errors:
        if not schema.validate(candidate):
            result = format_schema_errors(schema) or "  (no error detail available)\n"
        else:
            result = None
    else:
        try:
            schema.assertValid(candidate)
            result = None
        except:
            result = traceback.format_exc()

    #
    # now print the results, and the reason for failure if the
    # validation failed.  
    #
    if result:
        print (schema_name, "has failed:")
        out.write(str(schema_name)+" has failed: \n")
        if all_errors:
            out.write(result)
        print (result)
    else:
        print (schema_name, "is OK")
        out.write(str(schema_name)+" is OK\n")

    return result

def validate_xslt(schema_name, schemaxslt, candidate, out, all_errors=False):
    masterfile = adesutility.adesmaster

    #
    # read in master file 
    #
    xml_tree = adesutility.readXML(masterfile)

    xslt_tree = adesutility.readXML(schemaxslt)
    schema = adesutility.XMLtoSchemaViaXSLT(xml_tree, xslt_tree)

    return validate_schema(schema_name, schema, candidate, out, all_errors)

def validate_xslts(schemaxslts, candidate, out, all_errors=False):
    results = {}
    for schema_name in schemaxslts:
        results[schema_name] = validate_xslt(schema_name, schemaxslts[schema_name], candidate, out, all_errors)
    return results

def validate_xml_declaration(xmlfile, out):
    valid = False
    with open(xmlfile, "r") as f:
        for line in f.readlines():
            if line.strip() != "":
                match = re.search(r"^<\?xml.*\?>", line.strip())
                valid = (match is not None)
                break
    
    if not valid and out is not None:
        print("candidate file", xmlfile, "has no XML declaration")
        print("candidate file", xmlfile, "has no XML declaration", file=out)
    return valid
