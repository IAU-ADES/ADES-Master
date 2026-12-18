"""Validate an ADES document in memory.

    report = ades.validate(doc, schema="submit")   # or "general"
    report.ok                # True if there are no errors (warnings allowed)
    for issue in report.issues:
        print(issue)         # "line 12: Element 'ra': ... must be less than '360.0'."

Every error is reported, not only the first, and located in the file the
user wrote: for PSV, the PSV line, not a line of the XML it was converted
to.  See doc/python-api.md.
"""

from __future__ import annotations

import datetime
import os
import re
from dataclasses import dataclass
from typing import Callable, Dict, Iterator, List, Optional, Union

from ades import adesutility
from ades.reader import AdesDocument, Source, read
from ades.valutility import check_schema

__all__ = ["validate", "Issue", "ValidationReport", "SCHEMAS", "CHECKS"]

#: The schemas validate() offers, built from adesmaster.xml.
SCHEMAS = ("submit", "general")

ERROR = "error"
WARNING = "warning"


@dataclass(frozen=True)
class Issue:
    """One problem found by validate().

    rule:     "xsd" for an error of the schema, or the name of one of the
              CHECKS, such as "duplicate-obsID": what callers filter on.
    severity: "error" or "warning".
    message:  what is wrong.  For "xsd", lxml's message, as the
              command-line validators print it.
    field:    the name of the element concerned ("ra", "optical", "ades").
    value:    its text, for a field with a value; otherwise None.
    record:   the 1-based position of the record it belongs to, or None.
    source:   where it is in the file that was read.
    path:     the element's path in doc.tree, e.g.
              /ades/obsBlock/obsData/optical[3]/ra.
    """

    rule: str
    severity: str
    message: str
    field: Optional[str]
    value: Optional[str]
    record: Optional[int]
    source: Source
    path: Optional[str]

    def __str__(self) -> str:
        prefix = "" if self.severity == ERROR else "warning: "
        return "{}: {}{}".format(self.source, prefix, self.message)


class ValidationReport:
    """What validate() found in one document.

    ok is True if there is no error; warnings do not make a document
    invalid.  issues are every Issue, in file order.  truncated is True if
    max_issues stopped the list short.
    """

    def __init__(self, document: AdesDocument, schema: str, issues: List[Issue],
                 truncated: bool = False):
        self.document = document
        self.schema = schema
        self.issues = issues
        self.truncated = truncated

    @property
    def ok(self) -> bool:
        return not any(issue.severity == ERROR for issue in self.issues)

    @property
    def errors(self) -> List[Issue]:
        return [issue for issue in self.issues if issue.severity == ERROR]

    @property
    def warnings(self) -> List[Issue]:
        return [issue for issue in self.issues if issue.severity == WARNING]

    def __bool__(self) -> bool:
        return self.ok

    def __str__(self) -> str:
        lines = [str(issue) for issue in self.issues]
        if self.truncated:
            lines.append("(stopped after {} issues)".format(len(self.issues)))
        return "\n".join(lines)

    def __repr__(self) -> str:
        return "<ValidationReport {} ok={} errors={} warnings={}>".format(
            self.schema, self.ok, len(self.errors), len(self.warnings))


def validate(
    document: Union[AdesDocument, str, bytes, os.PathLike],
    schema: str = "submit",
    *,
    earliest: Optional[Union[str, datetime.datetime]] = None,
    max_issues: Optional[int] = None,
) -> ValidationReport:
    """Validate an ADES document against the submit or general schema.

    document: an AdesDocument from ades.read(), or anything read() takes,
        which is read first; a document that cannot be read raises
        AdesError, as read() does.
    schema: "submit" for submissions to the MPC, or "general" for
        observations it has processed.  Both are built from adesmaster.xml.
    earliest: the earliest obsTime accepted, as a datetime or an ADES time
        such as "1801-01-01T00:00:00Z"; None checks none.
    max_issues: stop after this many issues; None reports every one.

    Besides the schema, the CHECKS find what an XSD cannot express.  Their
    issues are errors under "submit" and warnings under "general".

    Returns a ValidationReport.  Nothing is printed or written.
    """
    if schema not in SCHEMAS:
        raise ValueError("schema must be one of {}, not {!r}".format(SCHEMAS, schema))
    if max_issues is not None and max_issues < 1:
        raise ValueError("max_issues must be at least 1")
    if not isinstance(document, AdesDocument):
        document = read(document)
    if isinstance(earliest, str):
        parsed = _parse_time(earliest)
        if parsed is None:
            raise ValueError("earliest is not an ADES time: {!r}".format(earliest))
        earliest = parsed
    elif earliest is not None and earliest.tzinfo is None:
        earliest = earliest.replace(tzinfo=datetime.timezone.utc)  # ADES times are UTC

    context = _Context(document, schema, earliest)
    issues = list(_schema_issues(context))
    for check in CHECKS.values():
        issues.extend(check(context))
    issues.sort(key=lambda issue: (issue.source.line is None, issue.source.line or 0))

    truncated = max_issues is not None and len(issues) > max_issues
    if truncated:
        issues = issues[:max_issues]
    return ValidationReport(document, schema, issues, truncated)


# ----------------------------------------------------------------------


