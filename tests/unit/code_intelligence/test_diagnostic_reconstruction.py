from collections.abc import Callable
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from test_code_graph import RUN, RUN_CALLS_UNKNOWN, make_symbol

from bugle.modules.code_intelligence.application import (
    GRAPH_FORMAT_VERSION,
    CorruptCodeGraphError,
    DiagnosticStage,
    StageDiagnostic,
    relationship_to_json,
    symbol_to_json,
)
from bugle.modules.code_intelligence.domain import Language, SymbolKind
from bugle.modules.code_intelligence.infrastructure.graph_mappers import (
    diagnostic_to_model,
    graph_header_to_model,
)
from bugle.modules.code_intelligence.infrastructure.graph_reconstruction import (
    reconstruct_stage_diagnostics,
)
from bugle.modules.code_intelligence.infrastructure.models import (
    CodeGraphDiagnosticModel,
    CodeGraphModel,
    DiagnosticSubjectType,
)

IMPORT = make_symbol("os", SymbolKind.IMPORT, parent=None, line=1)


def _header(*, diagnostic_count: int) -> CodeGraphModel:
    return graph_header_to_model(
        graph_id=uuid4(),
        analysis_job_id=uuid4(),
        format_version=GRAPH_FORMAT_VERSION,
        node_count=0,
        edge_count=0,
        diagnostic_count=diagnostic_count,
        created_at=datetime.now(UTC),
    )


def _rows(
    header: CodeGraphModel, diagnostics: tuple[StageDiagnostic, ...]
) -> list[CodeGraphDiagnosticModel]:
    return [
        diagnostic_to_model(header.id, ordinal, diagnostic)
        for ordinal, diagnostic in enumerate(diagnostics)
    ]


def _valid_diagnostics() -> tuple[StageDiagnostic, ...]:
    return (
        StageDiagnostic(
            stage=DiagnosticStage.SYMBOL_EXTRACTION,
            code="unnamed_declaration",
            path="app.py",
            language=Language.PYTHON,
            start=RUN.start,
            context={
                "node_type": "function_definition",
                "note": {"detail": ["kept"]},
            },
        ),
        StageDiagnostic(
            stage=DiagnosticStage.SYMBOL_EXTRACTION,
            code="symbol_extraction_failure",
            path="broken.py",
            language=Language.PYTHON,
            message="The file could not be extracted.",
        ),
        StageDiagnostic(
            stage=DiagnosticStage.RELATIONSHIP_EXTRACTION,
            code="missing_symbols",
            path="app.py",
            language=Language.PYTHON,
        ),
        StageDiagnostic(
            stage=DiagnosticStage.GRAPH_CONSTRUCTION,
            code="orphan_node",
            path=RUN.path,
            language=RUN.language,
            start=RUN.start,
            end=RUN.end,
            subject_id=RUN.id,
            context={"symbol": symbol_to_json(RUN)},
        ),
        StageDiagnostic(
            stage=DiagnosticStage.GRAPH_CONSTRUCTION,
            code="missing_target_node",
            path=RUN_CALLS_UNKNOWN.path,
            start=RUN_CALLS_UNKNOWN.start,
            end=RUN_CALLS_UNKNOWN.end,
            subject_id=RUN_CALLS_UNKNOWN.id,
            context={"relationship": relationship_to_json(RUN_CALLS_UNKNOWN)},
        ),
    )


class TestSuccessfulDiagnosticReconstruction:
    def test_empty_diagnostic_sequence(self) -> None:
        header = _header(diagnostic_count=0)

        assert reconstruct_stage_diagnostics(header, ()) == ()

    def test_reconstructs_every_stage_contract(self) -> None:
        diagnostics = _valid_diagnostics()
        header = _header(diagnostic_count=len(diagnostics))

        reconstructed = reconstruct_stage_diagnostics(
            header, _rows(header, diagnostics)
        )

        assert reconstructed == diagnostics
        assert reconstructed[0].context["note"] == {"detail": ("kept",)}

    def test_preserves_ordinal_order(self) -> None:
        diagnostics = _valid_diagnostics()
        header = _header(diagnostic_count=len(diagnostics))

        reconstructed = reconstruct_stage_diagnostics(
            header, _rows(header, diagnostics)
        )

        assert [item.code for item in reconstructed] == [
            item.code for item in diagnostics
        ]


