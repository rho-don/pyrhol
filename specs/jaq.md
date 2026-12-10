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
- Not supported: f32 constants, `do` loops, octal literals, Collections.
- Minimal exception handling.
- Java keywords and keywords of target languages (Python, Rust, TypeScript, Go,
  AS) must not be used for identifiers. A transpiler may either reject
  such identifiers or rename them deterministically while lowering.
- `final` as a strict deep-immutability marker
- Restricted handling of arrays.
- Mapped library calls: `length()`/`size()`, `equals()`, common `Math` and
  `String` methods.
