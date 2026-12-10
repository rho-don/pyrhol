# JAQ — the Java subset accepted by this workspace

JAQ is a JDK 6/8 grammar subset, intended to be used for transpilation. It can
be compiled and partly checked by JDK 11 etc.; however, there is currently no
dedicated compiler or checker. This affects mainly JAQ's deviation from Java
regarding immutability: JAQ uses `final` for (stated) deep immutability,
contrary to Java's understanding. Transpilation may or may not (!) report
violations (proofs are out of scope), just like a Java compiler fed with JAQ
code.

## Intended language support

The intended JAQ surface is (apart from basics such as assignment):

- Class and method declarations; `static` methods and `static final` constants.
- Simple interfaces with method signatures only; classes may use `implements`
  for one or more of them.
- Primitive types, except short and float, `String`, `Object`, user-class
  types, and arrays (`int[]`, `String[]`, `Object[]`, `MyClass[]`, `long[]`,
  etc.), plus supported checked casts. Usage of `null` may be restricted (TBD;
  this affects e.g. `new Object[n]` as a zero-filled array lowering).
- Simple enums: constants with literal constructor arguments, and simple
  constructors that assign literals (Strings, char, numeric primitives, plus
  expressions) to fields.
- User classes with simple constructors that only assign parameters or simple
  expressions to fields, `this`, instance fields/methods, and `new Foo(args)`.
- Not supported: nested classes, inheritance, octal literals, `instanceof`,
  reflection, Java boxing/unboxing, f32 constants, `do` loops, generics,
  `continue`, Collections.
- Concurrency is also not supported
  (as a best practice, JAQ's packages should be either thread-safe
  or expose a limited number of public methods with the contract of not having
  them called concurrently, i.e. calls within the package are safe).
- Very simple `switch` over an enum or integer subject. Each non-final case group
  must end in `break`, `return`, or `throw` (no fallthrough).
- Simple unlabeled `break` inside `while` and both `for` forms, lowered to the
  target language's loop break. Labeled `break` and `continue` are not supported.
- Minimal exception handling: methods/constructors may declare
  `throws Exception` or `throws RuntimeException` (no user-defined exception
  types). `throw new RuntimeException("literal")` /
  `throw new Exception("literal")` is supported, as are `try`/`catch`/`finally`
  blocks whose catch types are `Exception` or `RuntimeException`. A method
  declared `throws` may call another `throws` method (propagation).
  `jaq2pyq` represents these with Python `raise`, `try`, `except`, and `finally`;
  targets with native exceptions emit them directly, while the Rust backend
  lowers them to `Result<T, String>` checks and `?` propagation.
- Access modifiers: `public`, default/package-private, `protected`, and
  `private`. `protected` is treated as package-private because JAQ does not
  support inheritance. `jaq2pyq` lowers access via PYQ identifier prefixes
  (see `specs/pyq.md`): `public` → `name`, default/protected → `_name`,
  `private` → `_p_name`. Before applying the prefix, `jaq2pyq` strips one
  leading `_` from the Java identifier as a discouraged naming convention and
  warns; this avoids synthesizing `__` prefixes but means a Java `_name` and
  `name` can collide after normalization. The prefix is applied to declarations
  and references consistently.
- Java keywords and keywords of target languages (Python, Rust, TypeScript, Go,
  AS) must not be used for identifiers. A transpiler may either reject
  such identifiers or rename them deterministically while lowering.
- `final` for locals, parameters, and enhanced-`for` variables; JAQ uses
  `final` as a strict deep-immutability marker (see Working below).
- Locals (including multi-declarator locals), assignments, `return`, braced
  `if`/`else`, `while`, classic and enhanced `for`.
- Arithmetic, bitwise, comparison, and logical expressions; unary minus;
  `cond ? a : b`.
- Checked numeric casts among `byte`, `char`, `int`, `long`, and `double`.
  `short` and `float` are not JAQ types; JAQ's `double` maps to PYQ `float`.
- Shifts `<<`, `>>`, and `>>>`, plus `<<=`, `>>=`, and `>>>=`, with Java
  promotion (`byte`/`char` to `int`) and shift-distance masking (5 bits for
  `int`, 6 for `long`). `>>>` is the logical right shift.
- `System.out.println(x)` / `System.out.print(x)`.
- `new T[n]`, `new T[] { ... }`, indexing, and array `.length`.
- Array copies that allocate a new array: `a.clone()` (shallow copy) and
  `Arrays.copyOfRange(a, from, to)` / `java.util.Arrays.copyOfRange(a, from,
  to)` where `a` is an array and `0 <= from <= to <= a.length`. The result has
  the same component type and is independent of the source. Padding when
  `to > a.length` and overlapping in-place copies are not supported;
  `System.arraycopy` is not part of JAQ.
- Mapped library calls: `length()`/`size()`, `equals()`, `contains()`,
  `Math.abs()`, and common `String` methods. See `specs/notes.md` for the full
  mapping table.

## Working (or implemented)

The subset currently implemented by the JAQ emitters is exercised by the
conformance suite. Implementation-specific behavior:

