iau-ades: the reference software for the IAU Astrometry Data Exchange Standard (ADES)
       # Start with doc/getting-started.md, a short introduction with a worked example
       # doc/python-api.md is the full guide to the Python API
       # The change log follows, newest first

18-Dec-2026 - Package hygiene: metadata, version, typing; versioning policy
       # Semantic versioning from 1.0.0: VERSIONING.md says what is public and
       #   which version number each kind of change needs
       # iau-ades no longer installs json5 and pyyaml. It never used them. Code
       #   that imports yaml or json5 must now list them in its own dependencies
       # ades.__version__ gives the installed version; ades.__all__ lists the
       #   supported library API (doc/python-api.md, "Public API and stability")
       # The package ships py.typed, for type checkers
       # Package metadata: description, classifiers and project URLs
       # Removed the Python 2 `from __future__` imports, which do nothing on Python 3
       # We did not move, rename or remove anything. Every module, function,
       #   command and data file is where it was. The commands behave as before

18-Dec-2026 - Added obs80 output in memory
       # doc.to_obs80() returns the text xmltompc80col writes (header=False is
       #   --noHeader, low_precision=True is --lowPrec); record.obs80_lines() gives
       #   one record's lines.  They raise ades.AdesError, with the line, for a
       #   record obs80 cannot hold (offset, residuals, a designation it cannot
       #   pack, and so on)
       # ades.obs80writer.opticalLines(fields) and radarLines(fields) make the lines
       #   of a record held in a dict, such as a row from a database
       # xmltompc80col is now a wrapper around ades.obs80writer.Obs80Writer.  The
       #   writer keeps the state, so conversions can run in parallel threads, not
       #   only one at a time.  printOpticalLine(), printRadarLine() and the other
       #   old functions (processAdesElement, printDataDicts and so on) still work.
       #   The other old functions are wrappers around one shared Obs80Writer
       # Fixed in xmltompc80col: a radar line's ref is now packed, as in optical
       #   lines.  Before, it was written as given, so the receiver moved out of
       #   its columns.  A roving observer's altitude (pos3) is now rounded to
       #   whole metres, so it fits its 5 columns.  An altitude that does not fit
       #   is an error.  A radar com other than 0 or 1 is now a clear error, not
       #   a crash
       # See doc/python-api.md

