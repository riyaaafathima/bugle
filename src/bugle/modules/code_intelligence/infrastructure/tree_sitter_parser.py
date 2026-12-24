import importlib

from tree_sitter import Language as TreeSitterLanguage
from tree_sitter import Node, Parser

from bugle.modules.code_intelligence.application import (
    ParsedFile,
    ParserInitializationError,
    ParsingError,
    SourcePosition,
    SyntaxDiagnostic,
    SyntaxDiagnosticKind,
    UnsupportedLanguageError,
)
from bugle.modules.code_intelligence.domain import DiscoveredFile
from bugle.modules.code_intelligence.infrastructure.grammar_registry import (
    Grammar,
    GrammarRegistry,
    default_grammar_registry,
)

MAX_DIAGNOSTICS = 100


class TreeSitterParser:
    """Parse source files with Tree-sitter grammars chosen from a registry.

    One ``tree_sitter.Parser`` is created lazily per grammar and reused. Not
    thread-safe: use one instance per thread.
    """

    def __init__(self, registry: GrammarRegistry | None = None) -> None:
        self._registry = registry or default_grammar_registry()
        self._parsers: dict[str, Parser] = {}

    def supports(self, file: DiscoveredFile) -> bool:
        return self._registry.resolve(file.language, file.extension) is not None

    def parse(self, file: DiscoveredFile, source: bytes) -> ParsedFile:
        grammar = self._registry.resolve(file.language, file.extension)
        if grammar is None or file.language is None:
            raise UnsupportedLanguageError(file.language)
        tree = self._parser_for(grammar).parse(source)
        if tree is None:
            raise ParsingError(grammar.name)
        return ParsedFile(
            path=file.path,
            language=file.language,
            grammar_name=grammar.name,
            source=source,
            tree=tree,
            diagnostics=collect_diagnostics(tree.root_node),
        )

    def _parser_for(self, grammar: Grammar) -> Parser:
        parser = self._parsers.get(grammar.name)
        if parser is None:
            parser = Parser(_load_language(grammar))
            self._parsers[grammar.name] = parser
        return parser


def _load_language(grammar: Grammar) -> TreeSitterLanguage:
    try:
        language_pointer = getattr(
            importlib.import_module(grammar.module), grammar.function
        )()
        return TreeSitterLanguage(language_pointer)
    except (ImportError, AttributeError, TypeError, ValueError) as exc:
        # ValueError covers grammars built for an incompatible Tree-sitter ABI.
        raise ParserInitializationError(grammar.name) from exc


def collect_diagnostics(root: Node) -> tuple[SyntaxDiagnostic, ...]:
    """Return up to ``MAX_DIAGNOSTICS`` ERROR and MISSING nodes in source order.

    Only subtrees flagged ``has_error`` are visited, and an ERROR node's
    descendants are not reported separately.
    """
    diagnostics: list[SyntaxDiagnostic] = []
    pending = [root] if root.has_error else []
    while pending and len(diagnostics) < MAX_DIAGNOSTICS:
        node = pending.pop()
        if node.is_error or node.is_missing:
            diagnostics.append(_diagnostic(node))
            continue
        pending.extend(child for child in reversed(node.children) if child.has_error)
    return tuple(diagnostics)


def _diagnostic(node: Node) -> SyntaxDiagnostic:
    return SyntaxDiagnostic(
        kind=SyntaxDiagnosticKind.MISSING
        if node.is_missing
        else SyntaxDiagnosticKind.ERROR,
        node_type=node.type,
        start=SourcePosition(line=node.start_point.row, column=node.start_point.column),
        end=SourcePosition(line=node.end_point.row, column=node.end_point.column),
        start_byte=node.start_byte,
        end_byte=node.end_byte,
    )
