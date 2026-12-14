"""Make in-tree packages importable when the workspace is not installed.

The Makefile lints this file, so keep it alongside the workspace setup: pytest
works both with the editable install from ``make setup`` and from a plain
checkout via ``src``/``src/pyq2x`` on ``sys.path``.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent

for path in (ROOT / "src", ROOT / "src" / "pyq2x"):
    entry = str(path)
    if entry not in sys.path:
        sys.path.insert(0, entry)