17-Dec-2026 - Added writing in memory (issue #103, step 5)
       # doc.to_xml() and doc.to_psv() return the text that psvtoxml and
       #   xmltopsv write.  to_psv() never drops data without telling you.
       #   For what PSV cannot hold, it raises ades.AdesError with the line.
       #   Examples: a field named twice, localUse content, an attribute, or
       #   "|" or a line break in a value.  xmltopsv drops or garbles these.
       #   to_psv() aligns columns by the field's type, so it writes text with
       #   several "." that xmltopsv refuses
       # doc.updated(): a document whose record numbers match a changed tree
       # xmltopsv is now a wrapper around ades.psvwriter.PSVWriter, which keeps
       #   its state in the writer.  So conversions can run in parallel threads,
       #   not only one at a time.  Its output, with its errors, is unchanged.
       #   Its old functions (processAdesElement, printDataDicts, and others),
       #   encodedout and tables still work, as wrappers around one shared
       #   PSVWriter
       # See doc/python-api.md

17-Dec-2026 - Added convenience accessors (issue #103, step 4)
       # record.designation(): permID, provID or artSat, and its field. A trkSub
       #   is unique only inside its submission, so it cannot match across files
       # record.position_kind() and position_fields(): ra/dec, or an offset pair,
       #   by record type
       # record.get_float(), get_decimal(), get_int(), get_time(): None if absent,
       #   or ades.AdesError, with the line, if they cannot read or hold it
       # ades.always_required_fields() and ades.allowed_fields(element, schema=None),
       #   read from adesmaster.xml and from the submit and general schemas
       # See doc/python-api.md

17-Dec-2026 - Added `ades.validate_document()`, to validate ADES in memory (issue #103, step 3)
       # report = ades.validate_document(doc, "submit"), or with "general".  doc
       #   comes from ades.read(), or is anything that ades.read() takes
       # It checks the XSD only, so it gives the same answer as valsubmit.py and
       #   valgeneral.py about whether a document is valid
       # report.ok and report.error_count describe the whole document.
       #   report.issues has every error, not only the first.  Each issue has its
       #   rule, code, message, field, value, record and source
       # PSV errors give PSV line numbers, not line numbers of the converted XML
       # ades.checks.future_obstimes(doc, as_of=, margin=) finds records whose
       #   obsTime is in the future.  This is not a rule of ADES, so it is not part
       #   of validation.  It is for applications such as the MPC's ingest.  It
       #   compares times exactly: leap seconds, 24:00:00, every digit of a fraction
       # A document of a version other than 2022 gets one error, with rule "version"
       # Schema errors also give the element's path and libxml2's name for the error
       #   (valutility.SchemaError.path and .type)
       # Nothing is printed or written.  The command-line tools are unchanged, and
       #   ades.validate is still the module of validate.py
       # See doc/python-api.md

17-Dec-2026 - Added `ades.read()`, to read ADES XML or PSV in memory (issue #103, step 2)
       # doc = ades.read(source) takes the document as str or bytes, a pathlib.Path,
       #   or a binary file object
       # read() finds XML or PSV from the first character that is not blank ('<' or '#');
       #   or set it with format=
       # doc.records() gives each observation, with its type, its fields as strings,
       #   its obsContext, and its place in the file ("line 12" in PSV)
       # read() reads bytes and files as UTF-8, or as UTF-16/UTF-32 with a byte-order
       #   mark; use encoding= for any other encoding
       # read() reads XML without DTDs, entities or network access, and refuses a DOCTYPE
       # read() refuses PSV that would lose data: a field named twice in a keyword header,
       #   or a keyword header with no data rows
       # If read() cannot read a file, it raises ades.AdesError, with the line
       # Reading does not validate: see doc/python-api.md
       # The command-line tools are unchanged

17-Dec-2026 - Made the package safe to call as a library (issue #103, step 1)
       # Requires Python 3.9 or later
       # Bad input raises ades.AdesError (a RuntimeError), which gives the line
       #   with the problem.  The package no longer exits the process
       # psvtoxml: each error names its line ("line 20: Record Mismatch: ...").
       #   psvtoxml now reports an empty file and a row with too many fields
       #   clearly, with exit code 255.  Before, it failed with a NameError (exit code 1)
       # psvtoxml: a last line without a newline keeps its last character.  Before,
       #   psvtoxml dropped it ("Fit e5;" became "Fit e5")
       # psvtoxml: refuses a keyword header that names a field twice, with exit code
       #   255 and no output file.  Before, it kept only the second value (issue #106)
       # xmltompc80col: packs a provID in the pre-1925 form, such as A861 EA
       #   (1861 EA), by its real year, as I61E00A.  Before, it failed with
       #   "invalid provID" (issue #100).  mpc80coltoxml now unpacks I61E00A as
       #   A861 EA, the MPC's form for a year before 1925.  Before, it wrote 1861 EA
       # Validators (valsubmit, valgeneral, valall, validate, valades) return a
       #   ValidationResult (ok, errors, has_xml_declaration).  With report=False,
       #   they do not print or write <schema_name>.file.  The default is unchanged
       # Each thread keeps its own cache of schemas, and builds a schema again when
       #   its file changes.  The ADES tables are read on first use
       # psvtoxml keeps its state in a new PSVParser for each file.  parsePSV() and
       #   the module variables it used (firstLine, state, stack, headerVals) still
       #   work, as wrappers around one shared PSVParser
       # xmltompc80col takes an mpcfile argument.  mpc80coltoxml, xmltompc80col and
       #   xmltopsv keep their state in module globals, so they run one call at a time
       # Command-line names, arguments and outputs do not change otherwise

30-Sep-2026 - Added `--report-all-errors` option to the validation tools
       # List every schema error with its line number instead of stopping at the first one
       # Applies to `valgeneral`, `valall`, `valsubmit`, `validate` and `valades`
       # The default output and the first line of `<schema_name>.file` are unchanged
       # With the option, `<schema_name>.file` carries the error list below that first line
       # On Python < 3.12, the flag must not appear between two positional arguments
       # (`validate.py --report-all-errors SCHEMA FILE` works; `validate.py SCHEMA
       # --report-all-errors FILE` does not)

18-Feb-2026 - Added `submission` option to `mpc80coltoxml`
       # Allow users to turn an 80col file into an XML file that is valid for submission.

22-Dec-2025 - Changed the length of the obssubID field from 25 to 35 chars 
       # Allow submission of old-style provIDs (e.g. A988 CA)
       # Some clean-up

06-Oct-2025 - Moved python code from Python/bin to Python/ades; release iau-ades package
       # All python code has been moved from Python/bin to Python/ades to support code packaging
       # Existing scripts that utilize ADES-Master by modifying the computing environment 
       # via PATH and PYTHONPATH environment variables should be updated to:
       #   add Python/ades to the PATH
       #   add both Python and Python/ades to the PYTHONPATH
       # to enable using the ADES conversion tools as command line scripts 
       # and as importable python libraries
       # 
       # The python code can be installed via the iau-ades package distributed via the 
       # Python Package Index (PyPI). Install with:
       #   $ python -m pip install iau-ades

01-Sep-2023 - Modified python code in Python/bin
       # The python script have now the .py suffix in the name
       # The initial 'python' statement has been removed at the beginning of each script
       # More tests have been added in the new_tests directory (the tests can be run using 'pytest')
       # The scripts in Python/bin can now be called as scripts or as routine inside your python code

25-Apr-2022 - Incremented ADES version from v2017 to v2022

03-Feb-2022 - Added a few new fields and other minor revisions
       # Added shapeOcc, obsSubID and trkMPC elements.
       # obsID can be up to 25 alphanumeric characters
       # Minor typographical and layout corrections

15-Jan-2019 - Some changes to the schema were made to reflect historical data
       # PermIDType for permID needs to accept `1I' and any more `I' objects
       # ProvIDType should restrict to P-L, T-1, T-2 and T-3 only and not allow T-L or P-3
       # CatType for astCat and photCat needs to accept the '.' character (e.g., GSC1.2)
       # ObsIDType for obsID should allow up to 25 characters
       # TrkIDType for trkID should allow the hyphen `-`
       # TrkSubType for trkSub should allow the hyphen `-`
       # (Not for submissions) TrkSubType for trkSub should allow these characters: "/",
       "\", "(", ")", "@", "?", ".", "+"
       # (Not for submissions) ProvIDType for provID should allow pre-1925 values of the
       form "A902 AA"
       # TimePrecType for precTime should allow additional values (prec not in submissions)
            41667 (integer hours)
            4167 (tenths of an hour)
            694 (integer minutes)
            69 (tenths of a minute)
       # Expand length of remarks to 300 characters

13-Jul-2018 - Minor fixes were applied to the documentation and schema. 
              See ADES_Description.pdf for details.






   CONTENTS:
     xml/     The adesmaster.xml file lives here.  This is not
              the place for example xml files

               adesmaster.xml


               The adesmaster.xml file is transformed by various .xlst
               files into .xsd files and .tex files fo ps and pdf documentation

     xslt/util/  location for xslt files used by the /bin files as helpers
          Currently only has adestables.xslt

          adestables.xlst
   
     xslt/xsd/   location for xslt files used to create xsd files.  I didn't
                 include the xsd files themselves since they can be made
                 with applyxslt.py.  They'd go in a top-level xsd/
                 directory anyway

          distribhumanxsd.xslt #currently not used
          distribxsd.xslt #currently not used
          generalhumanxsd.xslt #currently not used
          generalxsd.xslt
          submithumanxsd.xslt #currently not used
          submitxsd.xslt


     xslt/latex/  Location for xslt files used to translate adesmaster.xml
                  into latex input.

          docades.xslt
          docelementstable.xslt
          docgrouptypestable.xslt
          docsimpletypestable.xslt


     tests/    Location of test files.   It has its own README.
               The runtests script must be run when in the 
               tests/ directory -- it creates some extra dirs
               and knows about the sub-directories.
                                                               

     xsd/    Contains generated xsd files and makexsdfiles
         
          makexsdfiles generates xsd files if run in this directory

          Currently only submit.xsd and general.xsd are needed
      
    doc/ contains pdf and ps files documenting ADES tables
          ades.ps  # generated ades documenation file
          ades.pdf # generated ades documenation file
          docsrc contains code to build these in latex.  It uses
                 xslt to generate the tex files from adesmaster.  
                 You'll need to edit the makedoc file to point to 
                 latex your tex installation.
     
                 ./makedoc will generate ades.ps and ades.pdf
                           in this directory.   Copy those to doc/
                           to update the documentation if adesmaster.xml
                           or the xslt files have changed.

                 ./cleanum removes the evidence since the latex temp
                           files should not be in github.
                


 

     There are example programs demontrating how to read
     and write xml files using lxml in 

     Fortran/readxmlfox.f90
     Fortran/writexmlfox.f90
     C/src/readxmlc.c
     C/src/writexmlc.
     Python/bin/readxmlpy
     Python/bin/writexmlpy
  
     These all use the xml library.  

     Python: install lxml
     C: make sure liblxml2 is available
     Fortran: install FoX

     The Python and FoX libarires use liblxml2

 
   INSTALLATION and PREREQUISITES:
      Untar this tarball.  

      Python: Ensure you have a correctly installed
      python 2 or 3 and know its path.  You can have both.  

         You'll have to install the python lxml module for 
         your python separately; the best way to do that is 
         to build from source using a compatible C compiler.  
         See google for instructions, which change regularly.

         Alternatively, install Python package requirements
         using pip: 
         $ python -m pip install -r ./Python/requirements.txt 

      C: Ensure you have a correctly installed C/C++ compiler 
      and you know its path.  

         You will need liblxml2.a and liblxml2.so, which normally 
         come installed as prt of the compiler installation.  If 
         not, you'll need to obtain and install this library

      Fortran: Ensure you have a correctly installed Fortran
      compiler and you know its path


         You will need to install FoX, a Fortran XML library 
         (or something similar).  This is available (it has 
         a FreeBSD-like license) from:

         https://github.com/andreww/fox

         You'll retrieve fox-master.zip.  Unzip that into
         the Fortran directory


    BUILD C Examples:

      To build the C programs, go to the C/ directory, configure
      to build Makefile.config, and then cd into src and type 'make'.
      The README file in C/ has more details.  If you're on a MAC OS X,
      you'll need to read it since the instructions are different.


    BUILD Fortran Examples:

      First, build FoX.  Go to the fox-master directory and
      run the ./configure, which may pick up the wrong 
      fortran.  If it does, edit the "configure" file and
      edit the two lines containing "gfortran" so that your
      Fortran compiler is *first* in the list.  The make
      sure your Fortran compiler in in you PATH and run
      ./configure again.
 
      The run "make" and "make check" to build FoX.  Documentation
      for FoX is in FoX/DoX as html.

      After that, go to the Fortran directory and run "make" to 
      build writexmlf90 and readxmlf90 using FoX.

   USAGE:  


   The following are the main executables available from Python.
   All of these work in python 2 and 3 although they pick 
   /usr/bin/env python
   if run as commands.   

   These require the Python lxml library, available both for Python 2 and 3

   adestest/Python/bin/

       psvtoxml <psvfile> <xmlfile>  # converts psv file to xml file
       xmltopsv <xmlfile> <psvfile>  # converts xml file to psv file

       
       # the mpc80col converters are incomplete.  They do not translate
       # header records or Satellite observations.
       mpc80coltoxml <mpc80colfile> <xml file>
       xmltompc80col <xmlfile> <mpc80colfile>  

       valall <xml file>     # validates against all possible formats
                             #    using both human-readable and non-   
                             #    human-readable xslt-generated xsd files
       valsubmit <xml file>  # validates against submit format
       valgeneral <xml file> # validates against general format

       applyxslt      # <xml file> <xslt file>  > <output file>
          # example to create the submit schema
          Python/bin/applyxslt xml/adesmaster.xml xslt/xsd/submitxsd.xslt > submit.xsd

       writexml       # example script to write xml file


   There is code in C for the all of the above except mpc80coltoxml and
   xmltompc80col, in adestest/C/src.  To build it, 
   run "./configure" "cd src; make".   
   If your are on a Mac, source the forMacOS... file first before running 
   configure.  

        mpc80coltoxml and xmltompc80col are not yet in C, but the above
        programs all work the same way.


   TEST CASES:

      The "adestest/tests" directory contains numerous correct and incorrect 
      test cases.  To run them, "cd tests" and run 


      .runtests prog_python2   # to test python 2
      .runtests prog_python3   # to test python 3, if python3 is in your path
      .runtests prog_c         # to test in C, if you built the C


      Also, the tests/mpc/ directory has some mpc 80-column examples.  The
      test cases for these are not yet finished

   DOCUMENTATION:

      adestest/doc/ contains pdf and ps files documenting ADES tables
      adestest/doc/src contains code to build these in latex.  It uses
                       xslt to generate the tex files.  You'll need to
                       edit the makedoc file to point to your tex
                       installation.
 

-----------------------------------------
These are the README file for some previous distribution tests.  Some
of the information may be useful but some may be obsolete.

2016 Dec  GMH --- older notes
This is a not-quite-ready-for-prime-time attempt at a distribution.

Known Issues:
   1) xmltopsv produces different header orders on different systems for
      the headers whose order is not specified.  This round-trips OK
      but shows diffs in the tests.   I'm not sure what the right order
      should be.

   2) The WINDOWS-1252 codec is broken on some systems in the library

   3) Different xml libraries use ' or " for attribute quoting of the
      <? xml version="1.0"    or  '1.0'   line.  This is fine and
      legal but makes testing hard.  Other legal differences are possible

*  4) I've decided to make the main interface the DOM and not some
      C struct.   This is mainly because most use cases fill less
      than half of the struct and memory management is tricky.  
    
      I've written an example program (writexml) in both C and Python for writing
      a new xml file using the ElementStack interface.   I don't
      have a design for reading yet but we need to know what we want.

   5) This code words on complete documents.  Using SAX/iterparse for
      large files is possible with pretty much the same interface.  

   6) The timings are dominated by program launch times for the
      100-item examples.   I'm not sure how much performance is
      needed.

   7) The code needs some organization.   I wanted to put out something
      working.
     


