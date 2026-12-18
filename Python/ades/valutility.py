"""Shared code for the validators (valsubmit, valgeneral, valall, validate).

check_schema() and validate_schemas() return their findings without
printing or writing files.  validate_schema(), validate_xslt(),
validate_xslts() and validate_xml_declaration() also print them and write
them to an open report file, as the command-line validators always have.
"""

import re
import traceback
from collections import namedtuple

from ades import adesutility


SchemaError = namedtuple("SchemaError", ["line", "message", "path", "type"],
                         defaults=(None, None))
SchemaError.__doc__ = """One schema error: the line of the XML file, lxml's message,
the path of the element in the tree (/ades/obsBlock/obsData/optical[3]/ra),
and libxml2's name for the error (SCHEMAV_CVC_PATTERN_VALID)"""


class SchemaResult(namedtuple("SchemaResult", ["name", "ok", "errors"])):
    """The outcome of validating against one schema.

    name:   the schema's name, e.g. "submit"
    ok:     True if the file is valid against it
    errors: list of SchemaError, every error lxml reported, in file order
    """

    __slots__ = ()


class ValidationResult(object):
    """What a validator found in one XML file.

    xmlfile:             the file validated
    has_xml_declaration: whether its first non-blank line is <?xml ...?>
    schemas:             dict of schema name to SchemaResult, in the order run
    ok:                  True if the file is valid against every schema

    A missing XML declaration is reported, as the validators always have,
    but it does not make the file invalid.
    """

    def __init__(self, xmlfile, has_xml_declaration, schemas):
        self.xmlfile = xmlfile
        self.has_xml_declaration = has_xml_declaration
        self.schemas = schemas

    @property
    def ok(self):
        return all(result.ok for result in self.schemas.values())

    @property
    def errors(self):
        """Every SchemaError, as (schema name, error) pairs"""
        return [
            (name, error)
            for name, result in self.schemas.items()
            for error in result.errors
        ]

    def __repr__(self):
        return "ValidationResult({!r}, ok={}, schemas={!r})".format(
            self.xmlfile, self.ok, self.schemas
        )


def check_schema(schema_name, schema, candidate):
    """Validate candidate (an lxml tree) against schema; return a SchemaResult

    Every validation, by the command-line validators and by
    ades.validate_document(), goes through here.
    """
    if schema.validate(candidate):
        return SchemaResult(schema_name, True, [])
    errors = [SchemaError(entry.line, entry.message, entry.path, entry.type_name)
              for entry in schema.error_log]
    return SchemaResult(schema_name, False, errors)


def has_xml_declaration(xmlfile):
    """True if the first non-blank line of xmlfile is an XML declaration"""
    with open(xmlfile, "r") as f:
        for line in f:
            if line.strip() != "":
                return re.search(r"^<\?xml.*\?>", line.strip()) is not None
    return False


def validate_schemas(xmlfile, schemas, candidate=None):
    """Validate xmlfile against each schema in the dict schemas (name to schema).

    candidate is the parsed file, if the caller already has it.  Nothing is
    printed or written.  Returns a ValidationResult.
    """
    if candidate is None:
        candidate = adesutility.readXML(xmlfile)
    results = {
        name: check_schema(name, schema, candidate) for name, schema in schemas.items()
    }
    return ValidationResult(xmlfile, has_xml_declaration(xmlfile), results)


def run_validator(xmlfile, schemas, report_file, all_errors):
    """The body of valsubmit, valgeneral, valall and validate.

    Validates xmlfile against schemas (dict of name to schema).  If
    report_file is not None, prints the results and writes them to
    report_file, as the command-line validators do.  Returns a
    ValidationResult.
    """
    candidate = adesutility.readXML(xmlfile)
    result = validate_schemas(xmlfile, schemas, candidate)
    if report_file is not None:
        with open(report_file, "w") as out:
            _report_xml_declaration(xmlfile, result.has_xml_declaration, out)
            for name, schema in schemas.items():
                _report_schema(name, schema, candidate, result.schemas[name], out, all_errors)
    return result


# ----------------------------------------------------------------------
# Reporting, as the command-line validators print and write it


def format_schema_errors(schema_or_errors):
    """Format schema errors as `  line N: message` lines.

    Takes a list of SchemaError, or a schema whose error_log holds the
    errors of its last validation.  (lxml fills error_log during
    validate(); assertValid() stops at the first invalid element and raises,
    so only one error is ever available there.)
    """
    errors = getattr(schema_or_errors, "error_log", schema_or_errors)
    return "".join(
        "  line {}: {}\n".format(error.line, error.message) for error in errors
    )


def _report_schema(schema_name, schema, candidate, schema_result, out, all_errors):
    if schema_result.ok:
        result = None
    elif all_errors:
        result = format_schema_errors(schema_result.errors) or "  (no error detail available)\n"
    else:
        # The default report is the traceback of the first error, as it
        # always has been.
        try:
            schema.assertValid(candidate)
            result = "  (no error detail available)\n"
        except Exception:
            result = traceback.format_exc()

    #
    # now print the results, and the reason for failure if the
    # validation failed.
    #
    if result:
        print(schema_name, "has failed:")
        out.write(str(schema_name) + " has failed: \n")
        if all_errors:
            out.write(result)
        print(result)
    else:
        print(schema_name, "is OK")
        out.write(str(schema_name) + " is OK\n")

    return result


def validate_schema(schema_name, schema, candidate, out, all_errors=False):
    """Validate, print the result and write it to out.

    Returns None if candidate is valid, otherwise the text of the failure.
    """
    schema_result = check_schema(schema_name, schema, candidate)
    return _report_schema(schema_name, schema, candidate, schema_result, out, all_errors)


def validate_xslt(schema_name, schemaxslt, candidate, out, all_errors=False):
    schema = adesutility.getSchemaViaXSLT(schemaxslt)
    return validate_schema(schema_name, schema, candidate, out, all_errors)


def validate_xslts(schemaxslts, candidate, out, all_errors=False):
    results = {}
    for schema_name in schemaxslts:
        results[schema_name] = validate_xslt(schema_name, schemaxslts[schema_name], candidate, out, all_errors)
    return results


def _report_xml_declaration(xmlfile, valid, out):
    if not valid:
        print("candidate file", xmlfile, "has no XML declaration")
        print("candidate file", xmlfile, "has no XML declaration", file=out)


def validate_xml_declaration(xmlfile, out):
    """Report a missing XML declaration on stdout and out; return whether it is there"""
    valid = has_xml_declaration(xmlfile)
    _report_xml_declaration(xmlfile, valid, out)
    return valid
