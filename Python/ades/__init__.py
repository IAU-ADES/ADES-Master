"""IAU Astrometry Data Exchange Standard (ADES) tools."""

from ades.errors import AdesError
from ades.fields import allowed_fields, always_required_fields
from ades.reader import AdesDocument, ObjectId, ObsContext, Record, Source, read
from ades.validator import Issue, ValidationReport, validate_document
from ades import checks  # ades.checks.future_obstimes(): checks beyond the standard

try:
    from ades._version import version as __version__
except ImportError:  # running from a checkout that was never built
    __version__ = "unknown"

# ades.validate is still the module of the validate.py command.  The
# in-memory validator is validate_document().

# The names of the supported library API (doc/python-api.md, "Public API
# and stability"). You can still import every other attribute, as before.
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
    "checks",
    "__version__",
]