class _Context:
    def __init__(self, document: AdesDocument, schema: str,
                 earliest: Optional[datetime.datetime]):
        self.document = document
        self.schema = schema
        self.earliest = earliest
        self.check_severity = ERROR if schema == "submit" else WARNING

    def issue(self, rule: str, severity: str, message: str, element, path=None) -> Issue:
        source = self.document.source_of(element)
        value = element.text if len(element) == 0 and element.text is not None else None
        return Issue(rule, severity, message, element.tag, value, source.record, source,
                     path or element.getroottree().getpath(element))


def _schema_issues(context: _Context) -> Iterator[Issue]:
    """The errors of the XSD, each located in the file that was read"""
    document = context.document
    xsd = adesutility.getSchemaViaXSLT(adesutility.schemaxslts[context.schema])
    result = check_schema(context.schema, xsd, document.tree)
    find = _PathFinder(document.tree)
    for error in result.errors:
        element = find(error.path)
        if element is not None:
            yield context.issue("xsd", ERROR, error.message, element, error.path)
        else:  # not expected: lxml gives a path for every schema error
            line = error.line if document.format == "xml" and error.line else None
            yield Issue("xsd", ERROR, error.message, None, None, None,
                        Source(document.format, line), error.path)


class _PathFinder:
    """Finds the element at an lxml path such as /ades/obsBlock[2]/obsData/optical[3]/ra.

    tree.xpath(path) scans the siblings of each step, which is slow for a
    file with many records and many errors; this indexes the children of
    each parent once.
    """

    _STEP = re.compile(r"^([^\[\]/]+)(?:\[(\d+)\])?$")

    def __init__(self, tree):
        self.root = tree.getroot()
        self.children: Dict[object, Dict[str, list]] = {}

    def __call__(self, path: Optional[str]):
        if not path or not path.startswith("/"):
            return None
        steps = path[1:].split("/")
        first = self._STEP.match(steps[0])
        if not first or first.group(1) != self.root.tag:
            return None
        element = self.root
        for step in steps[1:]:
            match = self._STEP.match(step)
            if not match:
                return None
            tag, position = match.group(1), int(match.group(2) or 1)
            by_tag = self.children.get(element)
            if by_tag is None:
                by_tag = {}
                for child in element:
                    if isinstance(child.tag, str):
                        by_tag.setdefault(child.tag, []).append(child)
                self.children[element] = by_tag
            same = by_tag.get(tag, [])
            if not 1 <= position <= len(same):
                return None
            element = same[position - 1]
        return element


# ----------------------------------------------------------------------
# Checks beyond the XSD (#103 decision 9)
#
# Not here, because the XSD already rejects them, under both schemas:
# a record that identifies neither its object nor its tracklet, a record
# with half of an ra/dec or offset pair, and an impossible date.  A field
# named twice in a PSV keyword header is refused by read().


def _records(context: _Context):
    return context.document.records()


def check_duplicate_obsid(context: _Context) -> Iterator[Issue]:
    """obsID is unique within the file.

    Under "submit" there is nothing to check: obsID is assigned by the MPC,
    and the submit schema refuses it.
    """
    if context.schema == "submit":
        return
    first: Dict[str, int] = {}
    for record in _records(context):
        obs_id = record.get("obsID")
        if obs_id is None:
            continue
        if obs_id in first:
            element = record.element.find("obsID")
            yield context.issue(
                "duplicate-obsID", context.check_severity,
                "obsID {} is also that of record {}".format(obs_id, first[obs_id]),
                element)
        else:
            first[obs_id] = record.source.record


def check_obstime_range(context: _Context) -> Iterator[Issue]:
    """obsTime is not in the future, nor earlier than the earliest given."""
    now = _now()
    for record in _records(context):
        text = record.get("obsTime")
        when = _parse_time(text) if text is not None else None
        if when is None:
            continue  # absent or malformed: the XSD reports it
        element = record.element.find("obsTime")
        if when > now:
            yield context.issue("obsTime-future", context.check_severity,
                                "obsTime {} is in the future".format(text), element)
        elif context.earliest is not None and when < context.earliest:
            yield context.issue(
                "obsTime-too-early", context.check_severity,
                "obsTime {} is earlier than {}".format(
                    text, context.earliest.strftime("%Y-%m-%dT%H:%M:%SZ")),
                element)


#: The checks validate() runs besides the XSD, by name.  Each takes the
#: validation context and yields Issues; their rule names are documented
#: in doc/python-api.md.
CHECKS: Dict[str, Callable[[_Context], Iterator[Issue]]] = {
    "duplicate-obsID": check_duplicate_obsid,
    "obsTime": check_obstime_range,
}


_TIME = re.compile(r"^(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d):(\d\d)(?:\.(\d+))?Z$")


def _parse_time(text: str) -> Optional[datetime.datetime]:
    """An ADES time (UTC, ending in Z) as an aware datetime, or None"""
    match = _TIME.match(text.strip())
    if not match:
        return None
    year, month, day, hour, minute, second, fraction = match.groups()
    try:
        return datetime.datetime(
            int(year), int(month), int(day), int(hour), int(minute), int(second),
            int((fraction or "0")[:6].ljust(6, "0")), tzinfo=datetime.timezone.utc)
    except ValueError:  # 30 February: the XSD reports it
        return None


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)
