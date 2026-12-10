"""Shared workspace root and local toolchain discovery."""

from __future__ import annotations

import os
import shutil
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

WORKSPACE_ROOT = Path(__file__).resolve().parents[2]


@contextmanager
def _toolchain_on_path() -> Iterator[None]:
    """Expose local npm/Rust toolchains to child processes."""
    candidates = [
        Path.home() / ".cargo" / "bin",
        WORKSPACE_ROOT / ".tools" / "go" / "bin",
        WORKSPACE_ROOT / "node_modules" / ".bin",
    ]
    extra_dirs = [str(path) for path in candidates if path.is_dir()]
    original_path = os.environ.get("PATH", "")
    entries = original_path.split(os.pathsep)
    missing = [path for path in extra_dirs if path not in entries]
    if not missing:
        yield
        return

    os.environ["PATH"] = os.pathsep.join([*missing, *entries])
    try:
        yield
    finally:
        os.environ["PATH"] = original_path


def find_tool(name: str) -> str | None:
    """Find a tool with local workspace toolchains on the path."""
    with _toolchain_on_path():
        return shutil.which(name)