Specific distribution notes:
   1)   This uses the python lxml module, which is not part of
      the default python.  There are numerous clever ways to 
      try to do binary installs but the most reliable thing
      to do is obtain a source tarball (such as lxml-3.6.4.tar.gx)
      and run "python setup build" and make and so forth on 
      your machine.  Just Google "python packages lxml" and
      poke around untill you find  the source tarball.   
         This is important because all the web sites try 
      to help you by guessing what your configuration is, 
      and they guess wrong all the time.  Find the source tarball 
      and go from that.  This is especially important if your 
      want to make both a python 2 and python 3 installation.

   2)  The runtests script source's a script for picking
       up the executables it uses.  This makes it easy
	to test your own executables

Several issues remain:

   The tests are imcomplete.  You can help by expanding them :-)

   The runtests point out that between python2, python3 and C there
   is a disagreement about the order of fields in PSV.  The ones
   we specifiy are all fine, but the order of extra ones can be
   arbitrary.  All the files round-trip just fine, so this may
   only be a problem for testing.
   
   xmlUTF8Strlen does not return the *width* of a unicode string
   but rather just the number of unicode characters (I *think*
   it handles the combining characters correctly).  This means
   padding to achieve justification in Chinese etc. will be wrong.

   NOTE:  although the maximum allowed field width is 200, that
          means 200 unicode characters.  This may even be longer
          than 200 unicode code points because of combining
          characters.  Python handles memory management properly;
          in C you're on your own. 

   
