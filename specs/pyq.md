# PYQ specification

This is the normative PYQ specification, a subset of Python 3, intended to be
transpiled into other languages.

## Supported features

### Types

- int, float, bool, str, bytes
- Fixed width numerics (i8, i32, i64, u8, u16, u32, u64, f64)
- Strings
- Homogeneous Lists, Sets, and Dicts
- `Final[T]` immutable local bindings and `Tuple[T, ...]` frozen sequences
- `Any` for Java `Object` values (`List[Any]`, `Tuple[Any, ...]`),
  exempt from default-type collapse
- Explicit type coercion (bool(1))

### Basic functionality

- Operators
- Control flow and functions
- Annotated assignments (b: i8 = 10)
- Enums
- Imports

### Object-oriented programming

- Classes
- Dataclasses
- Composition
- Instance methods and `__init__` constructors via `self`
- `typing.Protocol` interfaces (~ Rust traits)

### Functional programming

- Algebraic data types via sealed classes (Rust only)
- Lambdas
- Enums (int and str enums)

### Misc

- asyncio (Rust only)
- imports
- asserts, prints
- standalone scripts using `if __name__ == "__main__":`, `sys.argv` and
  `sys.exit(code)`
- Result[T, E] (Rust only): fallible operations may return `Result[T, str]`
  (or `Result[None, str]` for void). Use `Ok(value)` for success and
  `Error("message")` for failure. In Rust lowering, calls to fallible
  functions propagate with `?` when the caller also returns `Result[...]`.
- Native exceptions via `raise`, `try`, `except`, and `finally`. Targets with
  native exceptions lower these directly. The Rust backend lowers them to
  `Result<T, String>` (or `Result<(), String>`) and uses `?` propagation.
  Where both representations meet, explicit `Result`/`Ok`/`Error` code remains
  valid.
- Access/visibility by identifier prefix (normative for PYQ names produced by
  JAQ and for PYQ code that opts into this convention):
  - no prefix: public/exported.
  - `_` prefix: internal / package-private / crate-private / module-private
    intent. Backends that support such a scope emit the name without the `_`
    prefix and apply that scope; backends without it may widen to public.
  - `_p_` prefix: stricter private intent. Backends that support private emit
    the name without the prefix and apply private; otherwise they may widen to
    the closest supported scope (or public) but must not narrow visibility.
  - The prefix is part of the PYQ identifier (declarations and references).
    Backends must strip it consistently for affected names and must not create
    a `__`-prefixed name as a side effect of stripping.
  - Java/JAQ identifiers may legally start with `_`; JAQ lowering normalizes by
    stripping one leading `_` from the source base name before applying the
    access prefix, so public `_name` and `name` both map to public `name`.
    Leading `_` is therefore discouraged in JAQ source.

  Target mapping (capability/default; backends may widen when a package/crate
  model is unavailable, but must not narrow): see `specs/notes.md`.

## Not supported

- Dynamic typing. Every variable should have an explicit type or the type
  inference code must be able to infer the type.
- Eval, metaclasses, monkey patching
- Introspection. isinstance(...) and friends
- Arbitrary-precision integers. `int` transpiles to `i32`.
- Heterogeneous Lists, Sets, and Dicts

## Checked casts

PYQ spells casts as `typing.cast(T, x)`.

```python
from typing import Any, List, cast
from ctypes import c_int32 as i32, c_int64 as i64

items: List[Any] = [[1, 2]]
first: List[i32] = cast(List[i32], items[0])  # Any narrowing
n: i32 = cast(i32, 1_000_000_000_000)          # numeric conversion
```

Rules and boundaries:

- `Any`/object casts are intended for narrowing from `Any`/object storage to a
  concrete supported PYQ type. JAQ/Java boxing and unboxing are **not**
  supported.
