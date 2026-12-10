# TODOs

## General

- User-defined exception types and `try`-with-resources.
- Java library APIs not listed in `specs/jaq.md` / `specs/notes.md`.
- Not supported: richer enums — enum methods etc.
- Not supported: richer interfaces — inheritance, fields, generics, and
  default/static methods.

## Optional expressive-power TODOs

Deferred capabilities; add only if a target algorithm needs them.

- Java dynamic collections and generics: `List`/`Map`/`Set`/`Deque`,
  `ArrayList`/`HashMap`, generic classes/interfaces. Without them, graph
  searches, memoization, priority queues, sparse DP, and union-find need
  hand-rolled fixed-array structures.
- Array/reference model: multidimensional arrays, reference/object arrays with
  proper null/zero initialization, and resizing. `jaq2pyq` collapses
  multidimensional types to `List[T]` while preserving multidimensional
  indexing, and `new T[n]` emits `[0 for ...]` even for reference element types.
- Loop control: `continue` and labeled `break` are rejected, and `do` loops
  remain out of scope. Simple unlabeled `break` is implemented for `while` and
  both `for` forms in `jaq2pyq`, `jaq2as`, and the PYQ backends; see
  `specs/jaq.md`.
- Broader `switch`: string subjects, fallthrough, and richer dispatch.
- Object model: class inheritance, abstract classes, nested/inner classes, and
  method overload resolution. The current subset has simple classes,
  signature-only interfaces, no `instanceof`, and overloads collide.
- JAQ-side functional abstractions: lambdas, method references, closures, and
  functional interfaces for comparator/strategy callbacks.
- Concurrency/parallelism, if it ever becomes in scope.

## Packaged targets

- C++ package support is deferred. It needs header/include generation and
  module naming so `#include` paths follow the PYQ package tree (and, like Go,
  has no cross-package access to class-private members). Packaged C++ output
  stays flat and does not compile.
- Go package mode is implemented for the current subset (`go.mod`, one package
  per PYQ directory, `New<Type>` constructors, exported methods, and
  `<Type><Method>` package functions for statics). Remaining gaps: direct
  cross-package field access (fields stay unexported; use methods), and dot
  imports cannot disambiguate two imported packages that export the same
  simple name.

## Known parser limitations

The separate `complex` and `regex_methods` PYQ cases have parser limitations and
do not have Rust goldens.

- `complex` — the bundled `spy-ast` parser rejects complex literals such as
  `2 + 3j` (`expected newline after statement, found ident`).
- `regex_methods` — it also rejects `re.match(...)`, because `match` is treated
  as a reserved soft keyword after the dot (`expected attribute name after
  dot`).

## Access modifiers

Policy (agreed, partially implemented):

- JAQ access model: `public`, default/package-private, `protected`, `private`.
  `protected` is treated as package-private (no inheritance in JAQ).
- PYQ carries access by identifier prefix (no side-channel comments/markers):
  public = `name`, default/protected = `_name`, private = `_p_name`. The prefix
  applies to declarations and references.
- JAQ lowers by normalizing the Java base name first: strip one leading `_`
  (discouraged; warn), then apply the access prefix. This avoids `__` synthesis
  but makes `name`/`_name` collisions possible (accepted, rare).
- Lowering rule: exact where possible, otherwise widen; never narrow.

Implemented:

- `jaq2pyq`: parses modifiers on classes/fields/methods/constructors; emits
  `_`/`_p_` names for declarations and rewrites references (including
  `this.field`, calls, constructor/type uses); warns on leading `_` source
  names.
- `pyq2x`/py2many: `NamePolicyRewriter` strips `_`/`_p_` prefixes consistently
  (decls + refs/attrs) and annotates nodes with `pyq_access`. Locals/params are
  not access-stripped.
- Rust backend maps access to visibility: public `pub`, internal `pub(crate)`,
  private no `pub` (applied to structs/fields/methods/traits/enums/top-level
  const/static). `pub(crate)` is the default for internal in the current
  single-crate output model.
- `jaq2as` emits `private` for private fields/methods and skips WASM export
  wrappers for private methods.

Remaining gaps (deferred):

- Package-private needs package/module modeling. `jaq2pyq` records the package
  as a directory path (Python has no package declaration); until that scope is
  modeled, internal may need widening in non-Rust/package modes.
- `jaq2jree`: preserve Java/TS private explicitly and keep protected widened as
  needed.
- Other backends: apply `pyq_access` where the target has a visibility syntax
  (Go/Kotlin/D/C++/TS/Dart/Nim/V/Julia/Zig); current behavior is
  prefix-stripping with default/public emission unless mapped.
- Tests: add a dedicated JAQ fixture covering public/default/protected/private
  fields, methods, and constructors, and assert per-target visibility/wrapping.
