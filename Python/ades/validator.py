"""Validate an ADES document in memory.

    report = ades.validate_document(doc, "submit")   # or "general"
    report.ok                # True if the schema finds no error
    for issue in report.issues:
        print(issue)         # "line 12: Element 'ra': ... must be less than '360.0'."

validate_document() finds every error, not only the first.  It gives the
place of each error in the file that the user wrote.  For PSV, this is the
PSV line, not a line of the XML made from it.  validate_document() checks
only what the XSDs check, so it gives the same result as valsubmit.py and
valgeneral.py.  Other checks that an application may want are not rules of
ADES, so they are in ades.checks.  See doc/python-api.md.
"""

from __future__ import annotations

import functools
import os
import re
from dataclasses import dataclass
from typing import Dict, Iterator, Optional, Tuple, Union

from lxml import etree

from ades import adesutility
from ades._xmltext import has_fields, own_text
from ades.reader import AdesDocument, Source, read
from ades.valutility import check_schema

__all__ = ["validate_document", "Issue", "ValidationReport", "SCHEMAS", "versions"]

#: The schemas that validate_document() can use.  They come from adesmaster.xml.
SCHEMAS = ("submit", "general")

@dataclass(frozen=True)
class Issue:
    """One problem in a document: a schema error, or a problem that a
    function of ades.checks found.

    rule:     "xsd" for a schema error.  "version" for a version that the
              schemas do not accept (this is then the only issue).  Or the
              name of a check in ades.checks, such as "obsTime-future".
    code:     for "xsd", libxml2's name for the error, such as
              "SCHEMAV_CVC_PATTERN_VALID".  "ADES_VERSION" for "version".
              For a check, the name of the check.
    message:  what is wrong.  For "xsd", this is lxml's message, as the
              command-line validators print it.
    field:    the name of the element with the problem ("ra", "optical",
              "ades"), or None if it is not found in the tree.
    value:    the text of the element, if it is a field with a value;
              otherwise None.
    record:   the position (counting from 1) of the record that it is
              part of, or None.
    source:   its place in the file that was read.
    path:     the element's path in doc.tree, as lxml writes it:
              /ades/obsBlock/obsData/optical[3]/ra.
    """

    rule: str
    code: str
    message: str
    field: Optional[str]
    value: Optional[str]
    record: Optional[int]
    source: Source
    path: Optional[str]

    def __str__(self) -> str:
        return "{}: {}".format(self.source, self.message)


@dataclass(frozen=True, eq=False)
class ValidationReport:
    """What validate_document() found in one document.

    ok and error_count describe the whole document, even when the report
    does not list every issue.  ok is True if the document has no error.
    issues holds the reported errors, in file order.  truncated is True if
    max_reported_issues left some errors out.
    """

    document: AdesDocument
    schema: str
    issues: Tuple[Issue, ...]
    ok: bool
    error_count: int
    truncated: bool = False

    def __bool__(self) -> bool:
        return self.ok

    def __str__(self) -> str:
        lines = [str(issue) for issue in self.issues]
        if self.truncated:
            lines.append("({} of {} issues reported)".format(
                len(self.issues), self.error_count))
        return "\n".join(lines)

    def __repr__(self) -> str:
        return "<ValidationReport {} ok={} errors={}>".format(
            self.schema, self.ok, self.error_count)


def validate_document(
    document: Union[AdesDocument, str, bytes, os.PathLike],
    schema: str = "submit",
    *,
    max_reported_issues: Optional[int] = None,
) -> ValidationReport:
    """Validate an ADES document against the submit or general schema.

    document: an AdesDocument from ades.read(), or anything that read()
        takes.  validate_document() reads it first.  If it cannot read the
        document, it raises AdesError, as read() does.
    schema: "submit" for submissions to the MPC, or "general" for
        observations that the MPC has processed.  Both come from
        adesmaster.xml.
    max_reported_issues: report at most this many issues.  This limits
        only the report.  The function still finds every issue, so ok and
        error_count are correct.

    validate_document() checks the document against the XSD only, so it
    gives the same result as valsubmit.py or valgeneral.py.  It returns a
    ValidationReport.  It prints and writes nothing.
    """
    if schema not in SCHEMAS:
        raise ValueError("schema must be one of {}, not {!r}".format(SCHEMAS, schema))
    if max_reported_issues is not None and (
            isinstance(max_reported_issues, bool) or not isinstance(max_reported_issues, int)
            or max_reported_issues < 1):
        raise ValueError("max_reported_issues must be a positive int or None, not {!r}"
                         .format(max_reported_issues))
    if not isinstance(document, AdesDocument):
        document = read(document)

    context = _Context(document, schema)
    version_issue = _version_issue(context)
    issues = [version_issue] if version_issue is not None else list(_schema_issues(context))
    issues.sort(key=lambda issue: (issue.source.line is None, issue.source.line or 0))

    error_count = len(issues)
    truncated = max_reported_issues is not None and error_count > max_reported_issues
    if truncated:
        issues = issues[:max_reported_issues]
    return ValidationReport(document, schema, tuple(issues), error_count == 0,
                            error_count, truncated)


