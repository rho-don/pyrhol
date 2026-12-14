# JAQ — the Java subset accepted by this workspace

JAQ is a JDK 6/8 grammar subset intended for transpilation. JDK 11 can compile
and partly check it, but there is no dedicated JAQ compiler or checker. The
implementation is a work in progress; `specs/checklist.md` tracks the gap
between this intended surface and the emitters.

JAQ uses `final` to mark **stated** deep immutability, which is stricter than
Java's meaning of the keyword! Transpilers may report violations but are not
required to prove non-violation (JDK 11 `javac` accepts code that breaks the
deep-immutability contract).

## Intended language surface

Apart from trivial basics such as assignment:

### Declarations

- Simple classes and methods; `static` methods, `static` fields, and
  `static final` constants.
- `final` on locals, parameters, and enhanced-`for` variables, as a strict
  deep-immutability marker (contrary to Java, but currently not enforced).
  `final` fields are accepted in simple classes/enums.
- Simple constructors that assign parameters or simple expressions to fields.
- Simple interfaces with method signatures only.
- Simple enums: constants with literal constructor arguments and at most one
  simple constructor that assigns literals to fields.
- Packages (`package a.b;`) and imports (explicit and wildcard).
- Access modifiers `public`, default/package-private, and `private`.
  `protected` is treated as package-private because JAQ has no inheritance.
  (`specs/notes.md` shows the PYQ encoding and the user-facing visibility
  rules.)

### Types and values

- Primitive types except `short` and `float`; `String`, `Object`, user-class
  types, and arrays (`int[]`, `String[]`, `Object[]`, `MyClass[]`, `long[]`,
  …).
- Checked casts: numeric casts among `byte`, `char`, `int`, `long`, and
  `double`, plus reference casts from `Object` storage to a supported concrete
  type. (JAQ's `double` is PYQ's `float`.)
- Simple expressions: arithmetic, bitwise, comparison, logical, unary minus,
  and `cond ? a : b`.
- Shifts `<<`, `>>`, and `>>>`, plus `<<=`, `>>=`, and `>>>=`, with Java
  promotion (`byte`/`char` to `int`) and shift-distance masking (5 bits for
  `int`, 6 for `long`).
- `null` may be restricted (TBD); initialize from literals where possible.

### Statements and control flow

- Locals (including multi-declarator locals), assignments, and `return`.
- Braced `if`/`else`, `while`, and both classic and enhanced `for`.
- Simple `switch` over an enum or integer subject. Each non-final case group
  must end in `break`, `return`, or `throw` (no fallthrough).
- Unlabeled `break` inside `while`, both `for` forms, and switch cases.
  (`continue` and labeled `break` are not supported.)

### Arrays and library calls

- `new T[n]`, `new T[] { ... }`, indexing, and `.length`.
- Array copies that allocate a new array: `a.clone()` (shallow copy) and
  `Arrays.copyOfRange(a, from, to)` for `0 <= from <= to <= a.length`. The
  result is independent of the source. Padding, overlapping in-place copies,
  and `System.arraycopy` are not part of JAQ.
- `System.out.println(x)` / `System.out.print(x)`.
- A small mapped library surface: `length()`/`size()`, `equals()`,
  `contains()`, `Math.abs()`, and common `String` methods. `specs/notes.md`
  has the user-facing mapping and gotchas.

### Exceptions

- Methods and constructors may declare `throws Exception` or
  `throws RuntimeException`; there are no user-defined exception types.
- `throw new Exception("literal")` / `throw new RuntimeException("literal")`.
- `try`/`catch`/`finally` whose catch types are `Exception` or
  `RuntimeException`. A `throws` method may propagate by calling another
  `throws` method.

### Names

- Java keywords and keywords of the target languages (Python, Rust,
  TypeScript, Go, AssemblyScript) must not be used for identifiers. A
  transpiler may reject such identifiers or rename them deterministically
  while lowering.

## Not supported

- Nested classes, inheritance, octal literals, f32 constants, `instanceof`,
  reflection, Java boxing/unboxing, generics, Collections, and dynamic
  collection types.
- Concurrency-specific syntax. Deep immutability is the intended and supported
  (at least as a marker) basis for parallelization; keep concurrency code in
  a dedicated part of the surrounding framework.
- `do` loops, `continue` and labeled `break`.
- Richer enums (enum methods, multiple constructor fields, float-valued or
  static fields) and richer interfaces (inheritance, fields, default/static
  methods).

## TBD

- Generics.
- User-defined exception types and `try`-with-resources.
- A model for `null` and for reference/object array initialization.
