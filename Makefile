.PHONY: setup check validate demo verify jree jree-verify test clean
.PHONY: jaq2pyq jaq2as jaq2jree pyq2x java2x

UV ?= uv
VENV := .venv
BIN := script
PYTHON := $(VENV)/bin/python
# Generated ANTLR files and vendored py2many follow their own upstream style.
LINT_PATHS := conftest.py tests \
	src/jaq2pyq/__init__.py src/jaq2pyq/cli.py src/jaq2pyq/packages.py \
	src/jaq2pyq/transpiler.py \
	src/jaq2as src/jaq2jree src/pyq_common \
	src/pyq2x/__init__.py src/pyq2x/cli.py src/pyq2x/go_module.py \
	src/pyq2x/rust_crate.py \
	src/pyq2x/py2many/pyjaq src/pyqcli

setup: ## Create a local Python 3.12 venv and install all toolchains
	$(UV) python install 3.12
	$(UV) sync --frozen --extra test
	npm ci

check: ## Run the full gate: tests, lint, wheel build, AS/JREE verification
	$(PYTHON) -m pytest -q tests
	$(PYTHON) -m black --check $(LINT_PATHS)
	$(PYTHON) -m flake8 $(LINT_PATHS) --exclude conformance/golden/jaq/expected/pyq
	bash -n $(BIN)/*
	$(UV) build --wheel --out-dir dist
	npm run as:verify
	npm run jree:verify

validate: check ## Alias for check

jaq2pyq: ## Emit PYQ from examples/
	$(BIN)/jaq2pyq examples --outdir out/pyq

jaq2as: ## Emit AssemblyScript from examples/
	$(BIN)/jaq2as examples -o out/as

jaq2jree: ## Emit TypeScript/JREE from examples/
	$(BIN)/jaq2jree examples -o out/jree

pyq2x: jaq2pyq ## Emit a target language from the generated PYQ
	$(BIN)/pyq2x --rust --outdir out/rust out/pyq/*.py

java2x: ## Default pipeline: JAQ -> PYQ -> targets, plus direct JAQ emitters
	$(BIN)/java2x examples --out out --lang rust --lang assemblyscript

demo: pyq2x jaq2as ## Emit PYQ, Rust, and AssemblyScript

verify: ## Generate and compile/type-check generated targets
	$(BIN)/java2x examples --out out --lang rust --lang assemblyscript --lang jaq --verify

jree: jaq2jree ## Generate experimental JREE TypeScript output

jree-verify: ## Generate and type-check experimental JREE TypeScript output
	$(BIN)/java2x examples --out out --lang typescript-jree --verify

test: ## Run emitter conformance and cross-stage pipeline tests
	$(PYTHON) -m pytest -q tests

clean: ## Remove generated output
	rm -rf out dist
