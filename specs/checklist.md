# Implementation checklist

Descriptive, non-normative status of the transpilers, their lowering choices,
and the conformance fixtures that exercise them. The intended subsets are
normative in `specs/jaq.md` and `specs/pyq.md`; the gap backlog is in
`specs/TODO.md`.

## Pipeline and emitters

```
JAQ (Java) --jaq2pyq--> PYQ --pyq2x--> Rust, C++, Go, Kotlin, D, ... , JAQ
             \--jaq2as---------------> AssemblyScript
              \--jaq2jree------------> TypeScript/JREE
```

| Stage | Package | Input → output | Note |
| --- | --- | --- | --- |
| `jaq2pyq` | `src/jaq2pyq` | JAQ → PYQ | ANTLR Java 8 front end for JAQ |
| `pyq2x` | `src/pyq2x` | PYQ → target | vendored py2many backends |
| `jaq2as` | `src/jaq2as` | JAQ → AssemblyScript | bypasses PYQ |
| `jaq2jree` | `src/jaq2jree` | JAQ → TypeScript/JREE | bypasses PYQ |

`pyq2x` targets: `cpp`, `dart`, `dlang`, `go`, `jaq`, `julia`, `kotlin`,
`lean`, `mojo`, `nim`, `python`, `rust`, `smt`, `vlang`, `zig`. `rust` is the
default. `assemblyscript` and `typescript-jree` are dispatched by `java2x` to
`jaq2as`/`jaq2jree` directly.

## Golden case inventory (JAQ)

All 15 cases in `conformance/golden/jaq/cases/` have PYQ, AssemblyScript,
Rust, and JAQ-round-trip goldens. The stems are kept in sync across
`jaq/expected/pyq`, `jaq/expected/as`, `jaq2pyq2rust/expected`, and
`jaq2pyq2jaq/expected`.

| Case | JAQ surface | PYQ surface |
| --- | --- | --- |
| `ArrayCopy` | array `clone()`, `Arrays.copyOfRange`, `final` arrays | `a[:]`, `a[lo:hi]`, `Final[Tuple[i32, ...]]` |
| `CastObject` | `Object[]`, `(int[])`, `(String)` reference casts | `List[Any]`, `cast(List[i32], ...)`, `cast(str, ...)` |
| `ControlFlow` | `if`/`else`, `while`, `&&`, `void`, early return, `println` | `if`/`while`/`and`, `None`, `print` |
| `EnumSwitch` | fieldless enum; enum/int `switch`; grouped cases; `default` | `IntEnum` plus `if`/`elif`/`else` |
| `EnumValue` | enum literal constructor field; `.value`; `.name()` | `IntEnum` values; `.value`; `.name` |
| `Expression` | locals and arithmetic | inferred locals and arithmetic |
| `HelloWorld` | class; `static main`; `System.out.println`; parameters/return | class; `@staticmethod`; `print`; annotations; `List[str]` |
| `Immutability` | `final` local/parameter/array/enhanced-`for` | `Final`, `bytes`, `Tuple`, frozen parameters |
| `Interfaces` | interface signatures; `implements`; constructor; methods | `typing.Protocol`; bases; `@dataclass` |
| `LoopBreak` | classic/`while`/enhanced loops; `break`; `++` | `while`; `for ... in`; `break`; `+=` |
| `NumericCasts` | checked casts among `byte`/`char`/`int`/`long`/`double` | `cast(i8/u16/i32/i64/float, ...)` |
| `ObjectArrays` | `Object[]`; `new Object[n]`; object literal array; `final`; indexing; `.length` | `List[Any]`/`Tuple[Any, ...]`; comprehension; `len`; indexing |
| `SampleFeatures` | `static final` constant; multi-declarator locals; both `for` forms; bitwise \|; `Math.abs`; ternary | module constant; split locals; loops; \|; lowered `abs`; conditional expression |
| `Shifts` | `<<`/`>>`/`>>>`; compound shifts; byte/char promotion; `long`; array element | masked shifts with `u32`/`u64` intermediates and narrowing casts |
| `UserClass` | user class; constructor; `this`; instance field/method; `new` | `@dataclass`; `__init__`; `self`; instance methods |

### Extra fixtures

| Fixture | Surface |
| --- | --- |
| `conformance/extra/jaq2pyq_pkg/cases` | `package a.b;`, explicit/wildcard imports, default package, package-private `Helper`, `private` field, static cross-file calls |
| `conformance/extra/pyq2x_extn/cases` | hand-written PYQ → Rust in `--extension` (pyo3) mode |
| `conformance/extra/pyq2x_pkg/pkg1` | hand-written PYQ package → Rust directory mode |