# ----------------------------------------------------------------------


class _Context:
    def __init__(self, document: AdesDocument, schema: str):
        self.document = document
        self.schema = schema
        self.paths = _Paths(document.tree)

    def issue(self, rule: str, code: str, message: str, element,
              path: Optional[str] = None, exact: bool = True) -> Issue:
        source = self.document.source_of(element)
        if not exact:  # element is an ancestor of the element with the problem
            return Issue(rule, code, message, None, None, source.record, source, path)
        value = None if has_fields(element) else own_text(element)
        if not value and element.text is None and len(element) == 0:
            value = None  # an empty element, as before
        return Issue(rule, code, message, element.tag, value, source.record,
                     source, path or self.paths.path_of(element))


@functools.lru_cache(maxsize=None)
def versions() -> Tuple[str, ...]:
    """The ADES versions that the schemas accept, from the VersionType in
    adesmaster.xml: ("2022",)."""
    master = etree.parse(adesutility.adesmaster)
    return tuple(master.xpath(
        '//simpletype[@name="VersionType"]/restriction/restrict'
        '[@name="xsd:enumeration"]/@value'))


def _version_issue(context: _Context) -> Optional[Issue]:
    """One clear issue for a version that the schemas do not accept.  It
    replaces the XSD errors.  A document of another version, checked with
    the 2022 schema, would get more errors, and they do not help."""
    version = context.document.version
    if version in versions():
        return None
    accepted = " or ".join(versions())
    if version is None:
        message = "the <ades> element has no version; this package validates ADES {}".format(
            accepted)
    else:
        message = "version {}: this package validates ADES {} only".format(
            version, accepted)
    root = context.document.tree.getroot()
    return Issue("version", "ADES_VERSION", message, "ades", version, None,
                 context.document.source_of(root), "/ades")


def _schema_issues(context: _Context) -> Iterator[Issue]:
    """The XSD errors, each with its place in the file that was read"""
    document = context.document
    xsd = adesutility.getSchemaViaXSLT(adesutility.schemaxslts[context.schema])
    result = check_schema(context.schema, xsd, document.tree)
    for error in result.errors:
        code = error.type or "xsd"
        element, exact = context.paths.find(error.path)
        if element is not None:
            yield context.issue("xsd", code, error.message, element, error.path, exact)
        else:  # should not happen: lxml gives a path for every schema error
            line = error.line if document.format == "xml" and error.line else None
            yield Issue("xsd", code, error.message, None, None, None,
                        Source(document.format, line), error.path)


class _Paths:
    """Find the elements of a tree by lxml path, and the path of an element.

    tree.xpath(path) and tree.getpath(element) scan the siblings at each
    step.  So many lookups are slow in a file with many records.  This
    class indexes the children of each parent only once.

    lxml writes a step as the tag, with [n] when the parent has more than
    one child with that tag.  For an element in a namespace with a prefix,
    it writes prefix:name.  For an element in a default namespace, it
    writes *, and such an element is located at its parent.
    """

    _STEP = re.compile(r"^(?:([^\[\]/:]+):)?([^\[\]/:]+)(?:\[(\d+)\])?$")

    def __init__(self, tree):
        self.root = tree.getroot()
        self._by_step: Dict[object, Dict[str, list]] = {}
        self._position: Dict[object, int] = {}

    @staticmethod
    def _step_of(element) -> str:
        qname = etree.QName(element)
        if qname.namespace is None:
            return qname.localname
        if element.prefix is None:
            return "*"
        return "{}:{}".format(element.prefix, qname.localname)

    def _children(self, parent) -> Dict[str, list]:
        by_step = self._by_step.get(parent)
        if by_step is None:
            by_step = {}
            for child in parent:
                if isinstance(child.tag, str):
                    same = by_step.setdefault(self._step_of(child), [])
                    same.append(child)
                    self._position[child] = len(same)
            self._by_step[parent] = by_step
        return by_step

    def find(self, path: Optional[str]):
        """Return (element, True) for the element at path.  If that element
        is not found, return (ancestor, False) for the nearest ancestor that
        is found.  Return (None, False) if even the root is not found."""
        if not path or not path.startswith("/"):
            return None, False
        steps = path[1:].split("/")
        if steps[0] != self._step_of(self.root):
            return None, False
        element = self.root
        for step in steps[1:]:
            match = self._STEP.match(step)
            if not match:
                return element, False
            prefix, name, position = match.groups()
            key = name if prefix is None else "{}:{}".format(prefix, name)
            same = self._children(element).get(key, [])
            index = int(position or 1)
            if not 1 <= index <= len(same) or (position is None and len(same) > 1):
                return element, False
            element = same[index - 1]
        return element, True

    def path_of(self, element) -> str:
        """The path that lxml's getpath() gives for the element"""
        steps = []
        while True:
            parent = element.getparent()
            step = self._step_of(element)
            if parent is not None:
                same = self._children(parent)[step]
                if len(same) > 1:
                    step = "{}[{}]".format(step, self._position[element])
            steps.append(step)
            if parent is None:
                break
            element = parent
        return "/" + "/".join(reversed(steps))
