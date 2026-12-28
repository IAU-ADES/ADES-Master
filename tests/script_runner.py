"""Run the package's installed command-line scripts, without a shell.

On Windows, pip installs `valsubmit.py` as `valsubmit.exe`, so the name in
the package is not a command there.
"""

import os
import shutil
import subprocess


def script(name):
    """Full path of the installed script `name`, for example "valsubmit.py" """
    if os.name == "nt":
        name = os.path.splitext(name)[0] if name.endswith(".py") else name
        name += ".exe"
    path = shutil.which(name)
    if path is None:
        raise FileNotFoundError(name + " is not on PATH: install the package first "
                                "(python -m pip install -e '.[test]')")
    return path


def run_script(name, *args, **kwargs):
    """Run the installed script `name` with `args` by subprocess.run"""
    return subprocess.run([script(name)] + [str(a) for a in args], **kwargs)
