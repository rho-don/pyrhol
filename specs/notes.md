# JAQ/ PYQ Notes

## Access modifiers

Target mapping (capability/default; widen only when scope model unavailable, never narrow).

| Target | public | package-visible | private/ `_p_name` |
|--------|------------------|--------------------|---------------------|
| JAQ | `public` | implicit or `protected` | `private` |
| PYQ | `name` | `_name` convention | `_p_name` |
| Python | `name` | `_name` convention (internal) | `_name` advisory (no `__` synthesis) |
| Rust | `pub` | `pub(crate)` (widen to `pub` only when crate scope unavailable) | `pub(crate)` on fields (crate construction), no `pub` |
| Go | Exported | widen to Exported in package mode (no cross-package access); unexported when flat | widen to Exported in package mode |
| Kotlin | `public` | `internal` if package≈module, else widen | `private` |
| D | `public` | `package` (exact) | `private` |
| C++ | `public:` | widen to `public:` | `private:` |
| TS/JREE | `public` | widen to `public` | `private` |
| AssemblyScript | `public` | widen to `public` | `private` |
| Dart | `name` | widen to public / library-private only if modeled | `_name` |
| Nim/V/Julia/Zig | public/export | module/file-private only if package modeled, else widen | module/file-private (may widen) |

## Best practices

> Free your mind! -- Morpheus

Write for the transpilers, not only for one compiler.

- 'KISS':
  Keep it small and simple: 'Plain Old Java' aimed at multi-usage, and a very
  basic form of typed Python. Prefer a wrapper over a feature that JAQ or PYQ
  'lack'.
- 'Contain':
  Keep non-portable code in one place: when something needs a library call or
  shape that only some targets have, hide it behind a small class or interface
  instead of letting it spread through the call graph. An adapter is usually
  cheaper than teaching every target the feature.
- 'Immute':
  Declare immutability and honor it: `final`/`Final` means the binding never
  points elsewhere; share `bytes` and `Tuple` rather than mutable arrays, and
  copy at a boundary (`clone()`, `Arrays.copyOfRange`) instead of handing out
  an array you still mutate. Immutability is a contract, not a check.
- 'Package':
  Utilize packaging: a JAQ `package a.b` becomes the PYQ directory `a/b/`,
  and `pyq2x` mirrors that tree into targets that use modules. Keep the
  dependency graph acyclic.
- 'Delegate':
  Make use of concurrency and deep immutability. As much as JAQ and PYQ
  (unfortunately) need to lack concurrency, make use of their mother and
  target languages' support: Immutability is a life saver when things
  go parallel, but not always possible. Then try to package code in
  a way that the package applies to only one thread at a time.

Avoid, because a target will reject it or silently rename it:

- target-language keywords as identifiers, and leading `_` where it would
  collide (jaq2pyq strips one and warns, so `_name` and `name` can merge);
- library calls outside the mapped surface (`length`, `size`, `equals`,
  `contains`, `Math.abs`, the supported `String` methods);
- overloaded methods, which collide once signatures are erased;
- `null`: initialize from literals instead;
- `switch` fallthrough and labeled `break`/`continue`.

Take transpiler warnings seriously: each one marks a rename or an inference
that may change meaning downstream.

## Java front-end gaps and details about jaq2pyq

JAQ is deliberately small. jaq2pyq does not translate:

- `continue` is out of scope;
- nested classes are out of scope;
- generics and collections (`List<T>`, `Map<K,V>`, `new ArrayList<>()`) are out
  of scope.

Constructors are lowered to `__init__`. The normative JAQ subset still limits
constructor bodies to direct field assignments, but the visitor also lowers
other otherwise-supported statements when present.

Exceptions are limited to `Exception`/`RuntimeException`: `throw`, `throws`,
and `try`/`catch`/`finally` are translated. User-defined exception types and
try-with-resources are not supported.

Simple user classes are supported: constructors assign parameters or simple
expressions to fields, `this` and bare field names lower to `self.<field>`,
instance methods receive `self`, and `new Foo(args)` becomes `Foo(args)`.
Field-bearing classes are emitted as dataclasses so `pyq2x` generates real
structs rather than constants.

