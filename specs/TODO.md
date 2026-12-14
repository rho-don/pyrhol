# TODOs and gaps

A descriptive list of current and deliberate gaps and the options for closing
them. The intended subset is normative in `specs/jaq.md` and `specs/pyq.md`;
`specs/checklist.md` tracks implementation and golden coverage.

## Language surface

### Java library APIs

Gap: only the mapped calls in `specs/notes.md` are portable, STR.toLowerCase()
and STR.toUpperCase() need Locale.ROOT (otherwise issue a warning).

Options: extend the mapping table per target, or hide a target-specific call
behind a small JAQ/PYQ adapter instead of teaching every target the feature.

### Dynamic collections and generics

Gap: `List`/`Map`/`Set`/`Deque`, `ArrayList`/`HashMap`, and generic
classes/interfaces are not in JAQ.

Options: define a target-neutral collection interface in the surrounding
framework; add PYQ/JAQ generics only if a target algorithm needs them.

### Inheritance, nested classes, richer enums/interfaces

Gap: these are deliberately out of scope (`specs/jaq.md`).

Options: keep using composition, simple interfaces, and flat classes; revisit
only if a target algorithm cannot be expressed otherwise.

### Array/reference model

Gap: multidimensional arrays, reference/object arrays with proper null/zero
initialization, resizing.

Options: keep the `List[T]` collapse and document indexing, or introduce an
explicit array type in PYQ. Today `new T[n]` emits `[0 for ...]` even for
reference element types; `pyq2x --jaq` restores `new Object[n]` (null-filled).

### JAQ `null`

Gap: `null` is restricted and not modelled in PYQ.

Options: initialize from literals, or add an explicit optional/reference
wrapper. This overlaps the array/reference model above.

### Broader `switch`

Gap: string subjects, fallthrough, and richer dispatch are unsupported.

Options: keep the disjoint-branch subset, or lower richer switches to
explicitly labelled if/elif chains if a target needs them.

### JAQ `instanceof`

Gap: not supported.

Options: use a closed type flow or an explicit tag/discriminator in the
surrounding framework; reflection stays out of scope.

## Packaged targets

### C++

Gap: package support is deferred. It needs header/include generation and
module naming so `#include` paths follow the PYQ package tree, and (like Go)
there is no cross-package access to class-private members. Packaged C++ output
currently stays flat and does not compile.

Options: implement header/module generation, or keep C++ flat and package at
the build-system level.

### Go

Gap: implemented for the current subset (`go.mod`, one package per PYQ
directory, `New<Type>` constructors, exported methods, `<Type><Method>` package
functions for statics). Remaining gaps: direct cross-package field access
(fields stay unexported; use methods), and dot imports cannot disambiguate two
imported packages that export the same simple name.

Options: generate accessor methods for cross-package field access; qualify
imports instead of dot-importing.

### Rust

Gap: package output is one crate, so internal names use `pub(crate)` as the
default and a true per-module library boundary is not expressed.

Options: emit explicit module privacy; split into multiple crates only if a
consumer needs that boundary.

## Access modifiers

Policy is agreed but partially implemented.

- `jaq2jree`: preserve Java/TS `private` explicitly and keep `protected`
  widened as needed.
- Other backends: audit the visibility mapping.
- Tests: add a dedicated JAQ fixture covering public/default/protected/private
  fields, methods, and constructors, and assert per-target visibility and
  wrapping.

Options: complete `jaq2jree`; continue to treat `protected` as
package-private (JAQ has no inheritance); widen when a target lacks a scope,
never narrow.

## PYQ → JAQ backend gaps

- Exception type is lost: `throw new Exception(...)` and
  `throw new RuntimeException(...)` both arrive as `raise Exception(...)`, so
  raises are re-emitted as `throw new Exception(...)`. Option: tag the
  exception type in PYQ.
- `throws` clauses are dropped by `jaq2pyq`. The backend re-adds
  `throws Exception` conservatively by method name, so over-approximation is
  possible. Option: preserve the declared type list.
- `u8`/`u32`/`u64` have no JAQ storage type. They appear only in the canonical
  `>>>` lowering, which is recognized and folded back; standalone unsigned
  casts are rejected. Option: add storage types, or reject earlier with a
  fix-it.
- Char-valued enum constructor fields are emitted as `int` because `jaq2pyq`
  stores char literals as integer codes and does not retain the field type.
  Option: retain the enum field type.
- Unannotated PYQ locals are inferred from parameters, assignments, loop
  iterables, and return types; when that fails the backend warns and assumes
  `int` (or `Object` for reference-shaped values). Option: require annotations
  at this boundary, or add a stronger inference pass.

## Known parser limitations

The separate `complex` and `regex_methods` PYQ cases have parser limitations
and no Rust goldens.

- `complex` — the bundled `spy-ast` parser rejects complex literals such as
  `2 + 3j` (`expected newline after statement, found ident`).
- `regex_methods` — it also rejects `re.match(...)`, because `match` is treated
  as a reserved soft keyword after the dot (`expected attribute name after
  dot`).

## Golden coverage gaps

- Access modifiers: no dedicated golden case.
- Exceptions: behavior-tested only; no JAQ golden case.
- Packages: covered by `conformance/extra/jaq2pyq_pkg` and the package
  behavior tests, not by the main golden set.
- PYQ corpus: 34 of 77 cases have no Rust golden (see `specs/checklist.md`).
- asyncio, lambdas, and sealed classes appear only in the PYQ corpus; they are
  not reachable from JAQ.
