#!/usr/bin/env python3
#
# __future__ imports for Python 3 compliance in Python 2
# 
from __future__ import absolute_import, division, print_function
from __future__ import unicode_literals
#
# end of __future__ imports
#

import sys
import re
import io
import argparse
#

#
# sys.argv[1]: input psv file
# sys.argv[2]: output xml file
# sys.argv[3]: input psv file encoding if not utf-8
# sys.argv[4]: output xml file encoding if not utf-8
# example: ./psvtoxml.py <psv file> <xml file>
#
import sys

from ades import adesutility
from ades import convertutility
from ades.errors import AdesError


def __getattr__(name):
   """ allowedElementDict, requiredElementDict and psvFormatDict were
       module variables that loaded at import.  Now they load on first use
   """
   tables = ('allowedElementDict', 'requiredElementDict', 'psvFormatDict')
   if name in tables:
      return adesutility.getAdesTables()[tables.index(name)]
   raise AttributeError("module " + repr(__name__) + " has no attribute " + repr(name))



#
# PSV file BNF:
#
#   This is very permissive.  Checks will be done on the
#   resulting xml with an xslt validator
#
#   blank line
#   TopHeaderine     = # <level 1 xml thing>
#   SecondHeader  = ! <level 2 xml thing>
#   KeywordRecord = <any line containing only xml element names>
#   DataRecord    = <any other line>
#
#   blank lines are ignored
#   leading and trailing whitespace is ignored
#


#
# header sections are a set of lines starting with
# either '#' or '!'.  The lines starting with
# '#' are xml level 1 lines and the lines starting
# with '!' are xml level 2 lines.
#
#   # observers
#   ! name P. Villa
#   ! name F. Madero
#   # telescope


#
# Enum of PSV lines.  This is really an enum type but using
# strings helps debugging in Python and helps detect using
# the wrong type (since it can't be confused with a STATE
# and all comparisons can copies are by address in Python)
#
TOP_HEADER_LINE = 'TopHeaderLine'
SECOND_HEADER_LINE = 'SecondHeaderLine'
KEYWORD_RECORD_LINE = 'KeywordRecordLine'
DATA_RECORD_LINE = 'DataRecordLine'
#
# Enum of PSV States.  This is really an enum type but using
# strings helps debugging in Python and helps detect using
# the wrong type (since it can't be confused with a LINE
# and all comparisons can copies are by address in Python)
#
EMPTY_STATE = 'EntryState'                  # beginning and after errors
OBSCONTEXT_STATE = 'ObsContextState'        # open # line ready to add ! lines
FIRST_OBSDATA_STATE = 'FirstObsDataState'   # ready to write header and element in obsBlock
OBSDATA_STATE = 'ObsDataState'              # ready to element in obsBlock
FIRST_DATA_STATE = 'FirstDataState'         # outside obsBlock
DATA_STATE = 'DataState'                    # outside obsBLock
#
# create regular expression matching a string with no
# character other than [A-Za-z_]. The first character
# of all keywords must match this set.  That means
# we don't have any strange characters in keywords
#
allAlpha = re.compile("^[A-Za-z_]*$")

def headerFields(l):
    """ returns [<name>, <rest of line>] for a '#' or '!' header line l """
    fields = l[1:].split(None, 1)
    if not fields:
       raise RuntimeError("'" + l[:1] + "' line has no element name")
    return fields


