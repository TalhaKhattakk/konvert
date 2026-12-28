"""Importing this package registers every converter with the engine.

Order matters: when two converters can do the same job, the first one wins.
"""

from konvert.converters import images, pdf, text, office  # noqa: F401
