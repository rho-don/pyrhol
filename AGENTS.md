# AGENTS.md

Working notes for coding agents in this repository.

## What this is

PYQ is a typed subset of Python (`*.py` / `*.pyq` / `*.πρ`) meant to be
transpiled; JAQ is its matching Java subset (JDK 6/8 source level). This is a
standalone workspace with its own `uv` venv and local `node_modules`:

- `src/jaq2pyq/` — JAQ → PYQ (ANTLR Java grammar copied in-tree under `lang/`)
- `src/pyq2x/` — PYQ → Rust, C++, Go, JAQ (JDK 6), … (vendored py2many under
  `py2many/`; `py2many/pyjaq` is the workspace PYQ→JAQ backend)
- `src/pyq_common/` — shared access-prefix (`access.py`) and reserved-keyword
  (`keywords.py`) policy used by `jaq2pyq` and `pyq2x`
- `src/pyqcli/` — `java2x` orchestration, pipeline, and local tool discovery
- `src/jaq2as/`, `src/jaq2jree/` — sibling JAQ emitters that bypass PYQ
- `script/` — wrappers for the console scripts
- `specs/` — normative contracts; `conformance/golden/` + `conformance/extra/` — fixtures
- `lib/google-java-format-1.9-all-deps.jar` — optional formatter for `--jaq`
  (present locally, not tracked; the `--jaq` formatter is skipped without it)

## Setup

```bash
make setup    # uv python install 3.12 + uv sync --frozen --extra test + npm ci
```

Python 3.12 is pinned in `.python-version`; `uv.lock` pins dependencies.
`uv.lock` records the root project as `source = { editable = "." }`, so
`uv sync` installs `pyq-workspace` editable and makes `jaq2pyq`, `pyq2x`, etc.
importable. The root `conftest.py` also puts `src` and `src/pyq2x` on
`sys.path`, so a plain checkout can run pytest without installing; keep it in
sync with `script/_run`.

`asc`, `tsc`, `prettier`, and `java2ts` are installed in the local
`node_modules/`; never install them globally. `make setup` needs network access.
An optional project-local Go toolchain in `.tools/go` is gitignored and not on
`PATH` by default; `pyqcli` puts `.tools/go/bin` on `PATH`, so `--verify` and
`find_tool("go")` use it.

## Commands

```bash
make test       # pytest -q tests
make check      # tests + black + flake8 + bash -n script/* + wheel build + AS/JREE pytest subsets
make validate   # alias for check
make verify     # java2x --verify: rustc + javac --release 6 + asc where present
make jree-verify # generate + tsc type-check typescript-jree

script/java2x conformance/golden/jaq/cases --out out --lang rust --lang assemblyscript
script/java2x conformance/golden/jaq/cases --out out/jaq --lang jaq --verify
script/java2x conformance/golden/jaq/cases/HelloWorld.java --out out --python-only
script/jaq2pyq conformance/golden/jaq/cases/HelloWorld.java --outdir out/pyq
script/pyq2x --rust --outdir out/rust out/pyq/HelloWorld.py
script/pyq2x --jaq --ignore-formatter-errors --outdir out/pyq2jaq out/pyq/HelloWorld.py

.venv/bin/python -m pytest tests/golden/test_jaq2pyq.py -q
.venv/bin/python -m pytest tests/golden/test_jaq2pyq.py -q -k Shifts
script/clean_all          # remove out/, dist/, build/, caches (use -n to preview)
```

- Run pytest from the repo root. Imports come from the editable install and/or
  the root `conftest.py` (`src` + `src/pyq2x`).
- `script/_run` prefers `PYQ_PYTHON`, then `.venv/bin/python`, then `python3`, and
  sets `PYTHONPATH` to `src` and `src/pyq2x`. Use the wrappers rather than
  importing vendored packages directly.
- `java2x` defaults to `rust`; repeat `-l/--lang`. Intermediate PYQ always
  lands in `<out>/langspec_python`, mirroring JAQ packages (`package a.b;`
  becomes `langspec_python/a/b/`); `--python-only` stops before targets.
  `--lang jaq` is PYQ→JAQ; `assemblyscript`/`typescript-jree` bypass PYQ and
  come straight from `jaq2as`/`jaq2jree`.
- PYQ→JAQ is `script/pyq2x --jaq`. Output targets JDK 6
  (`javac --release 6 -Xlint:-options`); it is formatted with
  `lib/google-java-format-1.9-all-deps.jar` only when `java` and that jar are
  present, so pass `--ignore-formatter-errors` (as the tests do) when they are
  not.
- `make check` runs the pytest suite, including the AS/JREE verification
  subsets, so it does invoke `rustc`/`asc`/`tsc`/`javac` when those toolchains
  are present; the affected tests skip when one is absent. `make verify` and
  `make jree-verify` drive the generators explicitly. Because of those skips, a
  green suite does not prove the toolchains ran.
- Generated Rust is library-style (no `fn main`); verify with
  `rustc --edition=2021 --crate-type=lib --emit=metadata`.
- There is no in-tree CI; `make check` is the intended gate. It needs the test
  extra (`make setup`) and, for a shared venv, the root `conftest.py` keeps
  tests importable.
- The Makefile sample targets (`jaq2pyq`/`jaq2as`/`jaq2jree`/`pyq2x`/`java2x`/
  `demo`/`verify`/`jree`/`jree-verify`) run over `examples/`; use
  `conformance/golden/jaq/cases/` (shared Java inputs) for focused runs.
  `make check` does not use `examples/`.

## Architecture rules

- `specs/pyq.md` and `specs/jaq.md` are normative. If behavior and spec
  disagree, decide which is intended and change the other deliberately.
  `specs/notes.md` (user guidance), `specs/TODO.md` (gaps and options), and
  `specs/checklist.md` (implementation and golden coverage) are
  descriptive/non-normative.
