from bugle.modules.code_intelligence.application import SymbolExtractor
from bugle.modules.code_intelligence.domain import Language
from bugle.modules.code_intelligence.infrastructure.ecmascript_symbols import (
    EcmaScriptSymbolRules,
)
from bugle.modules.code_intelligence.infrastructure.python_symbols import (
    PythonSymbolRules,
)
from bugle.modules.code_intelligence.infrastructure.symbol_extraction import (
    TreeSitterSymbolExtractor,
)


def default_symbol_extractors() -> dict[Language, SymbolExtractor]:
    ecmascript = TreeSitterSymbolExtractor(EcmaScriptSymbolRules())
    return {
        Language.PYTHON: TreeSitterSymbolExtractor(PythonSymbolRules()),
        Language.JAVASCRIPT: ecmascript,
        Language.TYPESCRIPT: ecmascript,
    }
