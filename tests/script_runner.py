"""Run the package's installed command-line scripts from the tests.

pip installs each script as `name` on POSIX but as `name.exe` on Windows,
where neither a shell nor CreateProcess turns `valsubmit.py` into
`valsubmit.py.exe`.  Resolving the path here, and running it without a
shell, lets the same test run on every platform.
"""

import os
import shutil
import subprocess


def script(name):
    """Full path of the installed script `name`, e.g. "valsubmit.py" """
    executable = name + ".exe" if os.name == "nt" else name
    path = shutil.which(executable)
    if path is None:
        raise FileNotFoundError(
            "{} is not on PATH: install the package first "
            "(python -m pip install -e '.[test]')".format(executable)
        )
    return path


def run_script(name, *args, **kwargs):
    """subprocess.run the installed script `name` with `args`, without a shell"""
    return subprocess.run([script(name)] + [str(a) for a in args], **kwargs)
