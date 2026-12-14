# JAQ/PYQ notes for users

Descriptive, non-normative guidance for writing JAQ and PYQ. The normative
subsets are in `specs/jaq.md` and `specs/pyq.md`; implementation details and
conformance coverage are in `specs/checklist.md`.

## Best practices

> Free your mind! — Morpheus

Write for the transpilers, not only for one compiler.

- 'KISS':
  Keep it small and simple: 'Plain Old Java' aimed at multi-usage, and a very
  basic form of typed Python. Prefer a wrapper over a feature that is
  deliberately not supported by JAQ or PYQ.
- 'Contain':
  Keep non-portable code in one place: hide a target-specific library call or
  shape behind a small class or interface instead of letting it spread through
  the call graph (an adapter is cheaper than teaching every target the
  feature). Program to that interface and compose; use `Any`/`Object` only to
  store and pass references, casting to a concrete type before acting on them.
- 'Immute':
  Declare deep (!) immutability and honor it: `final`/`Final` means the binding
  never points elsewhere. Share `bytes` and `Tuple` rather than mutable arrays,
  and copy at a boundary (`clone()`, `Arrays.copyOfRange`) instead of handing
  out an array you still mutate. (Immutability is a contract, not a check.)
- 'Package':
  Apply modularization: a JAQ `package a.b` becomes the PYQ directory `a/b/`,
  and `pyq2x` mirrors that tree into targets that use modules. Keep the
  dependency graph acyclic.
- 'Delegate':
  Make use of concurrency and deep immutability. JAQ and PYQ deliberately lack
  concurrency syntax, so use the mother and target languages' support in as few
  files as possible:
  - Deep immutability is a special focus of JAQ and PYQ and should be used
    generously; it is a life saver when things go parallel :-)
  - Where you need specific constructs, package the related code so the package
    applies to only one thread at a time, and ensure on the outside that calls
    into the package follow that contract.
- And, of course: composition over inheritance.

**Avoid the following** (a target will reject them, silently rename them, or change
their meaning):

- regarding names and surface:
  - target-language keywords as identifiers, and leading `_` for identifiers in
    JAQ (`jaq2pyq` strips one and warns);
  - overloaded methods, which collide once signatures are erased;
  - shadowing, or reusing a simple name across packages (Go dot imports cannot
    disambiguate);
  - library calls outside the mapped surface (`length`, `size`, `equals`,
    `contains`, `Math.abs`, and the supported `String` methods).
- regarding types and values:
  - `null`: initialize from literals instead;
  - `int` overflow (`int` is `i32`), and logic that depends on it;
  - integer division and `%` with opposite-sign operands: Python floors while
    C/Java/Go truncate, and remainder signs differ, so guard them or keep the
    operands non-negative;
  - `==` or ordering on computed floats;
  - `switch` fallthrough and labeled `break`/`continue`;
  - JAQ/Java toLowerCase() or toUpperCase() without Locale.ROOT;
  - `Set`/`Dict` iteration order.

Take transpiler warnings seriously: each one marks a rename or an inference
that may change meaning downstream.

## Access modifiers

Each entry gives the capability and its default; transpilers widen only when
the target lacks that scope, never narrow.

| Target | public | package/internal | private (`_p_name`) |
|--------|------------------|--------------------|---------------------|
| JAQ | `public` | implicit or `protected` | `private` |
| PYQ | `name` | `_name` convention | `_p_name` convention |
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

A JAQ `protected` member behaves like package-private because JAQ does not
support inheritance. PYQ carries the intent in the identifier prefix, so use
the plain name for public, a single `_` for internal, and `_p_` for private.
Do not start a JAQ identifier with `_`; the JAQ→PYQ stage may strip the
underscore (which can merge `_name` and `name`) and warns.

## Operator and type gotchas

- `int` is `i32`; assume wraparound rather than arbitrary precision.
- Integer division and `%` differ by sign between Python and C/Java/Go. Guard
  mixed-sign cases or keep operands non-negative.