def parsePSVLine(line):
    """ parsePSVLine classifies the PSV lines into 
          blank line:
            returns None
          TopHeader:
            returns (TOP_HEADER_LINE, [<name>, <reast of line>])
          SecondHeader:
            returns (SECOND_HEADER_LINE, [<name>, <reast of line>])
          KeywordRecord:
            returns (KEYWORD_RECORD_LINE, [<fields>, tag])
          DataRecord:
            returns (DATA_RECORD_LINE, [<fields>])
    """
    (allowedElementDict, requiredElementDict, psvFormatDict) = adesutility.getAdesTables()
    l = line.strip()  # strip leading and trailing whitespace

    if len(l) == 0:              # empty ines
       return None

    if l[:1] == '#':             # TopHeaderLine starts with '#' character
       return (TOP_HEADER_LINE, headerFields(l))

    if l[:1] == '!':             # SecondHeaderLine starts with '!' character
       return (SECOND_HEADER_LINE, headerFields(l))

                                 # pipe-separated fields with leading
                                 # and trailing whitespace removed
    fields = [ a.strip() for a in l.split('|') ]

                                 # Must be keyword header or data line
                                 # Classify using the requirement that 
                                 # all xml element names must start with
                                 # letters or an underscore (like C identifiers)
                                 #
                                 # note obsTime, a required field, must start
                                 # with a digit, so all valid keyword and data
                                 # lines may be distingusished this way
                                 #
                                 # The above is subtle because it only works
                                 # since obsTime is alwyas required.  This is
                                 # a hard-coded requirement on the ades standard
                                 #

    #if fields[:1] == ["permID"]: # If so, must be header not data.  This is a less
                                  # subtle way of distinguishing, but sometimes the
                                  # permID fields are all blank.  
                                  #

    firstChars = ''.join([ x[:1] for x in fields])  # first characgter from all fields
    if allAlpha.match(firstChars): # If so, must be header not data.  
       #
       # first determine the type tag and append to fields
       #
       #
       # the tag is identified from elements in header
       #   It is identified by the fields it contains
       #   It must match all the required elements and
       #   have no extra elements for 'optical', 'offset', 
       #   'occultation' or 'radar' -- these are the allowed 
       #   under 'obsBlock'
       #
       #  Need to check if no match occurs (None flags this)
       #
       s = set(fields)
       tag = None
       for possible in allowedElementDict['ades']:
          #
          # obsBlock is in this list but will never match
          #
          # no extra but all required elements must in s
          #
          if (s.issubset(allowedElementDict[possible]) and
              s.issuperset(requiredElementDict[possible])):
                tag = possible
       if (not tag):
          #
          # Provide actionable diagnostics:
          #  - If there are unrecognized element names in the header, list them.
          #  - Otherwise, show which required fields are missing for each possible
          #    obsBlock record type.
          #
          possible_tags = [p for p in allowedElementDict['ades']
                           if p in allowedElementDict and p in requiredElementDict]

          allowed_union = set()
          for ptag in possible_tags:
             allowed_union |= set(allowedElementDict[ptag])

          unknown = sorted([f for f in s if f and (f not in allowed_union)])
          if unknown:
             raise RuntimeError("No matching header type; unrecognized header field(s): "
                                + ", ".join(unknown))

          # All fields are known ADES elements, but the set doesn't match any type.
          missing_by_type = []
          for ptag in possible_tags:
             missing = sorted(list(set(requiredElementDict[ptag]) - s))
             extra = sorted(list(s - set(allowedElementDict[ptag])))
             if missing or extra:
                parts = []
                if missing:
                   parts.append("missing required: " + ", ".join(missing))
                if extra:
                   parts.append("extra: " + ", ".join(extra))
                missing_by_type.append(ptag + " (" + "; ".join(parts) + ")")

          msg = ("No matching header type; header fields are valid ADES elements, "
                 "but do not satisfy any obsBlock record type")
          if missing_by_type:
             msg += "; candidates: " + " | ".join(missing_by_type)
          raise RuntimeError(msg)

       fields.append(tag) # the last one is the tag

       return (KEYWORD_RECORD_LINE, fields)
    else:                          # if not header record, must be data
       return (DATA_RECORD_LINE, fields)



#
# State machine
#
# A PSVParser object holds the parser state: the element stack, the
# current keyword header and the line number.  Each conversion uses a
# new PSVParser, so one process can call psvtoxml() many times.
#
# The parser calls each action as action(parser, state, nextState, record,
# fields).  The action returns the next state.
#

