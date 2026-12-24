"""The text of an XML element, as ADES means it.

lxml counts comments and processing instructions as children of an
element.  element.text holds only the text before the first of them.  For
example, in <ra>325.5<!-- note -->89699</ra>, element.text is "325.5" and
the rest is the tail of the comment.  The value is "325.589699", as the
schema reads it.
"""

from __future__ import annotations


def has_fields(element) -> bool:
    """True if element holds other elements.  Comments do not count."""
    return any(isinstance(child.tag, str) for child in element)


def own_text(element) -> str:
    """The own text of element: its text, plus the text after each comment
    or processing instruction in it.  The text of the elements it holds is
    not included."""
    parts = [element.text or ""]
    for child in element:
        if not isinstance(child.tag, str):
            parts.append(child.tail or "")
    return "".join(parts)
