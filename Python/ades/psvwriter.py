"""Write an ADES XML tree as PSV.

This is the code of xmltopsv.  It keeps its state in a PSVWriter, not in
module globals, so several threads can use it at the same time.

    lines = []
    PSVWriter().write(tree.getroot(), lines.append)
"""

import functools
import re

from ades import adesutility
from ades._treewriter import TreeWriter
from ades._xmltext import has_fields, own_text
from ades.adesutility import applyPaddingAndJustification


@functools.lru_cache(maxsize=None)
def numeric_fields():
   """ the fields whose type in adesmaster.xml is a number """
   master = adesutility.readXML(adesutility.adesmaster)
   bases = {simple.get("name"): simple.xpath("string(restriction/@base)")
            for simple in master.iter("simpletype")}

   def numeric(name):
      while name in bases:
         name = bases[name]
      return name in ("xsd:decimal", "xsd:double", "xsd:integer", "xsd:positiveInteger")

   return frozenset(e.get("name") for e in master.iter("element") if numeric(e.get("type")))


class Column(object):
   """ one field of the current PSV header """

   def __init__(self, name, width=0, fmt='R', dpos=0, fixed=False):
      self.name = name
      self.width = max(int(width), len(name))   # may expand
      self.fmt = fmt         # 'L', 'R', or 'D'
      self.dpos = dpos       # the decimal point location for 'D'
      self.fixed = fixed     # True if the default PSV format gives fmt
      self.seen = False      # True if a record has the field


class PSVWriter(TreeWriter):
   """ PSVWriter writes ADES XML trees as PSV, one line at a time.

       strict=False writes exactly what xmltopsv has always written, and
       raises the same errors.

       strict=True, for AdesDocument.to_psv(), writes the same lines, but:
       - it raises RuntimeError for anything that PSV would lose or garble
         (see _check);
       - it aligns a new column on its decimal point if the field's type is
         a number.  xmltopsv does so if the first value has a ".", and then
         fails on text with several, such as a ref "Obs. 4, 11, 9. Ed."
   """

   notAllowed = " not allowend in ades"   # this message of xmltopsv stays as it was
   columns = {}   # name -> Column, for the current header.  The last is "remarks"

   def start(self, root):
      if self.strict:
         self._check(root)
      self.emit("# version=" + root.attrib['version'])

   def _check(self, root):
      """ refuse what PSV cannot hold """
      if 'version' not in root.attrib:
         self._fail(root, "the <ades> element has no version")
      for element in root.iter("*"):
         extra = [name for name in element.attrib if element is not root or name != 'version']
         if extra:
            self._fail(element, "PSV has no place for the attribute {} of <{}>".format(
               ", ".join(extra), element.tag))
         if re.search('[\r\n]', own_text(element).strip()):
            self._fail(element, "a line break in <{}> would break the PSV line".format(element.tag))
      for block in root.iterfind("obsBlock"):
         if block.find("obsData/*") is None:  # its context would join the next block's
            self._fail(block, "PSV cannot hold an obsBlock with no records")
      for record in root.xpath("*[not(self::obsBlock)] | obsBlock/obsData/*"):
         if record.tag not in self.formats:
            self._fail(record, "PSV has no format for <{}> records".format(record.tag))
         names = set()
         for field in record.iterchildren("*"):
            if field.tag in names:
               self._fail(field, "<{}> names the field {} twice".format(record.tag, field.tag))
            names.add(field.tag)
            if '|' in own_text(field):
               self._fail(field, "a \"|\" in <{}> would split the PSV field".format(field.tag))
      for field in root.xpath("obsBlock/obsData/*/* | *[not(self::obsBlock)]/*"
                              " | obsBlock/obsContext/*/*"):
         if has_fields(field):
            self._fail(field, "PSV has no place for the elements inside <{}>".format(field.tag))

   def processObsContext(self, element):
      for section in self._children(element):
         self._contextLine("# ", section)
         for field in self._children(section):
            self._contextLine("! ", field)

   def _contextLine(self, marker, element):
      (tag, text) = self._tagText(element)
      self.emit((marker + tag + ' ' + text).rstrip())

   def processDataElement(self, first, element):
      """ keeps a record for printDataDicts(), and adjusts the columns to
          it.  first is True for the first record under a header """
      self.element = element
      fields = self._fields(element)
      if first:
         self.dataDicts = []
         self.columns = {name: Column(name, width, fmt, dpos, fixed=True)
                         for (name, width, fmt, dpos) in self.formats[element.tag]}
         for name in self.allowed[element.tag]:
            self._addColumn(name)
      for name, text in fields.items():
         self._addColumn(name)
         column = self.columns[name]
         if not (column.fixed or column.seen) and '.' in text and (
               not self.strict or name in numeric_fields()):
            column.fmt = 'D'
            column.dpos = text.index('.') + 1
         column.seen = True
         (_, column.width, column.dpos) = applyPaddingAndJustification(
            text, column.width, column.fmt, column.dpos)
      self.dataDicts.append(fields)

   def _addColumn(self, name):
      """ adds a column before the last one, "remarks", if it is new """
      if name not in self.columns:
         last, remarks = self.columns.popitem()
         self.columns[name] = Column(name)
         self.columns[last] = remarks

   def printDataDicts(self):
      """ writes the header and the records that processDataElement() kept """
      if not self.dataDicts:
         return
      columns = [column for column in self.columns.values() if column.seen]
      self._row(applyPaddingAndJustification(c.name, c.width, 'L')[0] for c in columns)
      for fields in self.dataDicts:
         self._row(applyPaddingAndJustification(fields[c.name], c.width, c.fmt, c.dpos)[0]
                   if c.name in fields else c.width * ' ' for c in columns)

   def _row(self, cells):
      self.emit('|'.join(cells).rstrip())