- Numeric casts are supported among the fixed-width integer types (`i8`,
  `u8`, `u16`, `i32`, `u32`, `i64`, `u64`) and `float`, except
  `float <-> i8`/`u8`/`u16` in this increment. Conversions should preserve
  Java semantics: floating-to-integral casts truncate toward zero; `i32`/`i64`
  to `i8` wraps to signed 8-bit; and `i32`/`i64` to `u16` keeps the low 16
  bits. `jaq2pyq` emits `u32`/`u64` casts when lowering `>>>`. JAQ itself
  exposes `double` (spelled `float` in PYQ) but neither `float` nor `short`.
- Transpilers may perform simple syntactic/type checks, but do not need to
  prove cast safety. An invalid Any-cast is bad luck: it may fail at runtime in
  a target backend or produce an invalid target-language operation.
- Backends should lower supported Any-casts to explicit runtime checked
  conversions where practical (for example Rust `dyn Any` downcast). Numeric
  casts should lower to target-language numeric conversions, not assertions.

## Immutability annotations

Python does not support deep immutability, but PYQ strives to make intended
immutability expressible. PYQ uses three markers:

- `Final[T]` marks a deeply immutable binding, stricter than Python's
  `typing.Final` in the same way JAQ `final` is stricter than Java's `final`.
  It unwraps to `T` in each backend; a final scalar local must not become a
  mutable Rust `let mut`. Through a `Final` binding, code must not rebind the
  name, assign to elements/fields (`x[i] = ...`, `x.field = ...`), or perform
  augmented assignment through the binding. `Final` is not applied to function
  parameters because the typing spec only permits it on module and local
  bindings.
- `bytes` represents a deeply immutable `final byte[]`. The Rust backend maps
  it to `&[u8]`.
- `Tuple[T, ...]` represents a frozen array other than `byte[]`. It is variadic
  and must not be lowered to a fixed-arity Rust tuple. The Rust backend maps it
  to `&[T]`, except `Tuple[Any, ...]` which maps to
  `&[std::rc::Rc<dyn std::any::Any>]` for storage-only Java `Object` values.
  `List[Any]` similarly maps to `Vec<std::rc::Rc<dyn std::any::Any>>`. The
  shared `Rc` handle mirrors Java reference semantics and keeps element reads
  and enhanced-`for` bindings cloneable.

```python
def sumValues(values: Tuple[i32, ...]) -> i32:
    offset: Final[i32] = 1
    data: Final[bytes] = bytes([1, 2, 3])
    names: Final[Tuple[str, ...]] = ("a", "b")
    total = offset + values[0] + len(data) + len(names)
    return total
```

`Final` expresses deep immutability through the binding as a PYQ intention.
Transitive immutability of reachable mutable objects still depends on those
objects/types being immutable. For Python, mutable element objects reached
through an immutable binding can still change if aliased elsewhere — only
`bytes` is fully immutable. Transpilers should perform simple syntactic checks
where practical, but they do not need to prove deep immutability: PYQ code that
violates the declared immutability intention is invalid (and will usually
result in runtime errors/ bugs), but checking for violations is currently out
of scope.

## Array slicing (restricted)

PYQ permits read-only slicing only to create a new array. The supported forms
are:

```python
whole = values[:]        # shallow copy
segment = values[lo:hi]  # copy of the half-open range [lo, hi)
```

- Both bounds must be present or both omitted. `values[lo:]` and `values[:hi]`
  are not supported.
- `step` is not supported, and negative indices/bounds are not supported.
- Preconditions: `0 <= lo <= hi <= len(values)`. Behavior outside this range is
  outside the PYQ contract; targets may raise, panic, or trap.
- The result is an independent, freshly allocated `List[T]` (a shallow copy).
  Assigning it to a `Final` binding, `Tuple[T, ...]`, or `bytes` freezes the new
  array; it does not mutate or alias the source.
- Slicing is defined for `List[T]`, `Tuple[T, ...]`, and `bytes`. Slice
  assignment, slice deletion, and slices as assignment targets are not
  supported.