class PSVParser(object):
   """ PSVParser converts PSV lines into an ADES XML tree.

       Pass the lines of one PSV file to feed(), one at a time.  Then
       call finish() to get the tree.  On an error, it raises
       ades.AdesError.  Its line attribute is the number of the PSV line
       with the error.

       If sourceMap is a dict, the parser records elements of the tree in
       it, each mapped to the PSV line it came from.  It records the root,
       the obsBlock and obsContext elements and their contents, and every
       record.  It does not record the fields of a record: they use the
       line of the record.

       If headerLines is a dict, the parser maps every record in it to the
       line of the keyword header that names its fields.

       The parser always refuses a keyword header that names a field
       twice: one value would overwrite the other (issue #106).

       With strict, the parser also refuses a keyword header with no data
       rows at the end of the file.  Without strict, it drops that header.
       psvtoxml does not use strict, so that its behaviour stays the same.
   """

   def __init__(self, sourceMap=None, headerLines=None, strict=False):
      self.sourceMap = sourceMap
      self.headerLines = headerLines
      self.strict = strict
      self._reset()

   def _reset(self):
      self.state = EMPTY_STATE
      self.stack = None          # ElementStack, created from the version line
      self.headerType = None     # record type of the current keyword header
      self.headerVals = []       # field names of the current keyword header
      self.headerLine = None     # line of the current keyword header
      self.lineNumber = 0

   def feed(self, line):
      """ feed(line) parses the next line of the PSV file """
      self.lineNumber += 1
      if self.stack is not None:
         self.stack.line = self.lineNumber
      try:
         self._parse(line)
      except AdesError as e:
         if e.line is None:
            e.line = self.lineNumber
         raise
      except RuntimeError as e:  # parsePSVLine and ElementStack raise these
         raise AdesError(str(e), line=self.lineNumber) from e
      except ValueError as e:
         # lxml refuses some things that the line would add to the tree:
         # an invalid element name ("# 123bad"), or text with characters
         # that XML does not allow (control characters, unpaired surrogates)
         raise AdesError(str(e), line=self.lineNumber) from e

   def finish(self):
      """ finish() returns the XML tree and resets the parser """
      if self.stack is None:
         raise AdesError("PSV file is empty; " + VERSION_LINE_MESSAGE)
      if self.strict and self.state in (FIRST_DATA_STATE, FIRST_OBSDATA_STATE):
         raise AdesError("keyword header has no data rows", line=self.headerLine)
      treeTop = self.stack.takeTreeAndClear()
      self._reset()
      return treeTop

   def _parse(self, line):
      parsedLine = parsePSVLine(line)

      if not parsedLine:  # ignore blank lines
         return

      #
      # first non-blank line must be "#version=2017"
      #
      # stuff the attribute into the first node here as well
      # so we can have all this in one place if we want to
      # find things in the future.
      #
      if self.stack is None:
         l = line.split('=')
         if len(l) != 2:
            raise AdesError(VERSION_LINE_MESSAGE)
         #
         # strip all white space
         #
         if (''.join(l[0].split()) != '#version'):
            raise AdesError(VERSION_LINE_MESSAGE)
         version_id = ''.join(l[1].split())
         # root node has no text or tail and one attribute
         self.stack = adesutility.ElementStack('ades', None, {'version': version_id})
         if self.sourceMap is not None:
            self.stack.sourceMap = self.sourceMap
            self.stack.line = self.lineNumber
            self.stack._noteSource(self.stack.elementStack[0])
         return

      record = parsedLine[0]
      (nextState, action) = stateTransitions[self.state][record]
      fields = parsedLine[1]
      if record == KEYWORD_RECORD_LINE:
         names = fields[:-1]  # the last is the record type
         twice = sorted({name for name in names if names.count(name) > 1})
         if twice:
            raise AdesError("keyword header names a field more than once: "
                            + ", ".join(twice))
         self.headerLine = self.lineNumber
      self.state = action(self, self.state, nextState, record, fields)


VERSION_LINE_MESSAGE = "first line of PSV must specify version, e.g., '#version=2017'"


#
# Backward compatibility: do not remove.
#
# Before PSVParser, code parsed a PSV file by calling parsePSV(line) for
# each line.  The parser state was in the module variables below.  Code
# outside this package may still do this, so we keep these names as thin
# wrappers.  parsePSV passes each line to one shared PSVParser.  It starts
# a new PSVParser when firstLine is set to True.  As before, two threads
# must not use them at the same time.  New code should use PSVParser, or
# ades.read().  tests/test_legacy_names.py checks that both give the same
# tree.
#
firstLine = True
state = EMPTY_STATE
stack = None
headerVals = []
lineNumber = 0
_legacyParser = None

