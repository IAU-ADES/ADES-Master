"""IAU Astrometry Data Exchange Standard (ADES) tools."""

from ades.errors import AdesError
from ades.reader import AdesDocument, ObsContext, Record, Source, read


def __getattr__(name):
    # ades.validate is both the function validate(doc, schema) and, for
    # compatibility, the module of the validate.py command, which existing
    # code imports (from ades import validate; validate.validate(...)).
    # The module is imported only when asked for, so that
    # `python -m ades.validate` does not find it already imported, and it
    # is callable: calling it calls ades.validator.validate.
    if name == "validate":
        import importlib

        return importlib.import_module("ades.validate")
    if name in ("Issue", "ValidationReport"):
        from ades import validator

        return getattr(validator, name)
    raise AttributeError("module 'ades' has no attribute {!r}".format(name))
