"""Validate an ADES document in memory.

    report = ades.validate_document(doc, "submit")   # or "general"
    report.ok                # True if there is no error (warnings allowed)
    for issue in report.issues:
        print(issue)         # "line 12: Element 'ra': ... must be less than '360.0'."

Every error is found, not only the first, and located in the file the user
wrote: for PSV, the PSV line, not a line of the XML it was converted to.
See doc/python-api.md.
"""

from __future__ import annotations

import datetime
import os
import re
import types
from dataclasses import dataclass, field
from typing import Callable, Dict, Iterable, Iterator, List, Optional, Tuple, Union

from lxml import etree

from ades import adesutility
from ades.reader import AdesDocument, Source, _parse_time, read
from ades.valutility import check_schema

__all__ = ["validate_document", "Issue", "ValidationReport", "SCHEMAS", "CHECKS"]

#: The schemas validate_document() offers, built from adesmaster.xml.
SCHEMAS = ("submit", "general")

#: The checks validate_document() can run besides the schema, by name,
#: with their kind: "standard" for a rule of ADES that an XSD cannot
#: express, "policy" for a rule about what to accept, which a user of the
#: package may set differently.  The name is the rule of their issues.
CHECKS = types.MappingProxyType({
    "duplicate-obsID": "standard",
    "obsTime-future": "policy",
    "obsTime-too-early": "policy",
})

ERROR = "error"
WARNING = "warning"

TimeArgument = Union[str, datetime.datetime, None]


@dataclass(frozen=True)
class Issue:
    """One problem found by validate_document().

    rule:     "xsd" for an error of the schema, or the name of one of the
              CHECKS, such as "duplicate-obsID": what callers filter on.
    code:     for "xsd", libxml2's name for the error, such as
              "SCHEMAV_CVC_PATTERN_VALID"; for a check, its name.
    severity: "error" or "warning".
    message:  what is wrong.  For "xsd", lxml's message, as the
              command-line validators print it.
    field:    the name of the element concerned ("ra", "optical", "ades"),
              or None if it could not be found in the tree.
    value:    its text, for a field with a value; otherwise None.
    record:   the 1-based position of the record it belongs to, or None.
    source:   where it is in the file that was read.
    path:     the element's path in doc.tree, as lxml writes it:
              /ades/obsBlock/obsData/optical[3]/ra.
    """

    rule: str
    code: str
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


@dataclass(frozen=True, eq=False)
class ValidationReport:
    """What validate_document() found in one document.

    ok, error_count and warning_count describe the whole document, however
    many issues are reported: ok is True if it has no error; warnings do
    not make it invalid.  issues holds the issues reported, in file order;
    truncated is True if max_reported_issues left some out.
    """

    document: AdesDocument
    schema: str
    issues: Tuple[Issue, ...]
    ok: bool
    error_count: int
    warning_count: int
    truncated: bool = False
    checks: Tuple[str, ...] = field(default=())

    @property
    def errors(self) -> Tuple[Issue, ...]:
        """The errors reported (all of them unless truncated)"""
        return tuple(issue for issue in self.issues if issue.severity == ERROR)

    @property
    def warnings(self) -> Tuple[Issue, ...]:
        """The warnings reported (all of them unless truncated)"""
        return tuple(issue for issue in self.issues if issue.severity == WARNING)

    def __bool__(self) -> bool:
        return self.ok

    def __str__(self) -> str:
        lines = [str(issue) for issue in self.issues]
        if self.truncated:
            lines.append("({} of {} issues reported)".format(
                len(self.issues), self.error_count + self.warning_count))
        return "\n".join(lines)

    def __repr__(self) -> str:
        return "<ValidationReport {} ok={} errors={} warnings={}>".format(
            self.schema, self.ok, self.error_count, self.warning_count)