def parsePSV(parsedPSVLine):
   """ parsePSV(line) parses the next line of a PSV file, as it did before
       PSVParser.  Set firstLine = True before the first line of each file.
       At the end, get the tree with stack.takeTreeAndClear().
   """
   global firstLine, state, stack, headerVals, lineNumber, _legacyParser
   if firstLine or _legacyParser is None:
      firstLine = False
      _legacyParser = PSVParser()
   try:
      _legacyParser.feed(parsedPSVLine)
   finally:
      state = _legacyParser.state
      stack = _legacyParser.stack
      headerVals = _legacyParser.headerVals
      lineNumber = _legacyParser.lineNumber


#
# State machine actions
#
def actionStatus(parser, state, nextState, record, fields):
   """ helper function to print state machine status for
       better error reporting.
   """
   return "state: " + str(state) + " nextState: " + str(nextState) \
        + " record: " + str(record) + "\n stack: " + str(parser.stack) + " \nfields: " + str(fields)

def errorAction(parser, state, nextState, record, fields):
   """ errorAction raises exceptions on error conditions
   """
   raise AdesError("ILLEGAL " + actionStatus(parser, state, nextState, record, fields))


def firstObsBlockAction(parser, state, nextState, record, fields):
   """ firstObsBlockAction Inserts new obsBlock and obsContext object
       and adds the first obsContext element to it.
   """
   #
   # clear any old headerType since this a new obsBlock
   #
   parser.headerType = None
   #
   # put in obsBlock
   #
   parser.stack.addPush('obsBlock')
   #
   # make new ObservationContext node
   # set stack to obsContext node; must be top
   #
   parser.stack.addPush('obsContext')
   #
   # make new fields[0] node with fields[1] data
   # append new node to stack top level
   #
   return obsContextAction(parser, state, nextState, record, fields, action=adesutility.ElementStack.addPush)


def closeObsBlockOpenObsBlockAction(parser, state, nextState, record, fields):
   """ closeObsBlockOpenObsBlockAction closes an obsBlock and opens
       a new obsBlock
   """
   parser.headerType = None
   parser.stack.pop() # close last element (optical/offset/occultation/radar)
   parser.stack.pop() # close obsData
   parser.stack.pop() # close obsBlock
   return firstObsBlockAction(parser, state, nextState, record, fields)


def closeDataOpenObsBlockAction(parser, state, nextState, record, fields):
   """ closeObsBlockOpenObsBlockAction closes an obsBlock and opens
       a new obsBlock
   """
   parser.stack.pop() # close last data element (optical/offset/occultation/radar)
   return firstObsBlockAction(parser, state, nextState, record, fields)

def obsContextAction(parser, state, nextState, record, fields, action=adesutility.ElementStack.addPopPush):
   """ obsContextAction Inserts next first-level item into XML obsContext
   """
   #
   # create regular new node  -- may or may not have children.
   # PopPush closes old node
   #
   if (len(fields) < 2):  # may not have text -- don't crash
      action(parser.stack, fields[0], None)
   else:
      action(parser.stack, fields[0], fields[1])
   return nextState

def subObsContextAction(parser, state, nextState, record, fields):
   """ subObsContextAction Inserts secondLevel item into XML obsContext.  Must
       be after some obsContext item
   """
   # make new fields[0] node with fields[1] data to top of stack node
   if (len(fields) < 2):  # may not have text -- don't crash
      parser.stack.add(fields[0], None)
   else:
      parser.stack.add(fields[0], fields[1])

   return nextState

def keywordHeaderAction(parser, state, nextState, record, fields):
   """ keywordHeaderAction stores keyword header in headerVals
       No elements are added in this method; the keyword
       header will be written by the first DataAction routine
   """
   parser.headerVals = fields[:-1] # tag is the last element
   #
   #  Need to check if match has changed from one header
   #    to another, since the obsBlock must be
   #    all of the same type.
   #
   oldHeaderType = parser.headerType
   parser.headerType = fields[-1] # found by parser
   if oldHeaderType and (parser.headerType != oldHeaderType):
      raise AdesError(
               "Only one header type allowed per obsBlock: " +
               parser.headerType + " vs. " + oldHeaderType
            )
   return nextState

