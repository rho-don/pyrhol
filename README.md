# PYrhoL/ PYQ

Transpiler for subsets of Java, Python, Rust, Typescript, AS (WIP !, merge requests are welcome)


<img src="assets/pyrhol-icon.svg" alt="PYrhoL icon: ΠΡ pillars" width="112" align="right">


> Free your mind! -- Morpheus

PYrhoL is the pyrolytic variant of Python, abbreviated as PYQ with a ligature
of ΠΡ as logo.

Based on py2many, decaf2many, and ANTLR (see below), it is accompanied by JAQ,
a corresponding subset of Java (JDK 6/8), which is to be transpiled into PYQ.

WIP ...

Copyright (c) 2026  Roland Horsch < gx work
s .at. ma il.de > for the presented form.

See the (top-level) LICENSE file (= MIT) and (!) the details in the final section
of this file.

Please inform the author in case of potential (and certainly unintended)
conflicts.

Regarding AI assistance: see final section of this file.

## JAQ/ PYQ

PYQ is a typed subset of Python — with `*.py` files as sources,
usable in a 'normal' Python workspace, but with the intention of being
transpiled into other languages — and the optional source file
naming of `*.pyq` or `*.πρ`, in order to be explicit.

The langspec of PYQ ([`specs/pyq.md`](specs/pyq.md)) is the contract between
the two sides of the pipeline:

- [`jaq2pyq`](src/jaq2pyq) translates JAQ, the Java subset described in
  [`specs/jaq.md`](specs/jaq.md), to PYQ.
- [`pyq2x`](src/pyq2x) translates PYQ to Rust, C++, Go, JAQ (JDK 6 level),
  and the other py2many targets.
- [`pyqcli`](src/pyqcli) is the thin `java2x` CLI that composes them.
- [`jaq2as`](src/jaq2as) and [`jaq2jree`](src/jaq2jree) are sibling JAQ
  emitters: they read the same Java inputs but bypass PYQ.

The JAQ subset of Java includes simple user classes with simple constructors.
Generated PYQ states Java return types explicitly.
Both PYQ and JAQ have a special focus on deep immutability. See the
specs for the full supported subset.

## Layout

```text
specs/                     normative PYQ + JAQ specs; notes, TODO, and checklist
conformance/golden/        exact-input/output goldens grouped by pipeline stage
conformance/extra/         fixtures for extension- and package-mode transpilation
examples/                  sample-derived Java programs
src/jaq2pyq/               JAQ -> PYQ (ANTLR parser copied in-tree)
src/jaq2as/                JAQ -> AssemblyScript
src/jaq2jree/              JAQ -> TypeScript/JREE
src/pyq2x/                 PYQ -> targets (py2many copied in-tree)
src/pyq_common/            shared access-prefix and reserved-keyword policy
src/pyqcli/                java2x orchestration and shared tool discovery
script/                    wrappers for every command
lib/                       optional google-java-format jar for --jaq
tests/golden/              exact conformance comparisons
tests/behavior/            semantics, CLI, and cross-stage assertions
tests/pyq2x/               portable py2many unit tests
```

## Setup

The workspace is standalone: it has its own Python 3.12 venv (`uv`) and its
own `node_modules`.

```bash
make setup          # uv python install 3.12 + uv sync --frozen --extra test + npm ci
make check          # pytest, black, flake8, shell syntax, wheel build, AS/JREE checks
```

`.python-version` pins Python 3.12 and `uv.lock` pins the Python dependencies.

## Commands

`script/java2x` is the day-to-day command. The wrappers prefer `PYQ_PYTHON`,
then `.venv/bin/python`, then `python3` on PATH, and set `PYTHONPATH` for the
in-tree packages.

```bash
script/java2x examples --out out --lang rust --lang assemblyscript
script/java2x examples --out out/jaq --lang jaq --verify
script/java2x examples --out out/jree --lang typescript-jree --verify
script/jaq2pyq examples/HelloWorld.java --outdir out/pyq
script/jaq2as examples/CmyBits.java -o out/as
script/jaq2jree examples/Numbers.java -o out/jree
script/pyq2x --rust --outdir out/rust out/pyq/HelloWorld.py
make test
make validate
```

The console scripts (`jaq2pyq`, `jaq2as`, `jaq2jree`, `pyq2x`, `java2x`,
`java2rust`) are declared in `pyproject.toml`; an editable install
(`uv pip install -e .`) puts them inside `.venv/bin`.