def validate_document(
    document: Union[AdesDocument, str, bytes, os.PathLike],
    schema: str = "submit",
    *,
    checks: Optional[Iterable[str]] = None,
    as_of: TimeArgument = None,
    earliest: TimeArgument = None,
    max_reported_issues: Optional[int] = None,
) -> ValidationReport:
    """Validate an ADES document against the submit or general schema.

    document: an AdesDocument from ades.read(), or anything read() takes,
        which is read first; a document that cannot be read raises
        AdesError, as read() does.
    schema: "submit" for submissions to the MPC, or "general" for
        observations it has processed.  Both are built from adesmaster.xml.
    checks: the names of the CHECKS to run besides the schema; None runs
        them all, and () none.  Their issues are errors under "submit" and
        warnings under "general".
    as_of: the time obsTime-future compares with, as a datetime or an ADES
        time; None is now.  Give it for results that do not depend on
        when validation runs.
    earliest: the earliest obsTime accepted, as a datetime or an ADES
        time; obsTime-too-early checks nothing without it.  A datetime
        without a time zone is UTC.
    max_reported_issues: report at most this many issues.  It limits the
        report, not the work: every issue is still found, so that ok and
        the counts are right.

    Returns a ValidationReport.  Nothing is printed or written.
    """
    if schema not in SCHEMAS:
        raise ValueError("schema must be one of {}, not {!r}".format(SCHEMAS, schema))
    if max_reported_issues is not None and (
            isinstance(max_reported_issues, bool) or not isinstance(max_reported_issues, int)
            or max_reported_issues < 1):
        raise ValueError("max_reported_issues must be a positive int or None, not {!r}"
                         .format(max_reported_issues))
    if checks is None:
        selected = tuple(CHECKS)
    else:
        if isinstance(checks, str):
            raise TypeError("checks must be an iterable of check names, not a str")
        selected = tuple(checks)
        unknown = [name for name in selected if name not in CHECKS]
        if unknown:
            raise ValueError("unknown checks {}; the checks are {}".format(
                unknown, tuple(CHECKS)))
    as_of = _time_argument("as_of", as_of) or _now()
    earliest = _time_argument("earliest", earliest)
    if not isinstance(document, AdesDocument):
        document = read(document)

    context = _Context(document, schema, as_of, earliest)
    issues = list(_schema_issues(context))
    for name in CHECKS:  # in a fixed order, whatever the order asked for
        if name in selected:
            issues.extend(_CHECK_FUNCTIONS[name](context))
    issues.sort(key=lambda issue: (issue.source.line is None, issue.source.line or 0))

    error_count = sum(1 for issue in issues if issue.severity == ERROR)
    warning_count = len(issues) - error_count
    truncated = max_reported_issues is not None and len(issues) > max_reported_issues
    if truncated:
        issues = issues[:max_reported_issues]
    return ValidationReport(document, schema, tuple(issues), error_count == 0,
                            error_count, warning_count, truncated,
                            tuple(name for name in CHECKS if name in selected))


# ----------------------------------------------------------------------


class _Context:
    def __init__(self, document: AdesDocument, schema: str,
                 as_of: datetime.datetime, earliest: Optional[datetime.datetime]):
        self.document = document
        self.schema = schema
        self.as_of = as_of
        self.earliest = earliest
        self.check_severity = ERROR if schema == "submit" else WARNING
        self.paths = _Paths(document.tree)

    def issue(self, rule: str, code: str, severity: str, message: str, element,
              path: Optional[str] = None, exact: bool = True) -> Issue:
        source = self.document.source_of(element)
        if not exact:  # an ancestor of the element concerned
            return Issue(rule, code, severity, message, None, None, source.record, source,
                         path)
        value = element.text if len(element) == 0 and element.text is not None else None
        return Issue(rule, code, severity, message, element.tag, value, source.record,
                     source, path or self.paths.path_of(element))


def _schema_issues(context: _Context) -> Iterator[Issue]:
    """The errors of the XSD, each located in the file that was read"""
    document = context.document
    xsd = adesutility.getSchemaViaXSLT(adesutility.schemaxslts[context.schema])
    result = check_schema(context.schema, xsd, document.tree)
    for error in result.errors:
        code = error.type or "xsd"
        element, exact = context.paths.find(error.path)
        if element is not None:
            yield context.issue("xsd", code, ERROR, error.message, element, error.path, exact)
        else:  # not expected: lxml gives a path for every schema error
            line = error.line if document.format == "xml" and error.line else None
            yield Issue("xsd", code, ERROR, error.message, None, None, None,
                        Source(document.format, line), error.path)


