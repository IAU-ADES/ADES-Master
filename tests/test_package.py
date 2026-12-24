"""The package as installed: its version, public names and type marker"""

import importlib.resources

import ades


def test_version_is_a_non_empty_string():
    assert isinstance(ades.__version__, str) and ades.__version__


def test_all_names_the_public_api():
    assert ades.__all__ == [
        "read", "validate_document", "AdesDocument", "Record", "ObsContext", "Source",
        "ObjectId", "Issue", "ValidationReport", "AdesError", "always_required_fields",
        "allowed_fields", "checks", "__version__",
    ]
    for name in ades.__all__:
        assert hasattr(ades, name), name


def test_other_attributes_stay_importable():
    """__all__ changes only what `from ades import *` imports"""
    import ades.validate
    from ades import adesutility, psvtoxml, valsubmit

    assert callable(psvtoxml.psvtoxml) and callable(valsubmit.valsubmit)
    assert adesutility.adesmaster.endswith("adesmaster.xml")
    import types
    assert isinstance(ades.validate, types.ModuleType)  # the validate.py module


def test_package_ships_its_type_marker():
    assert importlib.resources.files("ades").joinpath("py.typed").is_file()
