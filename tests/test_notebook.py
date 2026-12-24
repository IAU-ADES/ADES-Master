"""doc/notebooks/ades-demo.ipynb still runs against the package

The test runs its code cells in order, in one namespace, without Jupyter."""

import contextlib
import io
import json
import pathlib

import pytest

NOTEBOOK = pathlib.Path(__file__).resolve().parent.parent / "doc" / "notebooks" / "ades-demo.ipynb"


@pytest.mark.skipif(not NOTEBOOK.exists(), reason="no doc/ in this tree")
def test_demo_notebook_runs():
    cells = json.loads(NOTEBOOK.read_text(encoding="utf-8"))["cells"]
    namespace = {"__name__": "__notebook__"}
    printed = io.StringIO()
    with contextlib.redirect_stdout(printed):
        for cell in cells:
            if cell["cell_type"] == "code":
                exec("".join(cell["source"]), namespace)
    out = printed.getvalue()
    assert "to_xml() is psvtoxml's output:       True" in out
    assert "to_obs80() is xmltompc80col's output: True" in out
    assert "valsubmit.py: submit is OK" in out
    assert "keyword header names a field more than once: stn" in out
