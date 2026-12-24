"""serialized(): run one call at a time, for functions with state in globals."""

import functools
import threading


def serialized(function):
    """Run the calls of function one at a time, from any thread.

    Use it for the converters that keep their working state in module
    globals (mpc80coltoxml, xmltompc80col, xmltopsv).  If two calls ran at
    the same time, they would mix their state and their output files.
    The lock is reentrant, that is, a function may call itself while it
    holds the lock.  If the state moved into a new object for each call,
    as PSVParser does for psvtoxml, the calls could run in parallel.
    """
    lock = threading.RLock()

    @functools.wraps(function)
    def wrapper(*args, **kwargs):
        with lock:
            return function(*args, **kwargs)

    return wrapper
