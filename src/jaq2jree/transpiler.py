"""Drive java2typescript + JREE for the JAQ subset."""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Sequence

from .converter import converter_config, normalize_generated_files, write_tsconfig

DEFAULT_WORKSPACE_ROOT = Path(__file__).resolve().parents[2]


def transpile_files(
    java_files: Sequence[Path],
    out_dir: Path,
    *,
    java2ts: str,
    prettier: str,
    workspace_root: Path = DEFAULT_WORKSPACE_ROOT,
) -> tuple[list[Path], list[str]]:
    """Convert JAQ files and return the generated ``.ts`` files and warnings."""
    workspace = Path(workspace_root).resolve()
    output_root = Path(out_dir)
    output_root.mkdir(parents=True, exist_ok=True)
    outputs = [output_root / f"{path.stem}.ts" for path in java_files]

    with tempfile.TemporaryDirectory(prefix="jaq2jree-") as tmp:
        temp_root = Path(tmp)
        package_root = temp_root / "src"
        package_root.mkdir()
        for path in java_files:
            shutil.copy2(path, package_root / path.name)

        config_path = temp_root / "java2typescript.config.json"
        config = converter_config(package_root, output_root)
        config_path.write_text(json.dumps(config, indent=2) + "\n")

        proc = subprocess.run(
            [java2ts, str(config_path)],
            capture_output=True,
            text=True,
            check=False,
            cwd=workspace,
        )
    if proc.returncode:
        detail = proc.stderr.strip() or proc.stdout.strip() or "no converter output"
        raise RuntimeError(f"java2ts failed:\n{detail}")

    missing = [
        path for path in outputs if not path.is_file() or path.stat().st_size == 0
    ]
    if missing:
        raise RuntimeError(f"java2ts produced no output for: {missing}")

    warnings = normalize_generated_files(
        list(zip(outputs, java_files)), prettier, workspace
    )
    write_tsconfig(output_root, workspace)
    return outputs, warnings