Usage:
   The executables in the varous bin/ directories (should) have
   the same interface.   To run tests, go to the tests directory
   and run 
     ./runtests prog_python2
     ./runtests prog_python3
     ./runtests prog_c

   Run these into a file since the output can be long.

   prog_python2 assumes #!/usr/bin/env python is python 2.7
   prog_python3 needs to point to your python3 not mine
   prog_c script uses python for the encoding check. xmltopsv
                 and psvtoxml are in C.   Note that the C
                 code my version seems to use single quotes
                 instead of double quotes on the version line
                 <?xml version="1.0" encoding="UTF-8"?>
                 vs.
                 <?xml version='1.0' encoding='UTF-8'?>

                 This confuses diff.  The attributes in the
                 doc are coded the same way.  Notice the EBCDIC
                 and UTF-7 encodings are fine, but the quote
                 differences make them look different.


Notes:

   For now, all the executables start by transforming the 
   xml/adesmaster.xml file into the internal tables using
   xslt/util/tableades.xslt.  This is hard-coded into
   the executables.  Eventually we may want to have the
   tables hard-coded into the executables instead once
   things stabilize.

   For now, all the xsd files are generated from adesmaster.xml
   using xslt/xsd/<name>xsd.xslt files.  We could create 
   external xsd files once we know what the final format will be.

   Those two above items add surprisingly little to program start 
   overhead.


   Everything works by converting input files, including input
   files, into an internal xml etree and doing operations on 
   that.   We may want to use iterparse to handle large files
   but so far this is not an issue.  I'm not sure what large
   means.

   It's really important for performance to not have memory
   leaks.  Memory management is tested with the C executables
   through some commented-out code using the "nMemoryTest" 
   #define in ades.h.


