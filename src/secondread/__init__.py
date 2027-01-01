"""Second Read: check every quote, name and number in a draft against its sources.

It reports found / differs / not found for each item and never rewrites the text.
"""
from .match import CONTEXT, DIFFERS, FOUND, NOT_FOUND, check  # noqa: F401
from .sources import from_text, load  # noqa: F401

__version__ = "0.1.0"
