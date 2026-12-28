"""Validate an ADES document in memory.

    report = ades.validate_document(doc, "submit")   # or "general"
    report.ok                # True if the schema finds no error
    for issue in report.issues:
        print(issue)         # "line 12: Element 'ra': ... must be less than '360.0'."

It checks only what the XSDs check, so it gives the same result as
valsubmit.py and valgeneral.py.  ades.checks has other checks.  See
doc/python-api.md.
"""

from __future__ import annotations

import functools
import os
from collections import Counter
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple, Union

from lxml import etree

from ades import adesutility
from ades._xmltext import has_fields, own_text
from ades.reader import AdesDocument, Source, read
from ades.valutility import check_schema

__all__ = ["validate_document", "Issue", "ValidationReport", "SCHEMAS", "versions"]

SCHEMAS = ("submit", "general")


@dataclass(frozen=True)
class Issue:
    """One problem in a document.

    rule: "xsd" for a schema error, "version" for a version that the
        schemas do not accept, or the name of a check in ades.checks.
    code: libxml2's name for a schema error, such as
        "SCHEMAV_CVC_PATTERN_VALID"; otherwise "ADES_VERSION" or the name
        of the check.
    message: what is wrong.
    field: the name of the element with the problem.
    value: the text of the element, or None.
    record: the position of its record (1 is the first), or None.
    source: its place in the file that was read.
    path: its path in doc.tree: /ades/obsBlock/obsData/optical[3]/ra.
    """

    rule: str
    code: str
    message: str
    field: str
    value: Optional[str]
    record: Optional[int]
    source: Source
    path: str

    def __str__(self) -> str:
        return "{}: {}".format(self.source, self.message)


@dataclass(frozen=True, eq=False)
class ValidationReport:
    """What validate_document() found in one document.

    ok: True if the document has no error.
    error_count: the number of errors in the whole document.
    issues: the reported errors, in file order.
    truncated: True if max_reported_issues left some errors out.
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
            lines.append("({} of {} issues reported)".format(len(lines), self.error_count))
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
    """Validate an ADES document, and return a ValidationReport.

    document: an AdesDocument, or anything that ades.read() takes.
    schema: "submit" for submissions to the MPC, or "general" for
        observations that the MPC has processed.
    max_reported_issues: list at most this many issues.  ok and
        error_count still describe the whole document.

    It prints and writes nothing.
    """
    if schema not in SCHEMAS:
        raise ValueError("schema must be one of {}, not {!r}".format(SCHEMAS, schema))
    if max_reported_issues is not None and max_reported_issues < 1:
        raise ValueError("max_reported_issues must be at least 1")
    if not isinstance(document, AdesDocument):
        document = read(document)
    issues = _version_issues(document) or _schema_issues(document, schema)
    return ValidationReport(document, schema, tuple(issues[:max_reported_issues]), not issues,
                            len(issues), len(issues) > (max_reported_issues or len(issues)))


@functools.lru_cache(maxsize=None)
def versions() -> Tuple[str, ...]:
    """The ADES versions that the schemas accept: ("2022",)"""
    return tuple(adesutility.readXML(adesutility.adesmaster).xpath(
        '//simpletype[@name="VersionType"]//restrict[@name="xsd:enumeration"]/@value'))


def _version_issues(document: AdesDocument) -> List[Issue]:
    """One clear issue for a version that the schemas do not accept.  The
    other errors that the 2022 schema would give do not help."""
    version = document.version
    if version in versions():
        return []
    message = "{}: this package validates ADES {} only".format(
        "the <ades> element has no version" if version is None else "version " + version,
        " or ".join(versions()))
    source = document.source_of(document.tree.getroot())
    return [Issue("version", "ADES_VERSION", message, "ades", version, None, source, "/ades")]


def _schema_issues(document: AdesDocument, schema: str) -> List[Issue]:
    errors = check_schema(schema, adesutility.getSchema(schema), document.tree).errors
    if not errors:
        return []
    elements = {path: element for element, path in element_paths(document.tree).items()}
    issues = []
    for error in errors:
        element = elements[error.path]
        source = document.source_of(element)
        value = None if has_fields(element) else own_text(element) or None
        issues.append(Issue("xsd", error.type, error.message, element.tag, value,
                            source.record, source, error.path))
    return sorted(issues, key=lambda issue: issue.source.line or 0)


def element_paths(tree) -> Dict[object, str]:
    """{element: its path}, for every element.  The paths are those of
    tree.getpath(), which is slow when a file has many records."""
    root = tree.getroot()
    paths = {root: "/" + _step(root)}
    for parent in root.iter("*"):
        children = list(parent.iterchildren("*"))
        steps = [_step(child) for child in children]
        total, seen = Counter(steps), Counter()
        for n, (child, step) in enumerate(zip(children, steps), 1):
            seen[step] += 1
            # "*" counts every element
            position, count = (n, len(steps)) if step == "*" else (seen[step], total[step])
            paths[child] = "{}/{}{}".format(
                paths[parent], step, "[{}]".format(position) if count > 1 else "")
    return paths


def _step(element) -> str:
    """name, prefix:name, or "*" for an element in a default namespace"""
    qname = etree.QName(element)
    if qname.namespace is None:
        return qname.localname
    return "{}:{}".format(element.prefix, qname.localname) if element.prefix else "*"