- Do not compare computed floats with `==` or rely on their ordering.
- Shifts follow Java semantics, not Python's:
  - `byte` and `char` operands promote to `int`;
  - the shift distance is masked to 5 bits for `int` and 6 bits for `long`;
  - `>>` is arithmetic, `>>>` is logical (unsigned) and therefore needs an
    unsigned intermediate.
  Write shifts on typed values so the width and mask are unambiguous.
- `==` on objects maps to value equality; reference identity is not part of the
  surface.
- `switch` must not fall through, and labeled `break`/`continue` are not
  supported.
- Do not depend on `Set`/`Dict` iteration order.

## Mapped library calls

Only this small library surface is portable; everything else belongs behind an
adapter.

| JAQ | PYQ |
| --- | --- |
| `x.length()` / `x.size()` | `len(x)` |
| `a.length` (array) | `len(a)` |
| `x.equals(y)` | `x == y` |
| `x.contains(y)` | `y in x` |
| `Math.abs(x)` | `x if x >= 0 else -x` |
| `s.toLowerCase(Locale.ROOT)` | `s.lower()` |
| `s.toUpperCase(Locale.ROOT)` | `s.upper()` |
| `s.trim()` | `s.strip()` |
| `s.startsWith(p)` | `s.startswith(p)` |
| `s.endsWith(p)` | `s.endswith(p)` |
| `s.replace(a, b)` | `s.replace(a, b)` |
| `s.split(d)` | `s.split(d)` |
| `my_enum.name()` | `my_enum.name` |
| `my_enum.value` | `my_enum.value` |

Calls outside these mappings are emitted syntactically with their receiver
preserved; no type-based dispatch is inferred.

## Immutability in practice

- Use `final` in JAQ and `Final[T]` in PYQ for bindings that must never be
  rebound. The marker does not make a mutable array immutable by itself.
- Use `bytes` for `final byte[]` and `Tuple[T, ...]` for other frozen arrays.
  A `final` scalar local must stay non-mutable; a frozen array must not be
  written through.
- `Final` is not applied to function parameters (PEP 591); pass `Tuple`/`bytes`
  when a parameter must be frozen.
- Copy at the boundary: `a.clone()` becomes `a[:]`, and
  `Arrays.copyOfRange(a, lo, hi)` becomes `a[lo:hi]`. Both allocate a new
  array. Open-ended or stepped slices, negative bounds, and slice assignment
  are not supported.

## Packages

- A JAQ `package a.b;` becomes the PYQ directory `a/b/`; the default package
  stays at the root.
- Explicit Java imports become explicit PYQ imports. A wildcard import expands
  to the workspace types the source actually mentions. `java.*`/`javax.*`
  imports name platform types and are dropped.
- Same-package references become explicit imports of the sibling module.
- Keep the package dependency graph acyclic, and do not reuse a simple name in
  two imported packages.

## Exceptions

- JAQ supports `throw`, `throws`, and `try`/`catch`/`finally` for `Exception`
  and `RuntimeException` only; user-defined exception types and
  try-with-resources are not supported.
- PYQ uses native `raise`/`try`/`except`/`finally`. Targets with native
  exceptions emit them directly; Rust lowers them to `Result<T, String>` with
  `?` propagation.
- A `throws` method may call another `throws` method; propagation is expected.

## Glossary

- **JAQ**: the Java subset accepted by this workspace (`specs/jaq.md`).
- **PYQ**: the typed Python subset (`specs/pyq.md`).
- **target**: an output language (Rust, Go, JAQ, …) and, by extension, the
  artifacts in it ("target tree", "target type").
- **backend**: the `pyq2x` code that emits one target from PYQ. "Emitter" is a
  synonym, including the JAQ-front-end emitters (`jaq2as`, `jaq2jree`) that
  bypass PYQ.
- **stage**: one step of a pipeline, such as `jaq2pyq` followed by `pyq2x`.
- **lower (to)**: translate a construct into its representation in the next
  stage or the target. "Emit" is synonymous; "translate" is used for the same
  operation end to end.
- **widen / narrow**: move a name's visibility towards more or less
  accessibility. These specs permit widening when a target cannot express a
  scope, and never permit narrowing.
- **golden**: an expected output checked in under `conformance/golden/`.
- **verify**: run `--verify`, which compiles or type-checks the generated code
  with the target toolchain.
