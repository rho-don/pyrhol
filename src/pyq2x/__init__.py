"""PYQ -> target languages, backed by the vendored py2many transpilers.

This module is the public boundary between the workspace orchestration and
py2many. ``pyqcli`` must import PYQ-to-target helpers from here rather than
reaching into ``py2many`` directly.
"""

from py2many.cli import main
from py2many.registry import ALL_SETTINGS, FAKE_ARGS, _get_all_settings

__all__ = ["ALL_SETTINGS", "FAKE_ARGS", "_get_all_settings", "main"]
