"""serialized(): run one call at a time, for functions with state in globals."""

import functools
import threading


def serialized(function):
    """Run the calls of function one at a time, from any thread.

    For the converter that keeps its working state in module globals
    (mpc80coltoxml).  Calls at the same time would mix its state and its
    output files.  The lock is reentrant, so a function may call itself.
    We could move that state into one object for each call, as PSVParser
    does for psvtoxml, PSVWriter for xmltopsv and Obs80Writer for
    xmltompc80col.  Then the calls could run in parallel.
    """
    lock = threading.RLock()

    @functools.wraps(function)
    def wrapper(*args, **kwargs):
        with lock:
            return function(*args, **kwargs)

    return wrapper
