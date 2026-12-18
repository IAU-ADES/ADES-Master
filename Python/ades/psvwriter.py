"""Write an ADES XML tree as PSV.

PSVWriter is the code of xmltopsv, with its state in the writer rather
than in module globals, so that conversions can run at once in several
threads.  xmltopsv.xmltopsv() and AdesDocument.to_psv() both use it, and
it writes exactly what xmltopsv has always written.

    lines = []
    PSVWriter().write(tree.getroot(), lines.append)

Errors are what xmltopsv raises: a RuntimeError for a document PSV cannot
hold (an unknown record type, record types mixed in one obsData), and for
values its layout cannot place; and others for its known defects
(tests/test_library_hazards.py).  writer.element is the element being
written when one is raised.
"""

from __future__ import annotations

from typing import Callable, Dict, List, Optional

from ades import adesutility
from ades.adesutility import applyPaddingAndJustification


class PSVWriter(object):
   """ PSVWriter writes ADES XML trees as PSV, one line at a time.

       ignore_comments skips XML comments, which xmltopsv fails on
       (a known defect it keeps); to_psv() ignores them, as PSV has no
       place for them.
   """

   def __init__(self, ignore_comments=False):
      (self.allowedElementDict, self.requiredElementDict, self.psvFormatDict) = \
         adesutility.getAdesTables()
      self.allowedObsDataSet = set(self.allowedElementDict['obsData'])
      self.allowedObsBlockSet = set(self.allowedElementDict['obsBlock'])
      self.allowedAdesSet = set(self.allowedElementDict['ades'])
      self.ignore_comments = ignore_comments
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
      if self.ignore_comments:
         return [child for child in element if isinstance(child.tag, str)]
      return list(element)

   def processDataElement(self, first, element):
      self.element = element
      subDict = {}
      for i in self._children(element):
         (childtag, childtext) = adesutility.getElementTagText(i)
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
               try:  # check for '.' and set D<n> using it
                  n = subDict[i].index('.') + 1
                  just = 'D'
               except:
                  pass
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
            try:  # check for '.' and set D<n> using it
               n = subDict[i].index('.') + 1
               just = 'D'
            except:
               pass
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
      for child in self._children(element):
         tag = child.tag

         if tag not in self.allowedObsBlockSet:
           self.element = child
           raise RuntimeError("Cannot have tag " + tag + " in obsBlock");

         elif tag == "obsContext":
           self.processObsContext(child)

         elif tag == "obsData": # an empty obsData is not allowed in PSV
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
     for i in self._children(element):
       self.element = i
       (tag, text) = adesutility.getElementTagText(i)
       # check for tag being allowed
       sline = "# " + tag + ' ' + text
       sline = sline.rstrip() # remove trailing whitespace
       self.emit(sline)
       for j in self._children(i):
         (childtag, childtext) = adesutility.getElementTagText(j)
         # check for tag being allowed
         sline = "! " + childtag + ' ' + childtext
         sline = sline.rstrip() # remove trailing whitespace
         self.emit(sline)
