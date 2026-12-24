"""The package as installed: its version, public names and type marker"""

import importlib.resources

import ades


def test_public_names():
    assert ades.__all__ == [
        "read", "validate_document", "AdesDocument", "Record", "ObsContext", "Source",
        "ObjectId", "Issue", "ValidationReport", "AdesError", "always_required_fields",
        "allowed_fields", "checks", "__version__",
    ]
    assert all(hasattr(ades, name) for name in ades.__all__)
    assert isinstance(ades.__version__, str) and ades.__version__


def test_package_ships_its_type_marker():
    assert importlib.resources.files("ades").joinpath("py.typed").is_file()
