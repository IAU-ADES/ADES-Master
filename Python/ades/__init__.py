"""IAU Astrometry Data Exchange Standard (ADES) tools."""

from ades.errors import AdesError
from ades.fields import allowed_fields, always_required_fields
from ades.reader import AdesDocument, ObjectId, ObsContext, Record, Source, read
from ades.validator import Issue, ValidationReport, validate_document

try:
    from ades._version import version as __version__
except ImportError:  # running from a checkout that was never built
    __version__ = "unknown"

# ades.validate is the module of the validate.py command, as before: the
# in-memory validator is validate_document().

# The supported library API (doc/python-api.md, "Public API and stability").
# Every other attribute stays importable as before.
__all__ = [
    "read",
    "validate_document",
    "AdesDocument",
    "Record",
    "ObsContext",
    "Source",
    "ObjectId",
    "Issue",
    "ValidationReport",
    "AdesError",
    "always_required_fields",
    "allowed_fields",
    "__version__",
]
