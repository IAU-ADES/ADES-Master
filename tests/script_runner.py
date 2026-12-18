"""Run the package's installed command-line scripts from the tests.

pip installs the script `valsubmit.py` under that name on POSIX, but on
Windows as `valsubmit.exe`: its script writer drops a `.py` suffix before
adding `.exe`, so the name the package declares is not a command there.
Resolving the path here, and running it without a shell, lets the same
test run on every platform.
"""

import os
import shutil
import subprocess


def _candidates(name):
    if os.name != "nt":
        return [name]
    stem, ext = os.path.splitext(name)
    names = [stem + ".exe"] if ext.lower().startswith(".py") else []
    return names + [name + ".exe"]


def script(name):
    """Full path of the installed script `name`, e.g. "valsubmit.py" """
    candidates = _candidates(name)
    for candidate in candidates:
        path = shutil.which(candidate)
        if path is not None:
            return path
    raise FileNotFoundError(
        "{} is not on PATH: install the package first "
        "(python -m pip install -e '.[test]')".format(" or ".join(candidates))
    )


def run_script(name, *args, **kwargs):
    """subprocess.run the installed script `name` with `args`, without a shell"""
    return subprocess.run([script(name)] + [str(a) for a in args], **kwargs)
