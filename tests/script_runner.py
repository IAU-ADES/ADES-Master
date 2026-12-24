"""Run the package's installed command-line scripts from the tests.

On POSIX, pip installs the script `valsubmit.py` with that name. On
Windows, pip installs it as `valsubmit.exe`: it removes a `.py` suffix and
then adds `.exe`. So on Windows the name in the package is not a command.
This module finds the real path and runs it without a shell. Then the same
test can run on every platform.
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
    """Full path of the installed script `name`, for example "valsubmit.py" """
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
    """Run the installed script `name` with `args` by subprocess.run, without a shell"""
    return subprocess.run([script(name)] + [str(a) for a in args], **kwargs)
