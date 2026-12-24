"""Exceptions raised by the ades package."""


class AdesError(RuntimeError):
    """A problem with ADES input that the package cannot process.

    Attributes:
        message: what is wrong, without the location.
        line: the number of the input line with the problem (the first
            line is 1), or None.

    AdesError is a subclass of RuntimeError.  So older code that catches
    RuntimeError from this package still works.
    """

    def __init__(self, message, line=None):
        super().__init__(message)
        self.message = message
        self.line = line

    def __str__(self):
        if self.line is None:
            return self.message
        return "line {}: {}".format(self.line, self.message)
