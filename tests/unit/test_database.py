from bugle.infrastructure.database import get_engine, get_session_factory


def test_database_infrastructure_imports_without_connecting() -> None:
    engine = get_engine()
    session_factory = get_session_factory()

    assert engine is not None
    assert session_factory is not None
