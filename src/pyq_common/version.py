"""Workspace release version.

This is the single source of truth: ``pyproject.toml`` reads it through
setuptools' ``attr:`` directive and every console script prints it for
``--version``. Bump only this file.
"""

__version__ = "0.12.12"