The package fixture is checked by behavior tests (PYQ directory layout,
imports, access encoding, Rust crate, Go module, JAQ round-trip), not by the
main golden set. Flat-only emitters (`jaq2as`, `jaq2jree`) reject duplicate
stems instead of mirroring packages.

## PYQ → Rust corpus

`conformance/golden/pyq2x/cases/` holds 77 copied py2many cases; 43 have Rust
goldens in `conformance/golden/pyq2x/expected/`. The rest are either
parser-limited or have only other-target goldens (`.v`, `.lean`, `.smt`), so
they do not run through the Rust golden test.

Cases with Rust goldens, by feature:

| Area | Cases |
| --- | --- |
| literals, builtins, printing | `hello_world`, `print`, `stdlib_str`, `byte_literals`, `built_ins`, `fstring`, `ifexp` |
| numeric operators, casts, inference | `bitops`, `cast_any`, `cast_numeric`, `infer`, `infer_ops` |
| control flow and algorithms | `loop`, `binit`, `bubble_sort`, `comb_sort`, `fib`, `fib_with_argparse` |
| functions and closures | `lambda`, `simple_lambda`, `coverage` |
| classes and OOP | `classes`, `cls`, `rect`, `object_arrays`, `final_types` |
| containers and globals | `dict`, `nested_dict`, `global`, `global2` |
| enums | `int_enum`, `str_enum` |
| exceptions and contracts | `assert`, `verified_sort`, `comment_unsupported` |
| modules and I/O | `import_tests`, `sys_argv`, `sys_exit`, `with_open`, `langcomp_bench` |
| async and generators | `asyncio_case`, `gen_exp` |
| algebraic data types | `sealed` |

No Rust golden (34): `async`, `comparison`, `complex`, `datatypes`,
`datatypes_base`, `delete`, `demorgan`, `demorgan2`, `dependent_types`,
`dict_comp`, `equations`, `equations2`, `exception_names`, `exceptions`,
`generator`, `hello-wuffs`, `invariants`, `lambda_walrus`, `math_func`,
`regex_methods`, `scope`, `smt_types`, `starred`, `stdio`, `sudoku`, `sudoku2`,
`test_dunder`, `test_generators`, `test_star`, `test_walrus_simple`,
`triangle_buggy`, `walrus`, `with`, `yield_from`.

`complex` and `regex_methods` are parser-limited; see `specs/TODO.md`.

## jaq2pyq lowering details

### Declarations and names

- Constructors become `__init__`; `this` and bare field names become
  `self.<field>`; `new Foo(args)` becomes `Foo(args)`. Field-bearing classes
  are emitted as dataclasses so `pyq2x` generates real structs.
- Return types are preserved as explicit PYQ annotations; `static` becomes
  `@staticmethod`; `static final` constants become module-level names.
- Access is encoded in the identifier: `public` → `name`, default/protected →
  `_name`, `private` → `_p_name`. One leading `_` is stripped from the Java
  name first (with a warning) to avoid synthesizing `__`. The prefix is
  rewritten on declarations and references, including `this.field`, calls, and
  type uses.
- Reserved names (Python, Rust, TypeScript, Go, AssemblyScript, and `self`/
  `cls`) get one trailing `_`. Names that already end in `_` move out of the
  way, so a Java `match` cannot collide with a Java `match_`.
- Packages become directories (`package a.b;` → `a/b/<Class>.py`). Explicit
  imports become module imports; wildcard imports expand to the workspace types
  the source mentions; same-package references become explicit sibling
  imports. `java.*`/`javax.*` imports are dropped.

### Statements and control flow

- Classic `for (int i = 0; i < n; i++)` becomes an init plus a `while` with the
  update at the end of the body; enhanced `for (T x : xs)` becomes
  `for x in xs`.
- Simple `switch` becomes an `if`/`elif`/`else` chain; enum labels are
  qualified with the switched type; grouped labels become `or`; `default` may
  be omitted or placed anywhere.
- Boolean literals become `True`/`False`; `cond ? a : b` becomes
  `a if cond else b`; multi-declarator locals are split.
- Unlabeled `break` is emitted directly. `continue`, labeled `break`, and
  switch fallthrough are rejected.

### Types, arrays, and calls

- `int` → `i32`, `long` → `i64`, `byte` → `i8`, `char` → `u16`,
  `double` → `float`, `boolean` → `bool`, `String` → `str`, `Object` → `Any`.
