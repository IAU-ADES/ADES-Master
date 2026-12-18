'''
Test occultations 
'''

#Import global
import os
from script_runner import run_script

#Test conversion from psv to xml
def test_psv_to_xml():
    psvfile = "input/319.psv"
    xmlfile = "output/319.xml"
    if os.path.exists(xmlfile):
        os.remove(xmlfile)
    run_script("psvtoxml.py", psvfile, xmlfile)
    assert(os.path.exists(xmlfile) and os.stat(xmlfile).st_size != 0)
    
#Test conversion from xml to obs80
def test_xml_to_obs80():
    xmlfile = "input/319.xml"
    obsfile = "output/319.obs"
    if os.path.exists(obsfile):
        os.remove(obsfile)
    run_script("xmltompc80col.py", xmlfile, obsfile)
    assert(os.path.exists(obsfile) and (os.stat(obsfile).st_size != 0 and os.stat(obsfile).st_size > 1190))