def openDataKeywordHeaderAction(parser, state, nextState, record, fields):
   """ update headerType and headerVals for a keyword header
       outside an obsBlock
   """
   parser.headerVals = fields[:-1] # tag is the last element
   parser.headerType = fields[-1]   # tag is the last element
   return nextState

def closeDataKeywordHeaderAction(parser, state, nextState, record, fields):
   """ pop stack to close last Data element and then
       update headerType and headerVals
   """
   parser.stack.pop()
   return openDataKeywordHeaderAction(parser, state, nextState, record, fields)

def closeObsBlockKeywordHeaderAction(parser, state, nextState, record, fields):
   """ closeObsBlockKeywordHeaderAction closes an obsBlock and reads
       a new keyword header to open data
   """
   parser.stack.pop() # close last element (optical/offset/occultation/radar)
   parser.stack.pop() # close obsData
   parser.stack.pop() # close obsBlock
   return openDataKeywordHeaderAction(parser, state, nextState, record, fields)

def dataAction(parser, state, nextState, record, fields, action=adesutility.ElementStack.addPopPush):
   """ dataAction checks to see if lengths match.  (maybe shorter is OK?)
       if OK, puts data in XML ElementTree
   """
   if len(parser.headerVals) < len(fields):
      raise AdesError("Record Mismatch: " + str(len(parser.headerVals)) + " fields expected " \
                      + " but " + str(len(fields)) + " fields found")
   #
   # open element of headerType using action argument
   #
   action(parser.stack, parser.headerType)
   if parser.headerLines is not None:
      parser.headerLines[parser.stack.elementStack[-1]] = parser.headerLine

   #
   # add elements in right order for headerType
   #    first make a dict by using zip to make tuples
   #    zip truncates if fewer fields than headers
   d = dict(zip(parser.headerVals, fields))
   #
   # now make extend data element in proper order
   #
   # first make a list of all found items in proper order
   #
   (allowedElementDict, requiredElementDict, psvFormatDict) = adesutility.getAdesTables()
   things = [item for item in allowedElementDict[parser.headerType] if item in d and d[item] != '']
   #
   # then extend the to ElementStack element
   #
   elements = adesutility.makeElementList( [ (item, d[item]) for item in things ] )
   parser.stack.addElementList(elements)

   return nextState


def firstObsDataAction(parser, state, nextState, record, fields):
   """ firstObsDataAction same as dataAction except closes obsContext first
   """
   parser.stack.pop()   # close last element in obsContext
   parser.stack.pop()   # close obsContext
   parser.stack.addPush("obsData")
   return dataAction(parser, state, nextState, record, fields, action=adesutility.ElementStack.addPush)

def firstDataAction(parser, state, nextState, record, fields):
   """ firstObsDataAction same as dataAction except it uses addPush instead of addPopPush
   """
   return dataAction(parser, state, nextState, record, fields, action=adesutility.ElementStack.addPush)


#
# Main state table, with transtion and action tuples.
# Fatal errors transition back to EmptyState since errorAction
# raises AdesError which either terminmates or is
# handled by the caller.
#