- Package boundary is test-enforced (`tests/test_boundary.py`): `pyqcli` must
  not import `py2many`; only `pyq2x` may reach into the vendored transpiler.
  `pyqcli` drives stages through `pyq2x` and the `jaq2*` packages.
- Generated PYQ is not runnable Python — it uses pseudo-types such as `i32`.
  Debug the transpilers, not `out/langspec_python/*.py`.
- Access/visibility travels as identifier prefixes in PYQ: public `name`,
  package/internal `_name`, private `_p_name`. `src/pyq_common/access.py` is the
  shared source of truth; when changing name handling, update declarations and
  references consistently, and never narrow visibility when lowering to a
  target that cannot express the scope. JAQ packages become PYQ directories and
  explicit imports (`jaq2pyq/packages.py`); cross-file references must use the
  same access-encoded names as the declarations. Packaged PYQ output becomes
  one Rust crate: `pyq2x/rust_crate.py` writes `lib.rs`/`mod.rs`, imports use
  `crate::` paths, and `--verify` compiles the crate root. Go package mode is
  one module (`pyq2x/go_module.py` writes `go.mod`, module `pyq`), one package
  per directory, dot-imported; classes get `New<Type>` constructors, methods
  are exported, statics become `<Type><Method>` functions, and `--verify` runs
  `go build ./...`. Flat Go output keeps `package main`.
- Reserved names use one canonical escape rule: append a single `_`
  (`src/pyq_common/keywords.py`). `jaq2pyq` normalizes at the JAQ boundary;
  `pyq2x` applies the superset for the selected target. Keep both stages in sync.
- The runtime version lives only in `src/pyq_common/version.py`.
  `pyproject.toml` reads it through setuptools' `attr:` directive, and every
  console script (`jaq2pyq`, `jaq2as`, `jaq2jree`, `pyq2x`, `java2x`) has a
  `--version` flag that prints it. `package.json` and `package-lock.json`
  mirror the same version, and `tests/behavior/test_version.py` pins it in a
  literal `VERSION` constant. Bump all of them together, run `uv lock`, and
  check the wheel reports the same version.
- `LINT_PATHS` in the `Makefile` is authoritative: generated
  `src/jaq2pyq/lang/` and most of the vendored `src/pyq2x/py2many/` are excluded,
  but `py2many/pyjaq`, `pyq_common`, `jaq2as`, and `jaq2jree` are linted. The
  workspace Go transpiler patches live in the vendored `pygo` package.
  Prefer changing workspace code; keep any vendored patch minimal and justified.
- A new py2many backend must be registered in `pyproject.toml` under both
  `[tool.setuptools] packages` and `[tool.setuptools.package-dir]`
  (`make check` builds a wheel); add its workspace code to `LINT_PATHS` too.

## Tests and goldens

- `tests/golden/` — exact comparisons against `conformance/golden/`:
  - `jaq/cases/*.java` → `jaq/expected/pyq/*.py` (black-formatted) and `jaq/expected/as/*.ts`
  - `jaq2pyq2rust/expected/` — PYQ → Rust goldens; input is the checked-in
    `jaq/expected/pyq/*.py`, and stems must match `jaq/cases/`.
  - `jaq2pyq2jaq/expected/` — PYQ → JAQ (JDK 6) goldens. Input is
    `jaq/expected/pyq/*.py`; comparison ignores whitespace, and a test asserts
    the PYQ/JAQ golden stem sets match, so add both together.
  - `pyq2x/` — direct PYQ → Rust goldens from the copied py2many corpus.
- `conformance/extra/` — extension- and package-mode fixtures
  (`pyq2x_extn/`, `pyq2x_pkg/`, `jaq2pyq_pkg/`).
- `tests/behavior/` — semantics, CLI, version, and cross-stage pipeline
  assertions.
- `tests/pyq2x/` — portable py2many unit tests.

`tests/golden/test_jaq2pyq.py` formats emitted PYQ with pinned black before
comparing, so black is part of the test extra. `test_jaq2pyq2jaq.py` drives
`pyq2x --jaq --ignore-formatter-errors` and, when `javac` is present, compiles
each golden with `--release 6 -Xlint:-options`. When adding a language feature,
add the Java (or PYQ) input under the owning stage's `conformance/golden/` tree
(shared Java cases live in `jaq/cases/`), regenerate the expected output, and
check the golden diff by hand — a regenerated golden that silently changes
unrelated output is a bug. Prefer a focused behavior test for semantics a single
golden file cannot express.

## Style

- Format with the pinned `black==24.10.0`; lint with `flake8`
  (`.flake8`: max line length 120, ignores E203/W503). Only `LINT_PATHS` in the
  `Makefile` is checked, not the whole tree.
- Python: 4-space indent, type annotations where the surrounding code uses
  them, `Path` over string paths.
- Comments explain intent or non-obvious lowering decisions, not restatements
  of the code.
- Write URLs with spaces (for example `https: // example.com`) to quote a source
  without creating a clickable link; this spacing is intentional, not a typo.

## Agent workflow

`AI_DISCLOSURE.md` records the maintainer's rules for AI agents: do not commit
or push (leave changes uncommitted for review); work exclusively inside this
repository; put temporary files in a `tmp/` subfolder and clean them up (ask
before using `/tmp`); do not modify `.git/`. Experiment freely as long as
`git reset` can undo it.

## Scope discipline

`specs/TODO.md` lists deliberate out-of-scope items (inheritance, generics,
collections, `continue`, nested classes, richer enums/interfaces, etc.). Do not
implement them incidentally while fixing something else; note the limitation
instead. JAQ support is intentionally a small, documented subset.
