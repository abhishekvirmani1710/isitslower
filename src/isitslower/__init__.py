"""isitslower: is version B really slower, or is it just noise?"""

from .loaders import Dataset, LoadError, load
from .stats import Result, Verdict, compare

__version__ = "0.1.2"
__all__ = ["Dataset", "LoadError", "Result", "Verdict", "compare", "load", "__version__"]
