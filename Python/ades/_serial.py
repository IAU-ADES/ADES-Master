"""serialized(): run one call at a time, for functions with state in globals."""

import functools
import threading


def serialized(function):
    """Run the calls of function one at a time, from any thread."""
    lock = threading.RLock()

    @functools.wraps(function)
    def wrapper(*args, **kwargs):
        with lock:
            return function(*args, **kwargs)

    return wrapper