-----------------------

This directory has several sub-directories:


C/

  ./configure creates Makefile.config.
  cd src; make clean; make # builds and puts executables in bin
  cd src; make realclean; # removes executables from bin

  README
  configure.ac
  configure
  install.sh # what a mess
  aclocal.m4 # yup, a mess
  forMacOSXwithout_pkg_config # did I say a mess
  Makefile.config.in
  src/  # make puts executables in bin
  include/
  bin/  # same interface as Python.  At least they're supposed to :=)
           Executables:
              psvtoxml  # psvtoxml <psv file> <xml file>
              xmltopsv  # xmltopsv <xml file> <psv files>
              valall    # valall <xml file>
              valades   # see tests/runtests
              unittest  # this is woefully incomplete
              writexml  # writexml myfile

              The encoding flags for PSV files do not work.  They
              always assume the PSV encoding is UTF-8
Python
  bin/     python executable files and modules.  The modules are
           not executable and are in bin because I didn't want to
           bother with setting pythonpath yet.  

           All the python scripts are good with python2 and python3
               <script>   # runs a script with #!/usr/bin/env python
               <python2> <script>   # runs a script with python2
               <python3> <script>   # runs a script with python3

               Python/bin/xmltopsv <args>
               python xmltopsv <args>
               python3 xmltopsv <args>

           Executables:
              applyxlst
              validate
              encoding

              psvtoxml  # psvtoxml <psv file> <xml file>
              xmltopsv  # xmltopsv <xml file> <psv files>
              valall    # valall <xml file>
              valades   # see tests/runtests
              unittest  # this is woefully incomplete
              writexml  # writexml myfile

