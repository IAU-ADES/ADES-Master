"""TreeWriter: what PSVWriter and Obs80Writer share, the walk through an ADES tree."""

from ades import adesutility
from ades._xmltext import own_text


class TreeWriter(object):
   """ Writes ADES XML trees as text, one line at a time.  A subclass has
       processObsContext(), processDataElement() and printDataDicts().

       strict=False works as the old converter modules do.  strict=True
       skips XML comments, and reads a value with a comment in it whole.
   """

   notAllowed = " not allowed in ades"

   def __init__(self, strict=False):
      self.allowed, _, self.formats = adesutility.getAdesTables()
      self.strict = strict
      self.emit = None        # called with each line, without its newline
      self.element = None     # the element being written, or with the error
      self.dataDicts = []     # the records waiting to be written

   def write(self, root, emit):
      """ writes the tree under the <ades> element root.  It calls emit with each line """
      self.emit = emit
      self.processAdesElement(root)

   def _fail(self, element, message):
      self.element = element
      raise RuntimeError(message)

   def _children(self, element):
      return element.iterchildren("*") if self.strict else element

   def _tagText(self, element):
      if self.strict:
         return (element.tag, own_text(element).strip())
      return adesutility.getElementTagText(element)

   def _fields(self, element):
      """ {name: text}, without the fields that have no text, such as localUse """
      return {tag: text for (tag, text) in map(self._tagText, self._children(element)) if text}

   def processAdesElement(self, element):
      if element.tag != "ades":
         self._fail(element, "Root element must be ades for PSV conversion")
      self.dataDicts = []
      self.start(element)
      lastTag = None
      for child in self._children(element):
         tag = child.tag
         if tag not in self.allowed['ades']:
            self._fail(child, "tag " + tag + self.notAllowed)
         if tag == "obsBlock":
            self.printDataDicts()
            self.processObsBlock(child)  # printDataDicts() writes its records later
         else:                           # a record outside an obsBlock
            if tag != lastTag:
               self.printDataDicts()
            self.processDataElement(tag != lastTag, child)
         lastTag = tag
      self.printDataDicts()

   def start(self, root):
      """ writes the first lines """

   def processObsBlock(self, element):
      obsDataType = None
      for child in self._children(element):
         tag = child.tag
         if tag not in self.allowed['obsBlock']:
            self._fail(child, "Cannot have tag " + tag + " in obsBlock")
         elif tag == "obsContext":
            self.processObsContext(child)
         elif tag == "obsData":
            for record in self._children(child):
               tag = record.tag
               first = obsDataType is None
               if first:
                  obsDataType = tag
                  if tag not in self.allowed['obsData']:
                     self._fail(record, "Cannot have tag " + tag + " in obsData")
               elif tag != obsDataType:
                  self._fail(record, "Cannot mix tag " + tag + " with tag " +
                             obsDataType + "in obsData")
               self.processDataElement(first, record)