- Arrays get `List[T]` annotations. `new T[n]` becomes
  `[0 for _ in range(n)]`; `new T[] { ... }` becomes a list literal; indexing,
  assignment, and `.length` lower to indexing and `len`.
- `final` arrays become `bytes` (`byte[]`) or `Tuple[T, ...]`, with literal
  initializers frozen into `bytes([...])`/tuple literals and dynamic ones
  wrapped in `tuple(...)`.
- `a.clone()` → `a[:]`; `Arrays.copyOfRange(a, lo, hi)` → `a[lo:hi]`;
  `System.arraycopy` is rejected.
- `length()`/`size()` → `len(...)`, `equals(x)` → `== x`,
  `contains(x)` → `x in ...`, `Math.abs(x)` → `x if x >= 0 else -x`, plus the
  `String` mappings in `specs/notes.md`; `System.out.println`/`print` →
  `print`.
- Simple `final` violations (`x = ...`, `x[i] = ...`, `x.f = ...`, augmented
  assignment through a final binding) are rejected.

### Shifts

The shift distance is masked and `byte`/`char` operands are promoted to `int`:

| JAQ | PYQ |
| --- | --- |
| `int x << n` | `cast(i32, x) << (n & 31)` |
| `int x >> n` | `cast(i32, x) >> (n & 31)` |
| `int x >>> n` | `cast(i32, cast(u32, x) >> (n & 31))` |
| `long x << n` | `cast(i64, x) << (n & 63)` |
| `long x >> n` | `cast(i64, x) >> (n & 63)` |
| `long x >>> n` | `cast(i64, cast(u64, x) >> (n & 63))` |
| `byte b << n` | `cast(i32, b) << (n & 31)` |
| `char c >> n` | `cast(i32, c) >> (n & 31)` |
| `int r >>>= n` | `r = cast(i32, cast(u32, r) >> (n & 31))` |
| `byte r >>>= n` | `r = cast(i8, cast(i32, cast(u32, r) >> (n & 31)))` |
| `char r >>= n` | `r = cast(u16, cast(i32, r) >> (n & 31))` |
| `long r >>>= n` | `r = cast(i64, cast(u64, r) >> (n & 63))` |

`>>>` goes through an unsigned cast so negative operands shift logically;
array elements such as `long[] v; v[0] >>> n` take the mask from the element
type. `pyq2x --jaq` recognizes these canonical forms and folds them back.

### Enums, interfaces, and exceptions

- Simple enums lower to `IntEnum` (with a `str` mixin for string-valued
  constructor fields); fieldless enums use ordinals, constructor-valued enums
  use their literal arguments.
- `jaq2pyq` rejects enum methods, constant bodies, multiple constructor fields,
  float-valued fields, and static fields. Char-valued fields become `int`
  because the field type is not retained.
- Simple interfaces become `typing.Protocol` classes and are added as bases of
  implementing classes. `jaq2as` emits an AssemblyScript `interface` and
  `implements` clause; the Rust backend emits `pub trait` plus
  `impl Trait for Class`.
- `throw`/`throws`/`try`/`catch`/`finally` lower to Python `raise`/`try`/
  `except`/`finally` for `Exception` and `RuntimeException` only. Rust lowers
  them to `Result<T, String>` checks with `?` propagation; AS uses native
  throw/try.

## Backend implementation notes and gaps

### Rust (`pyq2x --rust`)

- Package output is one crate: `lib.rs`, a `mod.rs` per package, and
  `crate::` imports. `--verify` compiles the crate root.
- Access maps to `pub`, `pub(crate)`, or no `pub`; internal defaults to
  `pub(crate)` in the single-crate model.
- `Tuple[T, ...]`/`bytes` map to slices; `Any` storage uses
  `Rc<dyn std::any::Any>`.
- Read slices become owned vectors; exceptions become `Result`; generic
  `Result`/`Ok`/`Error` code remains valid alongside them.

### Go (`pyq2x --go`)

- One module (`go.mod`, module `pyq`), one package per PYQ directory, dot
  imports, `New<Type>` constructors, exported methods, and `<Type><Method>`
  package functions for statics. `--verify` runs `go build ./...`.
- Package mode widens the class surface to exported because Go has no
  cross-package access to unexported fields/methods; use methods instead of
  direct field access. Dot imports cannot disambiguate two packages exposing
  the same simple name.

### C++ (`pyq2x --cpp`)

- Flat output only. Packaged C++ is deferred: it needs header/include
  generation and module naming following the PYQ tree. See `specs/TODO.md`.