- JAQ uses `final` as a deep-immutability marker, which is stricter than Java's
  `final`: through a `final` binding, code must not rebind the name, assign to
  elements/fields, or perform augmented assignment through the binding. `final`
  locals, parameters, and enhanced-`for` variables are accepted; `jaq2pyq`
  rejects simple syntactic violations (including `xs = ...`, `xs[0] = ...`,
  `obj.field = ...`, and augmented assignments through them). Transpilers should
  do simple checks where practical, but do not need to prove deep immutability;
  code that bypasses simple checks is still invalid.

The Python stage preserves the intent structurally rather than with uppercase
names:

| JAQ declaration | PYQ | Reason |
| --- | --- | --- |
| `final int x` | local `x: Final[i32]` | immutable binding |
| `final int x` parameter | parameter `x: i32` | `Final` is not valid on Python parameters; non-reassignment is enforced by `jaq2pyq` |
| `final byte[] data` | `data: Final[bytes]` | `bytes` is deeply immutable |
| `final String[] names` | `names: Final[Tuple[str, ...]]` | variadic tuple; slots cannot be reassigned |
| `final int[] values` parameter | `values: Tuple[i32, ...]` | frozen array without a `Final` parameter wrapper |
| `final Object[] items` | `items: Tuple[Any, ...]` / `Final[Tuple[Any, ...]]` local | storage-only Java object; `Any` is exempt from default-type collapse |

`Final`/`final` express deep immutability through the binding as a language
intention. `Tuple[T, ...]` slots cannot be reassigned, but mutable element
objects can still change if aliased elsewhere; in Python output this is weaker
than the PYQ intention, and transitive immutability requires immutable element
classes. `bytes` is the fully immutable special case for `byte[]`.

`jaq2as` emits `const` bindings for final locals and loop variables; it cannot
express deep array immutability in AssemblyScript. `jaq2jree` currently ignores
`final` binding enforcement and leaves the Java semantics to TypeScript.

Simple enums lower to explicit constants. Fieldless enums use ordinals;
constructor-valued enums use their literal arguments. `jaq2pyq` emits a Python
`IntEnum` (with a `str` mixin for string-valued constructor fields), `jaq2as`
emits an AssemblyScript `enum` for fieldless enums and a readonly class with
static instances when a constructor field is present, and the JREE path delegates
to `java2typescript` (with a normalizer that qualifies the bare enum case
labels that converter emits). `switch` is lowered structurally: `jaq2pyq` uses an
`if`/`elif`/`else` chain and qualifies enum labels with the switched type (for
example `Color.RED`), while `jaq2as` keeps a native `switch`. This makes the
enum constants resolve to `Color::RED` in Rust and `Color.RED` in
AssemblyScript. Labels may be grouped (`case 1: case 2:`), and `default` may be
omitted or placed anywhere; the generated branches remain disjoint.

Simple interfaces contain method signatures only: no inheritance, fields,
nested types, generics, or default/static methods. A class may list one or more
interfaces after `implements`. `jaq2pyq` emits a `typing.Protocol` class and adds
the implemented interfaces as bases; the Rust backend lowers protocols to
`pub trait` declarations and classes to `impl Trait for Class` delegating to
their inherent methods. `jaq2as` emits an AssemblyScript `interface` and
`implements` clause. The JREE path delegates both forms to `java2typescript`.

| Emitter | Output | Reads PYQ? |
| --- | --- | --- |
| `jaq2pyq` | typed Python (PYQ) | produces PYQ |
| `jaq2as` | readable AssemblyScript | no |
| `jaq2jree` | readable TypeScript with JREE types | no |

`jaq2pyq` preserves Java return types as explicit PYQ annotations and lowers
supported constructors to `__init__`. `java2x` composes `jaq2pyq` with the
`pyq2x` backends, and dispatches the `assemblyscript` and `typescript-jree`
targets directly to `jaq2as` and `jaq2jree`.

## PYQ → JAQ backend

`pyq2x --jaq` (also `java2x --lang jaq`) lowers PYQ back to JDK 6 source level
and is verified with `javac --release 6`. It accepts the PYQ that `jaq2pyq`
emits for the JAQ surface above and rejects constructs outside that surface with
a located error.

- At most one public class is allowed per file, and its name must match the
  file stem; other classes are emitted package-private. Top-level functions and
  class inheritance are rejected, while protocols become interfaces and enums
  become Java enums with their literal constructor values.
- The canonical `>>>` lowering is folded back to `x >>> n`; numeric casts become
  Java casts and Java's usual integer promotions apply.
- `Final`, `Tuple[T, ...]`, and `bytes` become `final` bindings and Java arrays.
  Java `final` only freezes the binding, so deep immutability remains a JAQ
  contract rather than a JVM guarantee.
- Java needs a type for every local, so unannotated PYQ locals are inferred from
  parameters, assignments, loop iterables, and return types. When that fails,
  the backend warns and assumes `int` (or `Object` for reference-shaped values).
- Output is formatted with `lib/google-java-format-1.9-all-deps.jar` when the
  workspace copy is present. `--verify` compiles all generated files together
  with `javac --release 6`. The detailed boundary list is in `specs/notes.md`.
