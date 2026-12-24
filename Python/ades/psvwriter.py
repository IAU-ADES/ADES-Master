"""Write an ADES XML tree as PSV.

PSVWriter is the code of xmltopsv.  It keeps its state in the writer
object, not in module globals, so several threads can convert at the
same time.  xmltopsv.xmltopsv() and AdesDocument.to_psv() both use it.
It writes exactly what xmltopsv has always written.

    lines = []
    PSVWriter().write(tree.getroot(), lines.append)

It raises the same errors as xmltopsv.  It raises RuntimeError for a
document that PSV cannot hold (an unknown record type, or record types
mixed in one obsData), and for a value that its layout cannot place.
Its known defects raise other errors (see tests/test_library_hazards.py).
When an error is raised, writer.element is the element being written.

AdesDocument.to_psv() uses PSVWriter(strict=True).  It writes the same
text, but it raises RuntimeError for anything that PSV would lose or
garble.  xmltopsv drops or garbles these things.  It also aligns a column
by the field's type in adesmaster.xml, not by a "." in its first value
(see Strictness, below).
"""

from __future__ import annotations

import functools
from typing import Callable, Dict, FrozenSet, List, Optional

from ades import adesutility
from ades._xmltext import has_fields, own_text
from ades.adesutility import applyPaddingAndJustification

# The XSD types whose values are numbers.  PSV aligns these values on
# their decimal point.
_NUMERIC_BASES = frozenset(
    "xsd:" + name for name in (
        "decimal", "double", "float", "integer", "int", "long", "short",
        "positiveInteger", "nonNegativeInteger", "negativeInteger",
        "nonPositiveInteger", "unsignedInt", "unsignedLong", "unsignedShort"))


@functools.lru_cache(maxsize=None)
def numeric_fields(master: str) -> FrozenSet[str]:
    """ the elements of the ADES master file master whose type is a
        number, that is, a type that comes from an XSD number type,
        directly or through restrictions
    """
    tree = adesutility.readXML(master)
    bases = {}
    for simple in tree.iter("simpletype"):
        restriction = simple.find("restriction")
        bases[simple.get("name")] = restriction.get("base") if restriction is not None else None

    def numeric(type_name, seen=()):
        if type_name in _NUMERIC_BASES:
            return True
        if type_name not in bases or type_name in seen:
            return False   # a union, a complex type, a string, or a loop
        return numeric(bases[type_name], seen + (type_name,))

    return frozenset(element.get("name") for element in tree.iter("element")
                     if element.get("name") and numeric(element.get("type")))