### PYQ → JAQ (`pyq2x --jaq`)

- At most one public class per file, and its name must match the file stem;
  other classes are package-private. Top-level functions and class inheritance
  are rejected. Protocols become interfaces and enums become Java enums with
  their literal constructor values.
- The package comes from the PYQ file's path (`com/acme/util/Foo.py` →
  `package com.acme.util;`); a flat or absolute path keeps the default package.
- The canonical `>>>` lowering is folded back to `x >>> n`; numeric casts
  become Java casts with Java integer promotions.
- `Final`, `Tuple[T, ...]`, and `bytes` become `final` bindings and Java
  arrays. Deep immutability remains a JAQ contract, not a JVM guarantee.
- Every Java local needs a type, so unannotated PYQ locals are inferred from
  parameters, assignments, loop iterables, and return types; failure warns and
  assumes `int` (or `Object` for reference-shaped values).
- Read slices become array copies: `a[:]` → `a.clone()`, `a[lo:hi]` →
  `java.util.Arrays.copyOfRange(a, lo, hi)`. Open-ended slices, steps, negative
  bounds, and slice assignment are rejected.
- `throws` is re-added conservatively by method name; exception type is lost
  (both become `Exception`). See `specs/TODO.md`.
- Output is formatted with `lib/google-java-format-1.9-all-deps.jar` when
  available; `--verify` compiles with `javac --release 6`.

### AssemblyScript (`jaq2as`)

- Reads the same Java parse tree, so it shares the front-end additions and
  gaps. Emits native `for`, `new Array<T>(n)`, `cond ? a : b`, explicit AS
  types, native `switch`, `interface`/`implements`, and native try/catch.
- Enhanced `for` becomes an index loop because `asc` does not implement
  iterators. `final` becomes `const`; deep array immutability is not
  expressible. Private members get `private` and no WASM export wrapper; WAT is
  a verification artifact, not the readable deliverable.

### TypeScript/JREE (`jaq2jree`)

- Opt-in path using `java2typescript@1.1.0` plus `jree@1.3.0`; not an
  implementation of this dialect and not a replacement for AssemblyScript.
- Java `long` → `bigint`, `int` → `number`; a normalizer inserts `BigInt(...)`
  around implicit `int`-to-`long` widenings. Files are Prettier-formatted and
  `tsc --noEmit`-checked with `--verify`.
- `protected` is widened to `public`; `final` binding enforcement is not
  implemented.

## Verification checklist

Run from the repo root:

```bash
make check       # pytest + black + flake8 + script syntax + wheel + AS/JREE subsets
make verify      # java2x --verify: rustc + javac --release 6 + asc where present
make jree-verify # generate + tsc type-check typescript-jree
```

Focused runs:

```bash
.venv/bin/python -m pytest tests/golden/test_jaq2pyq.py -q
.venv/bin/python -m pytest tests/golden/test_jaq2pyq2rust.py -q
.venv/bin/python -m pytest tests/golden/test_jaq2pyq2jaq.py -q
.venv/bin/python -m pytest tests/golden/test_pyq2x.py -q
script/java2x conformance/golden/jaq/cases --out out --lang rust --lang assemblyscript
script/java2x conformance/golden/jaq/cases --out out/jaq --lang jaq --verify
```

Goldens must be regenerated deliberately: add the Java (or PYQ) input, produce
every linked golden (PYQ, AS, Rust, JAQ round-trip), and inspect the diff by
hand. A regenerated golden that silently changes unrelated output is a bug.

## Implementation status summary

- [x] JAQ declarations, statements, arrays, casts, shifts, enums, interfaces,
      switch, break, and minimal exceptions lower to PYQ.
- [x] Access prefixes and reserved-name escaping are shared through
      `src/pyq_common/`.
- [x] Rust, Go, and JAQ backends handle the current package model
      (`rust_crate`, `go_module`, package round-trip).
- [x] JAQ→PYQ, PYQ→AS, PYQ→Rust, and PYQ→JAQ golden stems stay in sync.
- [ ] Dedicated access-modifier JAQ fixture and per-target visibility
      assertions.
- [ ] JAQ exception golden (currently behavior-tested only).
- [ ] `jaq2jree` private/`protected` handling.
- [ ] Packaged C++, Go cross-package fields, Rust module privacy.
- [ ] `complex`/`regex_methods` parser limitations, or keep them explicitly
      out of the Rust corpus.
- [ ] Extra JAQ golden cases for the still behavior-only surfaces (packages,
      exceptions, keywords) where a single golden can pin the output.
