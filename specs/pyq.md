# PYQ specification

PYQ is a typed subset of Python 3 intended for transpilation. It is the
contract between `jaq2pyq` and the `pyq2x` backends. The implementation is a
work in progress; `specs/checklist.md` tracks the gap between this intended
surface and the backends.

## Types

- `bool`, `str`, `bytes`
- Fixed-width numerics `i8`, `i32`, `i64`, `u8`, `u16`, `u32`, `f64`; also
  `int` (treated as `i32`), `float` (= JAQ's double), `i16`, `u64`.
- Homogeneous `List`, `Set`, and `Dict`.
- `Final[T]` immutable bindings and `Tuple[T, ...]` frozen sequences.
- `Any` for Java `Object` values (`List[Any]`, `Tuple[Any, ...]`), exempt from
  default-type collapse.
- Explicit type coercion such as `bool(1)`.

## Basic functionality

- Operators, control flow, and functions.
- Annotated assignments (`b: i8 = 10`).
- Enums (int and str enums) and imports.
- `assert`, `print`, and standalone scripts using `if __name__ == "__main__":`,
  `sys.argv`, and `sys.exit(code)`.

## Object-oriented programming

- Classes, dataclasses, and composition.
- Instance methods and `__init__` constructors via `self`.
- `typing.Protocol` interfaces (roughly Rust traits).

## Functional programming

- Algebraic data types via sealed classes (Rust only).
- Lambdas.
- asyncio (Rust only).

## Not supported

- Dynamic typing. Every variable needs an explicit type, or a type the
  inference pass can determine.
- Eval, metaclasses, monkey patching.
- Introspection such as `isinstance(...)`.
- Arbitrary-precision integers (`int` transpiles to `i32`).
- Heterogeneous `List`, `Set`, and `Dict`.

## Result and error propagation

`Result[T, E]` (Rust target). Fallible operations may return `Result[T, str]`
(or `Result[None, str]` for void). Use `Ok(value)` for success and
`Error("message")` for failure. (In the Rust lowering, calls to fallible
functions propagate with `?` when the caller also returns `Result[...]`.)

## Exceptions

PYQ has native exceptions via `raise`, `try`, `except`, and `finally`. Targets
with native exceptions lower these directly. (The Rust backend lowers them to
`Result<T, String>` (or `Result<(), String>`) and uses `?` propagation. Where
the two representations meet, explicit `Result`/`Ok`/`Error` code remains
valid.)

## Access and visibility

Access/visibility travels as identifier prefixes. This is normative for PYQ
names (and for Python code that opts into the convention).

- No prefix: public/exported.
- `_` prefix: internal / package-private / crate-private / module-private
  intent. Backends that support such a scope emit the name without the `_`
  prefix and apply that scope; backends without it may widen to public.
- `_p_` prefix: stricter private intent. Backends that support private emit the
  name without the prefix and apply private; otherwise they may widen to the
  closest supported scope (or public), but must not narrow visibility.
- The prefix is part of the PYQ identifier (declarations and references).
  Backends must strip it consistently for affected names.
- Transpiling to PYQ (from JAQ) must not create a `__`-prefixed name as a side
  effect of prefixing, and should warn when it strips a leading `_` under this
  convention.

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
  `float <-> i8`/`u8`/`u16` for now. Conversions should preserve Java
  semantics: floating-to-integral casts truncate toward zero; `i32`/`i64` to
  `i8` wraps to signed 8-bit; `i32`/`i64` to `u16` keeps the low 16 bits.
  `jaq2pyq` emits `u32`/`u64` casts when lowering `>>>`. (JAQ itself exposes
  `double` (spelled `float` in PYQ) but neither `float` nor `short`.)
- Transpilers may perform simple syntactic/type checks, but do not need to
  prove cast safety. An invalid Any-cast is undefined behavior: it may fail at
  runtime in a target backend or produce an invalid target-language operation.
- Backends should lower supported Any-casts to explicit runtime checked
  conversions where practical (for example Rust `dyn Any` downcast). Numeric
  casts should lower to target-language numeric conversions, not assertions.

## Immutability annotations

Python does not support deep immutability, but PYQ strives to make intended
immutability expressible. PYQ uses three markers:

- `Final[T]` marks a deeply immutable binding, stricter than Python's
  `typing.Final` (just like JAQ's `final` is stricter than Java's `final`). It
  unwraps to `T` in each backend (a final scalar local must not become a
  mutable Rust `let mut`). Through a `Final` binding, code must not rebind the
  name, assign to elements/fields (`x[i] = ...`, `x.field = ...`), or perform
  augmented assignment through the binding. `Final` is not applied to function
  parameters because PEP 591 permits it only on module and local bindings.
- `bytes` represents a deeply immutable `final byte[]`. The Rust backend maps
  it to `&[u8]`.
- `Tuple[T, ...]` represents a frozen array other than `byte[]`. It is
  variadic and must not be lowered to a fixed-arity tuple. (The Rust
  backend maps it to `&[T]`, except `Tuple[Any, ...]`, which maps to
  `&[std::rc::Rc<dyn std::any::Any>]` for storage-only Java `Object` values.
  `List[Any]` similarly maps to `Vec<std::rc::Rc<dyn std::any::Any>>`. The
  shared `Rc` handle mirrors Java reference semantics and keeps element reads
  and enhanced-`for` bindings cloneable.)

```python
def sumValues(values: Tuple[i32, ...]) -> i32:
    offset: Final[i32] = 1
    data: Final[bytes] = bytes([1, 2, 3])
    names: Final[Tuple[str, ...]] = ("a", "b")
    total = offset + values[0] + len(data) + len(names)
    return total
```

PYQ code that violates the declared immutability intention is invalid (and
will usually result in runtime errors or bugs), but checking for violations is
currently limited.

## Array slicing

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
  Assigning it to a `Final` binding, `Tuple[T, ...]`, or `bytes` freezes the
  new array; it must not mutate or alias the source.
- Slicing is defined for `List[T]`, `Tuple[T, ...]`, and `bytes`. Slice
  assignment, slice deletion, and slices as assignment targets are not
  supported.
