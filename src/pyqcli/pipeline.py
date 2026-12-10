"""Compose the JAQ emitters and the PYQ-to-target transpilers.

``jaq2pyq`` emits PYQ from JAQ using the ANTLR Java 8 grammar. ``pyq2x``
consumes those .py files, infers types, and emits the target language
(Rust by default).

``jaq2as`` and ``jaq2jree`` are sibling JAQ emitters: they read the same Java
inputs but bypass the PYQ stage. The pipeline dispatches the corresponding
``assemblyscript`` and ``typescript-jree`` targets to them directly.
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Iterable, Sequence

from jaq2as.transpiler import transpile_file as java_to_assemblyscript
from jaq2jree.transpiler import transpile_files as java_to_typescript_jree
from jaq2pyq.packages import write_all as write_pyq
from pyq2x import ALL_SETTINGS, FAKE_ARGS
from pyq2x.cli import main as pyq2x_main
from pyq2x.go_module import write_module as write_go_module
from pyq2x.rust_crate import write_crate

from .tooling import WORKSPACE_ROOT, _toolchain_on_path, find_tool

ASSEMBLYSCRIPT = "assemblyscript"
TYPESCRIPT_JREE = "typescript-jree"
LANGUAGES = tuple(sorted((*ALL_SETTINGS, ASSEMBLYSCRIPT, TYPESCRIPT_JREE)))


def _collect_java(inputs: Iterable[Path]) -> list[Path]:
    files: list[Path] = []
    for item in inputs:
        path = Path(item)
        if path.is_dir():
            found = sorted(path.rglob("*.java"))
        elif path.suffix == ".java":
            found = [path]
        else:
            raise ValueError(f"not a .java file or directory: {path}")
        if not found:
            raise ValueError(f"no .java files found under: {path}")
        files.extend(found)
    return files


def _reject_flat_collisions(java_files: Sequence[Path], stage: str) -> None:
    """Guard stages that still name outputs after the file stem alone."""
    stems = [path.stem for path in java_files]
    duplicates = sorted({stem for stem in stems if stems.count(stem) > 1})
    if duplicates:
        raise ValueError(f"duplicate Java file stems collide in {stage}: {duplicates}")


def to_pyq(java_files: Sequence[Path], python_dir: Path) -> list[Path]:
    """Transpile JAQ sources to PYQ with ``jaq2pyq``.

    ``jaq2pyq`` keeps the JAQ package as a PYQ package directory, so the
    outputs mirror ``package a.b.c;`` as ``a/b/c/<Class>.py``. Files in the
    default package stay directly under ``python_dir``.
    """
    python_dir.mkdir(parents=True, exist_ok=True)
    return write_pyq(java_files, python_dir)


# Historical name retained for callers written during the migration.
to_langspec_python = to_pyq


def to_target(
    py_files: Sequence[Path],
    lang: str,
    out_dir: Path,
    py_root: Path | None = None,
) -> list[Path]:
    """Transpile PYQ files to one target language through ``pyq2x``.

    When ``py_root`` is given, ``pyq2x`` runs in directory mode and the target
    output mirrors the PYQ package tree; otherwise each file is transpiled
    individually into a flat output directory.
    """
    if lang not in ALL_SETTINGS:
        raise ValueError(f"unknown target language {lang!r}; choose from {LANGUAGES}")

    out_dir.mkdir(parents=True, exist_ok=True)
    sources = [str(py_root)] if py_root is not None else [*map(str, py_files)]
    with _toolchain_on_path():
        # rustfmt (and other formatters installed with a language toolchain)
        # may live outside the process PATH, e.g. in ~/.cargo/bin.
        rv = pyq2x_main(
            [
                f"--{lang}",
                # Formatters (rustfmt, clang-format, ...) are optional here.
                "--ignore-formatter-errors",
                "--outdir",
                str(out_dir),
                *sources,
            ]
        )

    if lang == "rust" and py_root is not None:
        # Package output is one crate: write lib.rs/mod.rs around the modules.
        write_crate(Path(py_root), out_dir)
    if lang == "go" and py_root is not None:
        # Package output is one module with one directory per PYQ package.
        write_go_module(Path(py_root), out_dir)

    ext = ALL_SETTINGS[lang](FAKE_ARGS).ext
    if py_root is not None:
        root = Path(py_root)
        outputs = [
            out_dir / path.relative_to(root).with_suffix(ext) for path in py_files
        ]
    else:
        outputs = [out_dir / f"{path.stem}{ext}" for path in py_files]
    missing = [
        path for path in outputs if not path.is_file() or path.stat().st_size == 0
    ]
    if missing:
        raise RuntimeError(f"pyq2x --{lang} produced no output for: {missing}")
    if rv:
        # Non-zero status with non-empty output is usually a missing formatter
        # (e.g. ktlint via jgo needs Maven). Generation itself succeeded.
        print(
            f"warning: pyq2x --{lang} exited {rv}; kept generated source "
            "(formatter/tool unavailable)",
            file=sys.stderr,
        )
    return outputs


def to_assemblyscript(java_files: Sequence[Path], out_dir: Path) -> list[Path]:
    """Emit readable AssemblyScript directly from the Java parse tree."""
    _reject_flat_collisions(java_files, "assemblyscript")
    out_dir.mkdir(parents=True, exist_ok=True)
    outputs: list[Path] = []
    for path in java_files:
        output = out_dir / f"{path.stem}.ts"
        output.write_text(java_to_assemblyscript(path))
        outputs.append(output)
    return outputs


def to_typescript_jree(java_files: Sequence[Path], out_dir: Path) -> list[Path]:
    """Convert JAQ with java2typescript, using JREE runtime types."""
    java2ts = find_tool("java2ts")
    prettier = find_tool("prettier")
    if java2ts is None or prettier is None:
        missing = [
            name
            for name, tool in (("java2ts", java2ts), ("prettier", prettier))
            if tool is None
        ]
        raise RuntimeError(
            f"missing npm tool(s): {', '.join(missing)}; run 'npm install' "
            "in the workspace to enable the typescript-jree target"
        )

    _reject_flat_collisions(java_files, "typescript-jree")
    outputs, warnings = java_to_typescript_jree(
        java_files,
        out_dir,
        java2ts=java2ts,
        prettier=prettier,
        workspace_root=WORKSPACE_ROOT,
    )
    for warning in warnings:
        print(f"warning: typescript-jree {warning}", file=sys.stderr)
    return outputs


def verify_rust_files(files: Sequence[Path], out_dir: Path | None = None) -> list[Path]:
    """Type-check generated Rust files with ``rustc`` and return metadata paths."""
    rustc = find_tool("rustc")
    if rustc is None:
        raise RuntimeError("rustc not found; install Rust or add ~/.cargo/bin to PATH")

    # Packaged output is a crate; compile its root so the module tree is
    # checked together instead of compiling each module as its own library.
    crate = None if out_dir is None else Path(out_dir) / "lib.rs"
    if crate is not None and crate.is_file():
        files = [crate]

    metadata_files: list[Path] = []
    for path in files:
        metadata = path.with_suffix(".rmeta")
        proc = subprocess.run(
            [
                rustc,
                "--edition=2021",
                "--crate-type=lib",
                "--emit=metadata",
                str(path),
                "-o",
                str(metadata),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode:
            detail = proc.stderr.strip() or proc.stdout.strip() or "no compiler output"
            raise RuntimeError(f"rustc failed for {path}:\n{detail}")
        metadata_files.append(metadata)
    return metadata_files


def verify_go_files(files: Sequence[Path], out_dir: Path | None = None) -> list[Path]:
    """Build generated Go packages with ``go build ./...``."""
    go = find_tool("go")
    if go is None:
        raise RuntimeError(
            "go not found; install Go or put its bin directory on PATH to "
            "verify the Go target"
        )
    if not files:
        return []
    root = Path(out_dir) if out_dir is not None else Path(files[0]).parent
    if not (root / "go.mod").is_file():
        raise RuntimeError(f"no go.mod in {root}; Go verification needs a module")
    proc = subprocess.run(
        [go, "build", "./..."],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode:
        detail = proc.stderr.strip() or proc.stdout.strip() or "no compiler output"
        raise RuntimeError(f"go build failed for {root}:\n{detail}")
    return [root / "go.mod"]


def verify_jaq_files(files: Sequence[Path]) -> list[Path]:
    """Compile generated JAQ sources with ``javac --release 6``."""
    javac = find_tool("javac")
    if javac is None:
        raise RuntimeError(
            "javac not found; install JDK 11 (which supports --release 6) and "
            "put it on PATH to verify the JAQ target"
        )
    if not files:
        return []

    with tempfile.TemporaryDirectory() as classes:
        proc = subprocess.run(
            [
                javac,
                "--release",
                "6",
                "-Xlint:-options",
                "-d",
                classes,
                *map(str, files),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
    if proc.returncode:
        detail = proc.stderr.strip() or proc.stdout.strip() or "no compiler output"
        raise RuntimeError(f"javac failed for JAQ output:\n{detail}")
    return list(files)


def verify_assemblyscript_files(files: Sequence[Path]) -> list[Path]:
    """Compile AssemblyScript sources with asc and return WAT artifact paths."""
    asc = find_tool("asc")
    if asc is None:
        raise RuntimeError(
            "asc not found; run 'npm install' in the workspace to enable "
            "AssemblyScript verification"
        )

    wat_files: list[Path] = []
    for path in files:
        wasm = path.with_suffix(".wasm")
        wat = path.with_suffix(".wat")
        proc = subprocess.run(
            [asc, str(path), "-o", str(wasm), "-t", str(wat), "--noColors"],
            capture_output=True,
            text=True,
            check=False,
            cwd=WORKSPACE_ROOT,
        )
        if proc.returncode:
            detail = proc.stderr.strip() or proc.stdout.strip() or "no compiler output"
            raise RuntimeError(f"asc failed for {path}:\n{detail}")
        wat_files.append(wat)
    return wat_files


def verify_typescript_jree_files(files: Sequence[Path]) -> list[Path]:
    """Type-check generated JREE TypeScript with the local ``tsc``."""
    tsc = find_tool("tsc")
    if tsc is None:
        raise RuntimeError(
            "tsc not found; run 'npm install' in the workspace to enable "
            "typescript-jree verification"
        )
    if not files:
        return []

    config = files[0].parent / "tsconfig.json"
    if not config.is_file():
        raise RuntimeError(f"missing {config}; regenerate the typescript-jree target")
    proc = subprocess.run(
        [tsc, "-p", str(config)],
        capture_output=True,
        text=True,
        check=False,
        cwd=WORKSPACE_ROOT,
    )
    if proc.returncode:
        detail = proc.stderr.strip() or proc.stdout.strip() or "no compiler output"
        raise RuntimeError(f"tsc failed for {config.parent}:\n{detail}")
    return [config]


def transpile(
    inputs: Iterable[Path],
    out_dir: Path | str = "out",
    langs: Sequence[str] = ("rust",),
    stop_after_python: bool = False,
    verify: bool = False,
) -> dict[str, list[Path]]:
    """Run the full pipeline and return ``{stage: [output paths]}``.

    Intermediate typed Python always lands in ``<out>/langspec_python`` so it
    can be inspected before/independently of the target language output.
    AssemblyScript and ``typescript-jree`` are emitted directly from Java by
    separate backends. When ``verify`` is true, Rust is type-checked with
    ``rustc``, Go is built with ``go build ./...``, JAQ is compiled with
    ``javac --release 6``, AssemblyScript is compiled to WASM/WAT with ``asc``,
    and JREE TypeScript is type-checked with ``tsc``.
    """
    root = Path(out_dir)
    java_files = _collect_java(inputs)
    python_dir = root / "langspec_python"
    python_files = to_pyq(java_files, python_dir)

    results: dict[str, list[Path]] = {"python": python_files}
    if stop_after_python:
        return results

    for lang in langs:
        if lang == ASSEMBLYSCRIPT:
            results[lang] = to_assemblyscript(java_files, root / lang)
            if verify:
                verify_assemblyscript_files(results[lang])
            continue

        if lang == TYPESCRIPT_JREE:
            results[lang] = to_typescript_jree(java_files, root / lang)
            if verify:
                verify_typescript_jree_files(results[lang])
            continue

        results[lang] = to_target(python_files, lang, root / lang, py_root=python_dir)
        if verify and lang == "rust":
            verify_rust_files(results[lang], root / lang)
        if verify and lang == "go":
            verify_go_files(results[lang], root / lang)
        if verify and lang == "jaq":
            verify_jaq_files(results[lang])
    return results