Packages are preserved: `package a.b;` writes `a/b/<Class>.py`, so a PYQ
package is the directory tree (Python style; there is no package statement).
An explicit `import a.b.C;` becomes `from a.b.C import C`, a wildcard import
expands to the workspace types the source mentions, and a same-package
reference becomes an explicit import of the sibling module. `java.*` and
`javax.*` imports name platform types and are dropped, as are `import static`
declarations, which a module-level import cannot express. Cross-file type and
member references are renamed to the access-encoded PYQ spelling (`_Helper`,
`_bump`), and `pyq2x` runs in directory mode so the target mirrors the tree.
Method calls outside known library mappings are emitted syntactically with
their receiver preserved; no type-based dispatch is inferred.

Rust assembles the tree into one crate: `lib.rs` plus a `mod.rs` per package,
imports lowered to `crate::a::b::C::Name`, and `--verify` compiles the crate
root. Go assembles the tree into one module (`go.mod`, module `pyq`) with one
package per directory; imports become dot imports of `pyq/<dir>` so references
stay unqualified. A class gains an exported `New<Type>` constructor, instance
methods are exported, and static methods become package functions named
`<Type><Method>` (so `Helper.bump()` lowers to `HelperBump()`). Go has no
cross-package access to unexported fields or methods, so package mode widens
the class surface to exported identifiers; direct cross-package field access is
not supported (use methods), and `--verify` runs `go build ./...`. JAQ
round-trips the package (`package a.b;` and `import a.b.C;`). The C++ backend
still names a header/module that the generator does not produce, so packaged
C++ is deferred to `specs/TODO.md`; the AssemblyScript and JREE emitters also
bypass PYQ and stay flat.

Simple enums become Python `IntEnum` classes; a single string-valued
constructor field uses a `(str, Enum)` mixin. Fieldless constants get explicit
ordinal values, while constructor-valued constants use their literal arguments
as values. Enum constant class bodies, more than one constructor field,
float-valued constructor fields, static fields, and enum methods are rejected.
A `switch` over an enum or integer subject is lowered to `if`/`elif`/`else`;
enum case labels are qualified with the switched enum type (`case RED:` becomes
`color == Color.RED`). Non-final case groups must end in `break`, `return`, or
`throw` so Java fallthrough cannot occur. A simple unlabeled `break` inside
`while` or either `for` form is emitted as the loop's `break`; labeled `break`
and `continue` are rejected.

Simple interfaces become `typing.Protocol` classes with method signatures only.
Classes list implemented interfaces as bases, and the Rust backend lowers the
protocol to a trait plus an `impl Trait for Class` block that delegates to the
class's inherent methods. Interface inheritance, fields, nested types,
generics, and default/static methods are rejected.

Others:

- classic `for (int i = 0; i < n; i++)` becomes an init plus a `while` with the
  update at the end of the body; enhanced `for (T x : xs)` becomes `for x in xs`;
- array declarations get a `List[T]` annotation, `new T[n]` becomes
  `[0 for _ in range(n)]` (py2many emits invalid Rust for `[0] * n`),
  `new T[] {a, b}` becomes a list literal, and indexing/assignment work;
  `final` arrays instead become `bytes` (`byte[]`) or `Tuple[T, ...]`, with
  literal initializers frozen into `bytes([...])` / tuple literals;
- array copies: `a.clone()` becomes `a[:]`, and
  `Arrays.copyOfRange(a, lo, hi)` becomes `a[lo:hi]` under the restricted
  contract in `specs/pyq.md`; `System.arraycopy` is rejected;
- `int a = 1, b = 2;` is split into separate statements;
- `cond ? a : b` becomes `a if cond else b`;
- mapped calls: `length()`/`size()` → `len(...)`, `.length` → `len(...)`,
  `equals(x)` → `== x`, `Math.abs(x)` → `x if x >= 0 else -x`,
  `contains(x)` → `x in ...`, and `toLowerCase`/`toUpperCase`/`trim`/
  `startsWith`/`endsWith`/`replace`/`split` → their Python `str` equivalents;
- shifts preserve Java semantics; `jaq2pyq` lowers them per the table below,
  and `jaq2as` emits native shifts with explicit `i32`/`i64` promotion.

Shift expressions in `jaq2pyq` (the distance is masked, and `byte`/`char`
operands are promoted to `int`):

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
array elements such as `long[] v; v[0] >>> n` pick the mask from the element
type. `pyq2x --jaq` recognizes these canonical forms and folds them back:
`cast(i32, cast(u32, x) >> n)` becomes `x >>> n`, the signed casts become
Java's integer promotions, and `i8`/`u16` narrowing casts become `(byte)` and
`(char)`. `jaq2as` emits promoted native shifts instead, for example
`byte r >>>= n` becomes `r = i8(i32(r) >>> i32(n))`.

