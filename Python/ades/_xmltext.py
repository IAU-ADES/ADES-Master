"""The text of an XML element, as ADES means it.

lxml counts comments and processing instructions among an element's
children, and gives element.text only up to the first of them: in
<ra>325.5<!-- note -->89699</ra>, element.text is "325.5" and the rest
is the comment's tail.  The value is "325.589699", as the schema sees it.
"""

from __future__ import annotations


def has_fields(element) -> bool:
    """Whether element holds other elements: comments do not count."""
    return any(isinstance(child.tag, str) for child in element)


def own_text(element) -> str:
    """element's own text: its text and the text after each comment or
    processing instruction in it, not the text of the elements it holds."""
    parts = [element.text or ""]
    for child in element:
        if not isinstance(child.tag, str):
            parts.append(child.tail or "")
    return "".join(parts)