stateTransitions = {
   EMPTY_STATE: {
      TOP_HEADER_LINE:         ( OBSCONTEXT_STATE,     firstObsBlockAction ),
      SECOND_HEADER_LINE:      ( EMPTY_STATE,          errorAction ),
      KEYWORD_RECORD_LINE:     ( FIRST_DATA_STATE,     openDataKeywordHeaderAction ),
      DATA_RECORD_LINE:        ( EMPTY_STATE,          errorAction ),
   },
   OBSCONTEXT_STATE: {
      TOP_HEADER_LINE:         ( OBSCONTEXT_STATE,     obsContextAction ),
      SECOND_HEADER_LINE:      ( OBSCONTEXT_STATE,     subObsContextAction ),
      KEYWORD_RECORD_LINE:     ( FIRST_OBSDATA_STATE,  keywordHeaderAction ),
      DATA_RECORD_LINE:        ( EMPTY_STATE,          errorAction ),
   },
   FIRST_OBSDATA_STATE: {  # obsData inside obsBlock
      TOP_HEADER_LINE:         ( EMPTY_STATE,          errorAction ), # can't have empty obsContext
      SECOND_HEADER_LINE:      ( EMPTY_STATE,          errorAction ),
      KEYWORD_RECORD_LINE:     ( EMPTY_STATE,          errorAction ), # can't have empty obsData
      DATA_RECORD_LINE:        ( OBSDATA_STATE,        firstObsDataAction ),
   },
   OBSDATA_STATE: {        # obsData inside obsBlock
      TOP_HEADER_LINE:         ( OBSCONTEXT_STATE,     closeObsBlockOpenObsBlockAction ),
      SECOND_HEADER_LINE:      ( EMPTY_STATE,          errorAction ),
      KEYWORD_RECORD_LINE:     ( FIRST_DATA_STATE,     closeObsBlockKeywordHeaderAction ),
      DATA_RECORD_LINE:        ( OBSDATA_STATE,        dataAction ),
   },
   FIRST_DATA_STATE: {  # outside obsBlock
      TOP_HEADER_LINE:         ( EMPTY_STATE,          errorAction ),  # can't have empty elements
      SECOND_HEADER_LINE:      ( EMPTY_STATE,          errorAction ),
      KEYWORD_RECORD_LINE:     ( EMPTY_STATE,          errorAction ),  # can't have empty elements
      DATA_RECORD_LINE:        ( DATA_STATE,           firstDataAction ),
   },
   DATA_STATE: {        # outside obsBlock
      TOP_HEADER_LINE:         ( OBSCONTEXT_STATE,     closeDataOpenObsBlockAction ),
      SECOND_HEADER_LINE:      ( EMPTY_STATE,          errorAction ),
      KEYWORD_RECORD_LINE:     ( FIRST_DATA_STATE,     closeDataKeywordHeaderAction ),
      DATA_RECORD_LINE:        ( DATA_STATE,           dataAction ),
   },
}



#
# psv files encoding should be 'utf-8'
#
#
# The following may be useful for encodings
# which cannot represent the full unicode
# character set:
#
#  import codecs
#  bs = codecs.encode(ustr, 'encoding', 'xmlcharrefreplace')
#  st = u'' + bs # to make a unicode string if desired in python 2
#
#  from HTMLParser import HTMLParser
#  parser = HTMLParser()
#  us = parser.unescape(st)
#
#  and us is now restored, except for those unfortunate cases where
#  the original unicode string contained things like "&#243;".  
#
# Alternatively, use
#  import codecs
#  bs = codecs.encode(ustr, 'encoding', 'backslashreplace')
#  st = u'' + bs # to make a unicode string if desired in python 2
#
#  This has the advantage that it can be decoded with
#  orig = codecs.decod(st, 'encoding', 'backslashreplace')
#
#
#

#
# default input and output encoding is 'UTF-8'
#
# Main routine
def psvtoxml(psvfile, xmlfile, psvencoding="UTF-8", xmlencoding="UTF-8"):
   """ psvtoxml(psvfile, xmlfile, psvencoding, xmlencoding)

       Converts the PSV file psvfile to the XML file xmlfile.

       Raises ades.AdesError (a RuntimeError) if it cannot convert
       psvfile.  The error's line attribute is the number of the PSV
       line with the problem.
   """
   parser = PSVParser()
   with open(psvfile, encoding=psvencoding) as f:
      for line in f:
         parser.feed(line[:-1] if line.endswith('\n') else line)

   # Tested encodings: 'UTF-16' 'UTF-16LE' 'UTF-16BE' 'UCS-4' 'UTF32' 'UTF-32BE' 'UTF-32LE'
   #                   'LATIN1' 'ISO-LATIN-1' 'ISO-8859-1' 'ASCII' 'cp500' 'cp037' 'UTF-7'
   #                   'windows-1252'
   treeTop = parser.finish()
   treeTop.write(xmlfile, pretty_print=True, xml_declaration=True, encoding=xmlencoding)

def main():
   # construct argument parser for a conversion tool
   parser = convertutility.conversion_parser(
      description='Convert ADES PSV to XML.', 
   )
   args = parser.parse_args()
   # create callable
   call = lambda i, o : psvtoxml(i, o, psvencoding=args.input_encoding, xmlencoding=args.output_encoding)
   # call function with filename arguments
   try:
      convertutility.call_with_files(call, args)
   except AdesError as e:
      print (e)
      sys.exit(-1)


#----------------------------------------------------
if __name__ == '__main__':
   main()