class _Paths:
    """Elements of a tree by lxml path, and paths by element.

    tree.xpath(path) and tree.getpath(element) scan the siblings of each
    step, which makes many lookups in a file with many records slow; this
    indexes the children of each parent once.

    lxml writes a step as its tag, with [n] when the parent has more than
    one child of that tag; as prefix:name for an element in a namespace
    with a prefix; and as * for one in a default namespace, which is
    located at its parent.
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
        """(element, True) for the element at path; (ancestor, False) for
        the nearest ancestor found if the element cannot be; (None, False)
        if not even the root can."""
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
        """The path lxml's getpath() gives the element"""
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


# ----------------------------------------------------------------------
# Checks beyond the XSD (#103 decision 9)
#
# Not here, because the XSD already rejects them, under both schemas:
# a record that identifies neither its object nor its tracklet, a record
# with half of an ra/dec or offset pair, and an impossible date.  A field
# named twice in a PSV keyword header is refused by read().


def _check_duplicate_obsid(context: _Context) -> Iterator[Issue]:
    """obsID is unique within the file.

    Under "submit" there is nothing to check: obsID is assigned by the MPC,
    and the submit schema refuses it.
    """
    if context.schema == "submit":
        return
    first: Dict[str, int] = {}
    for record in context.document.records():
        obs_id = record.get("obsID")
        if obs_id is None:
            continue
        if obs_id in first:
            yield context.issue(
                "duplicate-obsID", "duplicate-obsID", context.check_severity,
                "obsID {} is also that of record {}".format(obs_id, first[obs_id]),
                record.element.find("obsID"))
        else:
            first[obs_id] = record.source.record


def _obs_times(context: _Context):
    for record in context.document.records():
        text = record.get("obsTime")
        when = _comparable_time(text) if text is not None else None
        if when is not None:  # absent or malformed: the XSD reports it
            yield record, text, when


def _check_obstime_future(context: _Context) -> Iterator[Issue]:
    """obsTime is not later than as_of."""
    for record, text, when in _obs_times(context):
        if when > context.as_of:
            yield context.issue(
                "obsTime-future", "obsTime-future", context.check_severity,
                "obsTime {} is later than {}".format(text, _format_time(context.as_of)),
                record.element.find("obsTime"))


def _check_obstime_too_early(context: _Context) -> Iterator[Issue]:
    """obsTime is not earlier than earliest, if given."""
    if context.earliest is None:
        return
    for record, text, when in _obs_times(context):
        if when < context.earliest:
            yield context.issue(
                "obsTime-too-early", "obsTime-too-early", context.check_severity,
                "obsTime {} is earlier than {}".format(text, _format_time(context.earliest)),
                record.element.find("obsTime"))


_CHECK_FUNCTIONS: Dict[str, Callable[[_Context], Iterator[Issue]]] = {
    "duplicate-obsID": _check_duplicate_obsid,
    "obsTime-future": _check_obstime_future,
    "obsTime-too-early": _check_obstime_too_early,
}


# ----------------------------------------------------------------------
# times


def _time_argument(name: str, value: TimeArgument) -> Optional[datetime.datetime]:
    if value is None:
        return None
    if isinstance(value, str):
        try:
            return _parse_time(value.strip())
        except ValueError as e:
            raise ValueError("{} is not an ADES time ({}): {!r}".format(name, e, value)) from None
    if isinstance(value, datetime.datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=datetime.timezone.utc)  # ADES times are UTC
        return value.astimezone(datetime.timezone.utc)
    raise TypeError("{} must be a datetime, an ADES time or None, not {}".format(
        name, type(value).__name__))


def _comparable_time(text: str) -> Optional[datetime.datetime]:
    """An ADES time as an aware UTC datetime, close enough to compare, or None.

    A leap second compares as the last microsecond of its minute, and a
    fraction finer than a microsecond is cut; anything else that is not a
    valid time is None, for the XSD to report.
    """
    text = text.strip()
    match = re.match(r"^(.*:)60(\.\d+)?Z$", text)
    if match:
        text = match.group(1) + "59.999999Z"
    text = re.sub(r"(\.\d{6})\d+Z$", r"\1Z", text)
    try:
        return _parse_time(text)
    except ValueError:
        return None


def _format_time(when: datetime.datetime) -> str:
    """An ADES time, in UTC, with the fraction it has"""
    when = when.astimezone(datetime.timezone.utc)
    fraction = ".{:06d}".format(when.microsecond).rstrip("0") if when.microsecond else ""
    return when.strftime("%Y-%m-%dT%H:%M:%S") + fraction + "Z"


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)