class TestDiagnosticIntegrity:
    def test_invalid_stage_is_corrupt(self) -> None:
        diagnostics = _valid_diagnostics()[:1]
        header = _header(diagnostic_count=1)
        rows = _rows(header, diagnostics)
        rows[0].stage = "not_a_stage"  # type: ignore[assignment]

        with pytest.raises(CorruptCodeGraphError) as exc_info:
            reconstruct_stage_diagnostics(header, rows)

        assert isinstance(exc_info.value.__cause__, ValueError)

    def test_invalid_language_is_corrupt(self) -> None:
        diagnostics = _valid_diagnostics()[:1]
        header = _header(diagnostic_count=1)
        rows = _rows(header, diagnostics)
        rows[0].language = "cobol"  # type: ignore[assignment]

        with pytest.raises(CorruptCodeGraphError) as exc_info:
            reconstruct_stage_diagnostics(header, rows)

        assert isinstance(exc_info.value.__cause__, ValueError)

    def test_malformed_context_is_corrupt(self) -> None:
        diagnostics = _valid_diagnostics()[:1]
        header = _header(diagnostic_count=1)
        rows = _rows(header, diagnostics)
        rows[0].context = ["not", "an", "object"]  # type: ignore[assignment]

        with pytest.raises(CorruptCodeGraphError) as exc_info:
            reconstruct_stage_diagnostics(header, rows)

        assert isinstance(exc_info.value.__cause__, TypeError)

    def test_unsupported_nested_json_is_corrupt(self) -> None:
        diagnostics = _valid_diagnostics()[:1]
        header = _header(diagnostic_count=1)
        rows = _rows(header, diagnostics)
        rows[0].context = {"node_type": object()}

        with pytest.raises(CorruptCodeGraphError) as exc_info:
            reconstruct_stage_diagnostics(header, rows)

        assert isinstance(exc_info.value.__cause__, TypeError)

    @pytest.mark.parametrize(
        "mutate",
        [
            lambda row: setattr(
                row, "subject_type", DiagnosticSubjectType.RELATIONSHIP
            ),
            lambda row: setattr(row, "subject_type", None),
            lambda row: setattr(row, "subject_id", None),
            lambda row: setattr(row, "subject_type", "module"),
            lambda row: row.context.update(
                {"relationship": relationship_to_json(RUN_CALLS_UNKNOWN)}
            ),
            lambda row: setattr(row, "context", {}),
            lambda row: row.context["symbol"].__setitem__("id", IMPORT.id),
        ],
        ids=[
            "symbol_type_with_wrong_context",
            "missing_subject_type",
            "missing_subject_id",
            "unknown_subject_type",
            "both_subject_keys",
            "neither_subject_key",
            "subject_id_mismatch",
        ],
    )
    def test_invalid_graph_subjects_are_corrupt(
        self, mutate: Callable[[CodeGraphDiagnosticModel], None]
    ) -> None:
        diagnostic = _valid_diagnostics()[3]
        header = _header(diagnostic_count=1)
        rows = _rows(header, (diagnostic,))
        mutate(rows[0])

        with pytest.raises(CorruptCodeGraphError):
            reconstruct_stage_diagnostics(header, rows)

    def test_relationship_subject_with_symbol_context_is_corrupt(self) -> None:
        diagnostic = _valid_diagnostics()[4]
        header = _header(diagnostic_count=1)
        rows = _rows(header, (diagnostic,))
        rows[0].subject_type = DiagnosticSubjectType.RELATIONSHIP
        rows[0].subject_id = RUN.id
        rows[0].context = {"symbol": symbol_to_json(RUN)}

        with pytest.raises(CorruptCodeGraphError):
            reconstruct_stage_diagnostics(header, rows)

    def test_extraction_diagnostic_with_subject_is_corrupt(self) -> None:
        diagnostics = _valid_diagnostics()[:1]
        header = _header(diagnostic_count=1)
        rows = _rows(header, diagnostics)
        rows[0].subject_id = RUN.id
        rows[0].subject_type = DiagnosticSubjectType.SYMBOL

        with pytest.raises(CorruptCodeGraphError):
            reconstruct_stage_diagnostics(header, rows)

    def test_incomplete_symbol_context_is_corrupt(self) -> None:
        diagnostic = _valid_diagnostics()[3]
        header = _header(diagnostic_count=1)
        rows = _rows(header, (diagnostic,))
        rows[0].context = {"symbol": {"id": RUN.id, "name": RUN.name}}

        with pytest.raises(CorruptCodeGraphError):
            reconstruct_stage_diagnostics(header, rows)

    def test_invalid_code_and_positions_are_corrupt(self) -> None:
        diagnostics = _valid_diagnostics()[:1]
        header = _header(diagnostic_count=1)
        rows = _rows(header, diagnostics)
        rows[0].code = "Not_Valid"

        with pytest.raises(CorruptCodeGraphError):
            reconstruct_stage_diagnostics(header, rows)

        rows = _rows(header, diagnostics)
        rows[0].start_line = -1

        with pytest.raises(CorruptCodeGraphError):
            reconstruct_stage_diagnostics(header, rows)


