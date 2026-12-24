from bugle.modules.code_intelligence.application import ReferenceExtractor
from bugle.modules.code_intelligence.domain import Language
from bugle.modules.code_intelligence.infrastructure.ecmascript_references import (
    EcmaScriptReferenceRules,
)
from bugle.modules.code_intelligence.infrastructure.python_references import (
    PythonReferenceRules,
)
from bugle.modules.code_intelligence.infrastructure.reference_extraction import (
    TreeSitterReferenceExtractor,
)


def default_reference_extractors() -> dict[Language, ReferenceExtractor]:
    ecmascript = TreeSitterReferenceExtractor(EcmaScriptReferenceRules())
    return {
        Language.PYTHON: TreeSitterReferenceExtractor(PythonReferenceRules()),
        Language.JAVASCRIPT: ecmascript,
        Language.TYPESCRIPT: ecmascript,
    }
