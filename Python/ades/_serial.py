"""serialized: one call at a time, for functions that keep state in globals."""

import functools
import threading


def serialized(function):
    """Run calls of function one at a time, whichever thread makes them.

    For the converters that keep their working state in module globals
    (mpc80coltoxml, xmltompc80col): concurrent calls would mix their
    state and their output files.  The lock is reentrant, so a function
    may call itself.  Moving that state into a per-call object, as
    PSVParser does for psvtoxml and PSVWriter for xmltopsv, would let the
    calls run in parallel.
    """
    lock = threading.RLock()

    @functools.wraps(function)
    def wrapper(*args, **kwargs):
        with lock:
            return function(*args, **kwargs)

    return wrapper