class TestDiagnosticOrdering:
    def test_count_mismatch_is_corrupt(self) -> None:
        diagnostics = _valid_diagnostics()[:1]
        header = _header(diagnostic_count=2)

        with pytest.raises(CorruptCodeGraphError) as exc_info:
            reconstruct_stage_diagnostics(header, _rows(header, diagnostics))

        assert isinstance(exc_info.value.__cause__, ValueError)

    def test_foreign_graph_rows_are_corrupt(self) -> None:
        diagnostics = _valid_diagnostics()[:1]
        header = _header(diagnostic_count=1)
        rows = _rows(header, diagnostics)
        rows[0].graph_id = uuid4()

        with pytest.raises(CorruptCodeGraphError):
            reconstruct_stage_diagnostics(header, rows)

    def test_non_contiguous_ordinals_are_not_repaired(self) -> None:
        diagnostics = _valid_diagnostics()[:2]
        header = _header(diagnostic_count=2)
        rows = _rows(header, diagnostics)
        rows[1].ordinal = 2

        with pytest.raises(CorruptCodeGraphError):
            reconstruct_stage_diagnostics(header, rows)

    def test_duplicate_ordinals_are_corrupt(self) -> None:
        diagnostics = _valid_diagnostics()[:2]
        header = _header(diagnostic_count=2)
        rows = _rows(header, diagnostics)
        rows[1].ordinal = 0

        with pytest.raises(CorruptCodeGraphError):
            reconstruct_stage_diagnostics(header, rows)

    def test_out_of_order_rows_are_not_reordered(self) -> None:
        diagnostics = _valid_diagnostics()[:2]
        header = _header(diagnostic_count=2)
        rows = list(reversed(_rows(header, diagnostics)))

        with pytest.raises(CorruptCodeGraphError):
            reconstruct_stage_diagnostics(header, rows)


class TestDiagnosticErrorHandling:
    def test_original_exception_is_preserved(self) -> None:
        diagnostics = _valid_diagnostics()[:1]
        header = _header(diagnostic_count=1)
        rows = _rows(header, diagnostics)
        rows[0].stage = "not_a_stage"  # type: ignore[assignment]

        with pytest.raises(CorruptCodeGraphError) as exc_info:
            reconstruct_stage_diagnostics(header, rows)

        assert exc_info.value.graph_id == header.id
        assert exc_info.value.__cause__ is not None

    def test_unrelated_programming_errors_are_not_converted(self) -> None:
        header = _header(diagnostic_count=0)

        with pytest.raises(TypeError):
            reconstruct_stage_diagnostics(header, None)  # type: ignore[arg-type]

        header = _header(diagnostic_count=1)
        with pytest.raises(AttributeError):
            reconstruct_stage_diagnostics(header, [object()])  # type: ignore[list-item]