class PSVWriter(object):
   """ PSVWriter writes ADES XML trees as PSV, one line at a time.

       Strictness.  strict=False works exactly like xmltopsv, with its
       defects.  strict=True writes the same lines, but it:

       - skips XML comments, because PSV has no place for them (xmltopsv
         fails on them);
       - refuses what PSV cannot hold, and does not drop it: an attribute
         (other than the version of <ades>), a field that holds other
         elements (such as localUse with content), an obsContext with more
         levels than its sections and their fields, and an obsBlock with
         no records (its context would join the next block's context);
       - refuses a field named twice in a record (xmltopsv keeps the last
         value);
       - refuses a value that PSV cannot delimit: a field with "|", or any
         value with a line break;
       - refuses an <ades> element with no version (xmltopsv raises
         KeyError);
       - aligns a column on its decimal point only for fields whose type in
         adesmaster.xml is a number.  xmltopsv does this for any field
         whose first value has a ".", and then refuses text with more than one
         (a ref "Ann. Dearborn Obs. 4, 11, 9", a trkSub "c4d.410843.40.276").
   """

   def __init__(self, strict=False):
      (self.allowedElementDict, self.requiredElementDict, self.psvFormatDict) = \
         adesutility.getAdesTables()
      self.allowedObsDataSet = set(self.allowedElementDict['obsData'])
      self.allowedObsBlockSet = set(self.allowedElementDict['obsBlock'])
      self.allowedAdesSet = set(self.allowedElementDict['ades'])
      self.strict = strict
      self.numericFields = numeric_fields(adesutility.adesmaster) if strict else None
      self.emit = None           # called with each line, without its newline
      self.element = None        # the element being written
      self.dataDicts = []        # the records waiting to be written
      self.headerInfo = None     # [name, width, fmt, dpos, seen] of each field
      self.headerDict = None     # name -> its headerInfo item
      self.psvList = None        # the fields of the default PSV format

   def write(self, root, emit: Callable[[str], None]) -> None:
      """ write(root, emit) writes the tree under the <ades> element
          root, calling emit with each line
      """
      self.emit = emit
      self.processAdesElement(root)

   def _children(self, element):
      if self.strict:
         return [child for child in element if isinstance(child.tag, str)]
      return list(element)

   def _refuse(self, element, message):
      self.element = element
      raise RuntimeError(message)

   def _checkAttributes(self, element, allowed=()):
      extra = sorted(name for name in element.attrib if name not in allowed)
      if extra:
         self._refuse(element, "PSV has no place for the attribute{} {} of <{}>".format(
            "s" if len(extra) > 1 else "", ", ".join(extra), element.tag))

   def _checkLine(self, element, text):
      text = text.strip()   # the written text (the own text of an XML section is only indentation)
      if "\n" in text or "\r" in text:
         self._refuse(element, "a line break in <{}> would break the PSV line".format(element.tag))

   def _tagText(self, element):
      """ (tag, text) of an element, with the text stripped.  When strict,
          the text is all of its own text, also after a comment in it
          (<ra>325.5<!-- -->89699</ra> is 325.589699).  In xmltopsv, as
          before, the text stops at the first comment.
      """
      if self.strict:
         return (element.tag, own_text(element).strip())
      return adesutility.getElementTagText(element)

   def _checkRecord(self, element):
      """ refuse what a PSV row cannot hold without losing part of it """
      self._checkAttributes(element)
      seen = set()
      for child in self._children(element):
         self._checkAttributes(child)
         if has_fields(child):
            self._refuse(child, "PSV has no place for the elements inside <{}>".format(child.tag))
         if child.tag in seen:
            self._refuse(child, "<{}> names the field {} twice; PSV keeps one value".format(
               element.tag, child.tag))
         seen.add(child.tag)
         text = own_text(child).strip()
         self._checkLine(child, text)
         if "|" in text:
            self._refuse(child, "a \"|\" in <{}> would split the PSV field".format(child.tag))

   def _decimalColumn(self, name, value):
      """ whether a column that is not in the default PSV format is
          aligned on its decimal point.  xmltopsv decides by the first
          value.  When strict, the field's type decides.
      """
      if self.strict:
         return name in self.numericFields and '.' in value
      return '.' in value

   def processDataElement(self, first, element):
      self.element = element
      if self.strict:
         self._checkRecord(element)
         self.element = element
      subDict = {}
      for i in self._children(element):
         (childtag, childtext) = self._tagText(i)
         if childtext:      # add to dict if child has text -- this excludes localUse
                            # because localUse has no text
            subDict[childtag] = childtext

      #
      # see if we already have a header for the type
      #
      if first:
        #
        # name, width, length, and justification
        #
        self.headerInfo = []
        self.headerDict = {}
        tag = element.tag
        self.psvList = []
        #
        # headerItem entries are:
        #
        #             [name   width     fmt   dpos  seen]
        #  headerItem[0]: name of the field
        #  headerItem[1]: width of the field (may expand)
        #  headerItem[2]: fmt is 'L', 'R', or 'D'
        #  headerItem[3]: dpos the decimal point location for 'D' (integer)
        #  headerItem[4]:  True/False, whether this has been seen.  Only
        #                  headerItems from the psvList may have seen=False,
        #                  since the other are geneerated when seen.
        #
        for j in self.psvFormatDict[tag]:
          #             [name   width     fmt   dpos  seen]
          self.psvList.append(j[0])  # keep for adding other elements
          headerItem = [ j[0], int(j[1]), j[2], j[3], False ]
          self.headerInfo.append(headerItem)
          self.headerDict[j[0]] = headerItem # reference semantics is your friend

        #
        # adjust lengths if header doesn't fit
        #
        for headerItem in self.headerInfo:
           if len(headerItem[0]) > headerItem[1]: # too wide
             headerItem[1] = len(headerItem[0])

        #
        # add in the rest of the allowed elements between notes and remarks
        #
        for j in self.allowedElementDict[tag]:  # allowed elements
           if j not in self.psvList:      # not already in list
               #
               # Insert before "remarks", which is the last item
               #
               headerItem = [j, len(j), 'R', 0, False ]
               self.headerInfo.insert(-1, headerItem)
               self.headerDict[j] = headerItem

        self.dataDicts = []  # store subDicts

      for i in subDict:  # now adjust headerInfo
         if i in self.headerDict:  # apply justification and extend if needed
            headerItem = self.headerDict[i]  # reference semantics means update headerInfo
            #
            # if not in psvList and not seen and just == 'R' or 'L' then maybe adjust
            #
            if not (headerItem[0] in self.psvList) and not headerItem[4] and headerItem[2] in 'RL':
               #
               # justification is unchanged unless there is a '.' character.
               # This heuristic is not fool-proof but works for our
               # typical cases.
               just = headerItem[2]
               n = 0
               if self._decimalColumn(i, subDict[i]):  # set D<n> from the '.'
                  n = subDict[i].index('.') + 1
                  just = 'D'
               headerItem[2] = just
               headerItem[3] = n

            headerItem[4] = True # this has been seen
            (stemp, width, dposnew) = applyPaddingAndJustification(subDict[i],
                                                                   headerItem[1],
                                                                   headerItem[2],
                                                                   headerItem[3])
            headerItem[1] = width
            headerItem[3] = dposnew
         else: # not seen -- insert before "remarks" which is last item -- should not happen now
            #
            # length is max of len(i) and len(subDict[i])
            #
            l = len(subDict[i])
            if l < len(i):
              l = len(i)

            #
            # justification is 'R' unless there is a '.' character.
            # This heuristic is not fool-proof but works for our
            # typical cases.
            just = 'R'
            n = 0
            if self._decimalColumn(i, subDict[i]):  # set D<n> from the '.'
               n = subDict[i].index('.') + 1
               just = 'D'

            #
            # Insert before "remarks", which is the last item
            #
            # This has just been seen, so the last item is True
            #
            headerItem = [i, l, just, n, True ]
            self.headerInfo.insert(-1, headerItem)
            self.headerDict[i] = headerItem

      self.dataDicts.append(subDict) # add to the list

   def processObsBlock(self, element):
      first = True
      if self.strict:
         self._checkAttributes(element)
         records = [r for d in self._children(element) if d.tag == "obsData"
                    for r in self._children(d)]
         if not records:
            self._refuse(element, "an obsBlock with no records cannot be written as PSV: "
                                  "its context would join the next block's")
      for child in self._children(element):
         tag = child.tag

         if tag not in self.allowedObsBlockSet:
           self.element = child
           raise RuntimeError("Cannot have tag " + tag + " in obsBlock");

         elif tag == "obsContext":
           self.processObsContext(child)

         elif tag == "obsData": # an empty obsData is not allowed in PSV
            if self.strict:
               self._checkAttributes(child)
            for grandchild in self._children(child):
               tag = grandchild.tag
               if first:
                  obsDataType = tag
                  if tag not in self.allowedObsDataSet:
                     self.element = grandchild
                     raise RuntimeError("Cannot have tag " + tag + " in obsData");
               elif tag != obsDataType:
                  self.element = grandchild
                  raise RuntimeError("Cannot mix tag " + tag + " with tag " +
                                     obsDataType + "in obsData")
               self.processDataElement(first, grandchild)
               first = False

   def processAdesElement(self, element):
      """ processAdesElement (element)

          Inputs:
             element:  element of a tree

      """
      self.element = element
      if element.tag != "ades":
         raise RuntimeError("Root element must be ades for PSV conversion");
      if self.strict:
         if 'version' not in element.attrib:
            self._refuse(element, "the <ades> element has no version")
         self._checkAttributes(element, allowed=('version',))
         self.element = element

      self.dataDicts = []   # printDataDicts won't print anything if empty
      lastDataTagType = None  # logic here is to print the dataDict when
                              # the next block is found.
      #
      # write header with same version found in XML input
      #
      ades_ver = element.attrib['version'];
      sline = "# version=" + ades_ver
      self.emit(sline)

      for child in self._children(element):
         tag = child.tag
         if tag not in self.allowedAdesSet:
            self.element = child
            raise RuntimeError("tag " + tag + " not allowend in ades")

         if tag == "obsBlock":
            self.printDataDicts()
            lastDataTagType = None
            self.processObsBlock(child)  # do not print data dicts inside
            lastDataTagType = tag

         else: # must be allowed non-obsBlock data element
           if tag != lastDataTagType:
             self.printDataDicts()
             lastDataTagType = tag
             first = True;
           self.processDataElement(first, child)
           first = False

      self.printDataDicts()   # push out the last one

   def printDataDicts(self):
      if (self.dataDicts):  # don't print anything if no entries ([])
         #
         # first print headers
         #
         first = True
         sline = ''
         for headerItem in self.headerInfo:
            if headerItem[4]:  # don't print if not seen ever
               if not first:
                  sline += '|'
               first = False
               (stemp, w, dposnew) = applyPaddingAndJustification(headerItem[0],
                                                                  headerItem[1],
                                                                  'L',
                                                                   0)
               sline +=  stemp
         sline = sline.rstrip()  # remove trailing whitespace from remarks
         self.emit(sline)
         #
         # now print data records
         #
         for subDict in self.dataDicts :
           sline = ''
           first = True
           for headerItem in self.headerInfo:
             if headerItem[4]:  # don't print if not seen ever
               if not first:
                  sline += '|'
               first = False
               if headerItem[0] in subDict:
                 (stemp, w, dposnew) = applyPaddingAndJustification(subDict[headerItem[0]],
                                                                    headerItem[1],
                                                                    headerItem[2],
                                                                    headerItem[3])
               else:
                 stemp = headerItem[1] * ' '  # blanks
               sline +=  stemp
           sline = sline.rstrip()  # remove trailing whitespace from remarks
           self.emit(sline)

   def processObsContext(self, element):
     if self.strict:
        self._checkAttributes(element)
        for section in self._children(element):
           self._checkAttributes(section)
           self._checkLine(section, own_text(section))
           for field in self._children(section):
              self._checkAttributes(field)
              self._checkLine(field, own_text(field))
              if has_fields(field):
                 self._refuse(field, "PSV has no place for the elements inside <{}>"
                                     .format(field.tag))
     for i in self._children(element):
       self.element = i
       (tag, text) = self._tagText(i)
       # check for tag being allowed
       sline = "# " + tag + ' ' + text
       sline = sline.rstrip() # remove trailing whitespace
       self.emit(sline)
       for j in self._children(i):
         (childtag, childtext) = self._tagText(j)
         # check for tag being allowed
         sline = "! " + childtag + ' ' + childtext
         sline = sline.rstrip() # remove trailing whitespace
         self.emit(sline)
