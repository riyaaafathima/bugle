# 0001: Tree-sitter parsing dependencies

## Decision

Parse source files with the official `py-tree-sitter` bindings and the
tree-sitter organisation's prebuilt grammar wheels, pinned exactly in
`pyproject.toml`:

| Package | Version | Grammar ABI |
|---|---|---|
| `tree-sitter` | 0.27.0 | accepts ABI 13–15 |
| `tree-sitter-python` | 0.25.0 | 15 |
| `tree-sitter-javascript` | 0.25.0 | 15 |
| `tree-sitter-typescript` | 0.23.2 | 14 |

## Compatibility notes

- `tree-sitter` 0.27.0's own test extras pin the Python and JavaScript grammars
  at 0.25.0, so that pairing is tested upstream.
- `tree-sitter-typescript` 0.23.2 is the latest release. Its ABI 14 grammars
  load in the 0.27 bindings (minimum ABI 13); ABI 14 grammars report no
  `Language.name`, so Bugle names grammars itself.
- Only current APIs are used: `Language(package.language())`, `Parser(language)`
  and `Parser.parse(bytes)`. The removed `Language.build_library` and the
  deprecated `Parser.set_language` and `timeout_micros` are not used.
- Grammar packages are imported lazily. An import failure or ABI mismatch
  raises `ParserInitializationError` for that language only.

## Grammar selection

Bugle has one `Language.TYPESCRIPT` for `.ts`, `.mts`, `.cts` and `.tsx`, but
the TypeScript package ships two grammars: `typescript` and `tsx`. TSX accepts
JSX but rejects the `<Type>value` assertion syntax, so neither grammar can
parse all TypeScript. The registry therefore resolves grammars by language and,
optionally, extension: `.tsx` uses `tsx`, every other TypeScript extension uses
`typescript`. The JavaScript grammar includes JSX and serves `.js`, `.mjs`,
`.cjs` and `.jsx`.

## Upgrading

Bump the binding and grammars together, check the ABI range in
`tree_sitter.MIN_COMPATIBLE_LANGUAGE_VERSION` and `tree_sitter.LANGUAGE_VERSION`,
and run `tests/unit/code_intelligence`, which parses real sources with every
grammar.
