# PYQ specification

This is the normative PYQ specification, a subset of Python 3, intended
for being transpiled into other languages.

## Supported Features

### Types

- Fixed width numerics (i8, i32, i64, u8, u32, u64, f64)
- Strings
- Homogeneous List, Set, Dicts
- `Final[T]` immutable local bindings and `Tuple[T, ...]` frozen sequences
- `Any` for Java `Object` values (`List[Any]`, `Tuple[Any, ...]`)

### Basic functionality

- Operators
- Control flow and functions
- Annotated assignments (b: i8 = 10)
- Enums
- Imports

### Object oriented programming

- Classes
- Instance methods and `__init__` constructors via `self`
- `typing.Protocol` interfaces (~ Rust traits)
- Result[T, E] (for Rust)
- access/visibility by identifier prefix:
  - no prefix: public/exported.
  - `_` prefix: internal / package-private / crate-private / module-private.
    Backends that support such a scope emit the name without the `_` prefix
    and apply that scope; backends without it may widen to public.
  - `_p_` prefix: stricter private intent. Backends that support private emit
    the name without the prefix and apply private; otherwise they may widen to
    the closest supported scope (or public) but must not narrow visibility.
  - Do not create a `__`-prefixed name as a side effect.

## Not Supported Features

- Dynamic typing. Every variable should have an explicit type or the type
  inference code must be able to infer the type.
- Eval, metaclasses, introspection etc.

## Immutability annotations

Python does not support deep immutability, but PYQ strives to make intended
immutability expressable. PYQ uses three markers:

- `Final[T]` marks a deeply immutable binding, stricter than Python's
  `typing.Final` in the same way JAQ `final` is stricter than Java's `final`.
- `bytes` represents a deeply immutable `final byte[]`.
- `Tuple[T, ...]` represents a frozen array other than `byte[]`.

Checking for violations is currently out of scope.

## Array slicing (restricted)

PYQ permits read-only slicing only to create a new array. The supported forms
are:

```python
whole = values[:]
segment = values[lo:hi]
```