The AssemblyScript backend shares these front-end additions: it emits native
`for` loops, `new Array<T>(n)`, and `cond ? a : b`, and lowers enhanced `for`
to an index loop because `asc` does not implement iterators.

The workspace's optional AssemblyScript backend reads the same Java parse
tree, so it shares these front-end gaps. It emits explicit AS types and native
control flow rather than consuming this typed-Python dialect; WAT output is a
verification artifact, not the readable deliverable.

## Workspace note: experimental java2typescript + JREE path

`--lang typescript-jree` is an opt-in backend that bypasses py2many and converts
Java with `java2typescript@1.1.0` plus `jree@1.3.0`. It is not an implementation
of this langspec dialect and is not a replacement for the AssemblyScript path.

JREE maps Java `long` to TypeScript `bigint` and Java `int` to `number`. Java's
implicit `int`-to-`long` widening is inserted by a workspace normalizer as
`BigInt(...)` around the `int` operand; without it `tsc` rejects expressions
like `bigint * number`. Generated files are formatted with Prettier and checked
with `tsc --noEmit` when `--verify` is used. java2typescript has its own Java
coverage and conventions (classes extend `JavaObject`, imports come from
`jree`), so fidelity for unsupported Java constructs is whatever that converter
produces. Stage-1 Python is still emitted for inspection, but this target does
not consume it.

## PYQ → JAQ backend limitations

`pyq2x --jaq` (also `java2x --lang jaq`) lowers PYQ back to JDK 6 source level
and is checked with `javac --release 6`. It is deliberately strict: input outside
the JAQ surface is rejected with a located error instead of being guessed at.
`specs/jaq.md` holds the normative summary; its known boundaries are detailed
below.

### Structure and names

- `pyq2x --jaq` derives the package from the PYQ file's path in the tree
  (`com/acme/util/Foo.py` becomes `package com.acme.util;`) and re-emits
  dotted imports; a flat or absolute input path keeps the default package.
  Constructor access is emitted `public` (a widening), and `protected`
  collapses to package-private, as JAQ already treats it.
- Interfaces become Java interfaces. Enums become Java enums with a literal
  `value` field; `.name` becomes `name()` and `.value` reads that field. A PYQ
  `switch` arrives as an `if`/`elif` chain and stays that way. Nested classes
  are rejected.
- Several generated files that reference each other only compile when `javac`
  receives them together; `--verify` compiles the whole target directory in one
  invocation.

### Types and locals

- Java `final` freezes only the binding, so PYQ's deep-immutability intent
  cannot be enforced; simple writes through a `final` binding (`x = ...`,
  `x[i] = ...`, `x.f = ...`) are rejected.
- `u8`/`u32`/`u64` have no JAQ storage type. They appear only in the canonical
  `>>>` lowering, which is recognized and folded back to `>>>`; standalone
  unsigned casts are rejected. `i16`, `u8`, and `float` are rejected as types.
- Casts to `Any`/`Object` are rejected because JAQ has no boxing/unboxing.
- `[0 for _ in range(n)]` for `List[Any]`/`Tuple[Any, ...]` becomes
  `new Object[n]` (null-filled), restoring the original JAQ `new Object[n]`
  that `jaq2pyq` approximated with zeros. `int[]` arrays are zero-filled.
- Restricted PYQ read slices lower to array copies: `a[:]` becomes
  `a.clone()`, and `a[lo:hi]` becomes `java.util.Arrays.copyOfRange(a, lo,
  hi)`. Open-ended slices, steps, negative bounds, and slice assignment are
  rejected.

### Enums and exceptions

- Char-valued enum constructor fields are emitted as `int`: `jaq2pyq` stores
  char literals as their integer codes and does not retain the field type.
- `throw new Exception(...)` and `throw new RuntimeException(...)` both arrive
  as `raise Exception(...)`, so the distinction is lost; raises are emitted as
  `throw new Exception(...)`.
- `throws` clauses are dropped by `jaq2pyq`. The backend re-adds
  `throws Exception` conservatively, by method name, to methods that raise or
  call a raising method or constructor. Over-approximation is possible.

### Formatting and verification

- `google-java-format` is used automatically when
  `lib/google-java-format-1.9-all-deps.jar` and `java` are available. Without
  it, the emitted source is still valid Java but not formatted.
- The reference outputs live in
  `conformance/golden/jaq2pyq2jaq/expected/`. Golden comparisons ignore
  whitespace so they also pass when the formatter is unavailable, while the
  compile test requires `javac --release 6` (JDK 11, which still supports that
  release).
