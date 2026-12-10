# TODOs

## General

- Refactor and implement the toolchain.

## Known parser limitations

The separate `complex` and `regex_methods` PYQ cases have parser limitations.

- `complex` — the bundled `spy-ast` parser rejects complex literals such as
  `2 + 3j`.
- `regex_methods`.
