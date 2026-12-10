# JAQ/ PYQ Notes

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

