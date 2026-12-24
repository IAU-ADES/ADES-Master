"""The text of an XML element, as ADES means it.

element.text stops at the first comment.  In <ra>325.5<!-- note -->89699</ra>
it is "325.5", but the value is "325.589699", as the schema reads it.
"""


def has_fields(element) -> bool:
    """True if element holds other elements.  Comments do not count."""
    return len(element) > 0 and element.find("*") is not None


def own_text(element) -> str:
    """All the text of element, without the text of the elements in it."""
    if len(element) == 0:
        return element.text or ""
    return "".join(element.xpath("text()"))