writexml myfile <encoding> works in both Python and C++.  
The C and Python conversions don't match, at least on my
machine, because one of the says
<?xml version='1.0' encoding='UTF-8'?>
and the other
<?xml version="1.0" encoding="UTF-8"?>
Both of these are legal.


"writexml myfile UTF-7" is interesting.  



---------------------------------
Some other thoughts:

A) Use iterparse to process documents as a stream

   Both the Python and C work on xml documents, which mean the entire
   input is in memory as an xml tree (even psv input is converted to 
   an xml tree.

   Larger documents may require an iterparse structure. 


B) User interface

    Right now I don't have much for this.   The basic idea
    is to use xml documents for everything an supply routines
    to walk through them.   

    To make a new document, build an xml document, 
    validate it, and then write it either as xml or psv.

    To read a document, read it into an xml tree and
    use methods on the tree.


    Obviously we can build a layer on top of this but I haven't
    given that much work yet.  I think it is not a good idea
    to make a big struct of xmlChar* pointers, since that's 
    going to 

      1) be a recipe for memory leaks
      2) be slow because it's mostly going to be empty

    I think going through the node interface by strings is better,
    In C++ and Python that's easy.  In C and Fortran this is harder
    but I think we should be dealing with the xml directly or 
    indirectly (but conceptually)  in all cases.



C) Unicode handling

  -> Use native UTF-8 whenever possible

  Note python3 will not write UTF-8 to stdout unless the right 
  environment variables are set.  This is going to be a bigger
  problem in the future.  While C/C++ will write bytes, having
  improper terminal settings can create surprises.

      Recommendation:  Transform from file to file.  View files
                       with an editor that supports utf-8 or
                       use file:// on you web browser, which 
                      is happy with utf-8.

-----------------------------------

