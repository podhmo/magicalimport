import string
import magicalimport
import sys
from importlib.util import find_spec


string2 = magicalimport.import_module(string.__file__)
print(string == string2)

assert "urllib" not in sys.modules
urllib2 = magicalimport.import_module(find_spec("urllib").origin)
import urllib  # noqa

print(urllib == urllib2)
