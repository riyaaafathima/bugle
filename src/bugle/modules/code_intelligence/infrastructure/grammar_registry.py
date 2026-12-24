from collections.abc import Iterable
from dataclasses import dataclass

from bugle.modules.code_intelligence.domain import Language


@dataclass(frozen=True, slots=True)
class Grammar:
    """A Tree-sitter grammar exposed by a Python package as ``module.function()``.

    The module is imported only when a parser is first needed, so a broken
    grammar package affects its own language rather than application startup.
    """

    name: str
    module: str
    function: str = "language"


class GrammarRegistry:
    """Maps Bugle languages, optionally refined by file extension, to grammars."""

    def __init__(self) -> None:
        self._grammars: dict[tuple[Language, str | None], Grammar] = {}

    def register(
        self, language: Language, grammar: Grammar, *, extensions: Iterable[str] = ()
    ) -> None:
        """Register ``grammar`` for ``language``, or only for the given extensions.

        Extension-specific grammars take precedence over the language default.
        """
        keys = [(language, extension.lower()) for extension in extensions]
        for key in keys or [(language, None)]:
            self._grammars[key] = grammar

    def resolve(
        self, language: Language | None, extension: str | None
    ) -> Grammar | None:
        if language is None:
            return None
        return self._grammars.get((language, extension)) or self._grammars.get(
            (language, None)
        )


PYTHON_GRAMMAR = Grammar(name="python", module="tree_sitter_python")
JAVASCRIPT_GRAMMAR = Grammar(name="javascript", module="tree_sitter_javascript")
TYPESCRIPT_GRAMMAR = Grammar(
    name="typescript", module="tree_sitter_typescript", function="language_typescript"
)
TSX_GRAMMAR = Grammar(
    name="tsx", module="tree_sitter_typescript", function="language_tsx"
)


def default_grammar_registry() -> GrammarRegistry:
    registry = GrammarRegistry()
    registry.register(Language.PYTHON, PYTHON_GRAMMAR)
    # The JavaScript grammar includes JSX, so .jsx needs no separate grammar.
    registry.register(Language.JAVASCRIPT, JAVASCRIPT_GRAMMAR)
    # TypeScript ships two grammars: TSX accepts JSX but rejects the legacy
    # ``<Type>value`` assertion that plain TypeScript allows.
    registry.register(Language.TYPESCRIPT, TYPESCRIPT_GRAMMAR)
    registry.register(Language.TYPESCRIPT, TSX_GRAMMAR, extensions=[".tsx"])
    return registry
