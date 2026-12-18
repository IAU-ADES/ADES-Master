"""Exceptions raised by the ades package."""


class AdesError(RuntimeError):
    """A problem with ADES input that the package cannot process.

    Attributes:
        message: what is wrong, without the location.
        line: the 1-based line of the input file it was found on, or None.

    AdesError is a RuntimeError, so code that caught the RuntimeErrors the
    package raised before AdesError existed keeps working.
    """

    def __init__(self, message, line=None):
        super().__init__(message)
        self.message = message
        self.line = line

    def __str__(self):
        if self.line is None:
            return self.message
        return "line {}: {}".format(self.line, self.message)