## Based on

- py2many — https: // github.com/ adsharma/py2many (=> src/pyq2x/py2many/)
- decaf2many — https: // github.com/ adsharma/decaf2many (=> src/jaq2pyq/)
- ANTLR Java grammar — https: // github.com/ antlr/grammars-v4/tree/master/java/java
  (=> src/jaq2pyq/lang/JavaLexer.g4, JavaParser.g4)
- ANTLR Javadoc grammar — https: // github.com/ antlr/grammars-v4/tree/master/javadoc
  (=> src/jaq2pyq/lang/JavadocLexer.g4, JavadocParser.g4)
- ANTLR Python grammars — https: // github.com/ antlr/grammars-v4/tree/master/python
- ANTLR Rust grammar — https: // github.com/ antlr/grammars-v4/tree/master/rust

## Regarding the license and AI assistance

This repository is based on the ones mentioned above, plus the dependencies defined
for uv, plus other code pieces from the author's other repositories.

The changes in the implementations are done mostly by AI agents (OpenCode and
Freebuff, using their default models (Big Pickle, Deepseek)), according to the specs,
design texts, additional code samples, and guidance provided by Roland Horsch,
and reviewed by Roland Horsch. See [`AI_DISCLOSURE.md`](AI_DISCLOSURE.md).

To the best of my knowledge, the code provided should be compatible with the MIT
license of the top-level LICENSE file (cf. license files and copyright notices
in the included subdirectories, and LICENSE-THIRD_PARTY.md, which reproduces the
full license texts):

- py2many (https: // github.com/ adsharma/py2many):
  - (c) 2015 Lukas Martinelli
  - (c) 2019 Julian Konchunas
  - (c) 2020 Arun Sharma
- decaf2many (https: // github.com/ adsharma/decaf2many):
  - Copyright (c) 2021, Arun Sharma
- Grammars-V4 (as of 2026-12-09):
  According to https: // github.com/ antlr/grammars-v4/blob/master/House_Rules.md:
  'There is no single license for the Antlr4 grammars. Some of the grammars on
  the tree were forward-ported from grammrs-v3 and in those cases the original
  author information was usually included. Many of the grammars have licensing
  information in the .g4 file(s).'

In any case, please make sure:

- Redistributions of source code must retain the copyright notices and the
  disclaimer(s).
- The names of the authors may not be used to endorse or promote products
  derived from this software without specific prior written permission.

Overview of other contained copyright notices for their original code (cf. Git
history of this repository):

|  |  |
|--|--|
| RustLexer, RustParser | (c) 2010 The Rust Project Developers |
| Test | (c) 2013 Terence Parr |
| JavaLexer, JavaParser | (c) 2013 Terence Parr, Sam Harwell |
| Python3Lexer, Python3Parser | (c) 2014 Bart Kiers |
| Java8Lexer, Java8Parser | (c) 2014 Terence Parr, Sam Harwell |
| Java9Lexer, Java9Parser | (c) 2014 Terence Parr, Sam Harwell |
| PythonLexer, PythonParser | (c) 2014 Bart Kiers, bart@big-o.nl |
| Javadoc | (c) 2016 Pascal Gruen |
| Java9 | (c) 2017 Chan Chung Kwong |
| JavaLexer, JavaParser | (c) 2017 Ivan Kochurkin (upgrade to Java 8) |
| CodepointRangeScanner | (c) 2019 Student Main |
| Java8Lexer | (c) 2019 Student Main (Make it universal) |
| Python | (c) 2019 Dmitriy Litovchenko, Dmitry.Litovchenko1@yandex.ru, Positive Technologies |
| Python | (c) 2019 Ivan Kochurkin, kvanttt@gmail.com, Positive Technologies |
| Python | (c) 2019 Nikita Subbotin, sub.nik.and@gmail.com, Positive Technologies |
| Rust | (c) 2020-2022 Student Main |
| Java | (c) 2021 Michał Lorek (upgrade to Java 11) |
| Python | (c) 2021 Robert Einhorn |
| JavaLexer, JavaParser | (c) 2022 Michał Lorek (upgrade to Java 17) |

(Impressum: IMPRESSUM.md @ github.com/dib2x/dib2x.github.io =
https://github.com/dib2x/dib2x.github.io/blob/main/IMPRESSUM.md)

