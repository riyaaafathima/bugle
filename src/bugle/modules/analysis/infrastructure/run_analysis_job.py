from bugle.core.settings import Settings, get_settings
from bugle.modules.analysis.application import RunAnalysisJob
from bugle.modules.analysis.infrastructure.unit_of_work import (
    SqlAlchemyAnalysisUnitOfWorkFactory,
)
from bugle.modules.code_intelligence.application import (
    ExtractRelationships,
    ExtractSymbols,
    FileDiscovery,
    GraphBuilder,
    ParseFiles,
)
from bugle.modules.code_intelligence.infrastructure import (
    TreeSitterParser,
    default_reference_extractors,
    default_symbol_extractors,
)
from bugle.modules.repository.application import CloneRepository
from bugle.modules.repository.infrastructure import (
    SubprocessGitClient,
    TemporaryWorkspaceFactory,
)


def build_run_analysis_job(settings: Settings | None = None) -> RunAnalysisJob:
    """Wire RunAnalysisJob with production adapters, for a worker entry point."""
    settings = settings or get_settings()
    git_client = SubprocessGitClient(timeout_seconds=settings.clone_timeout_seconds)
    return RunAnalysisJob(
        SqlAlchemyAnalysisUnitOfWorkFactory(),
        TemporaryWorkspaceFactory(root=settings.clone_workspace_root),
        CloneRepository(git_client, max_bytes=settings.clone_max_bytes),
        git_client,
        FileDiscovery(),
        ParseFiles(TreeSitterParser()),
        ExtractSymbols(default_symbol_extractors()),
        ExtractRelationships(default_reference_extractors()),
        GraphBuilder(),
    )
