from uuid import uuid4

import pytest

from bugle.workers.dispatcher import CeleryAnalysisJobDispatcher


def test_dispatch_sends_only_the_job_id_as_a_string(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    job_id = uuid4()
    sent: list[tuple[object, ...]] = []

    def fake_delay(*args: object, **kwargs: object) -> None:
        sent.append(args)
        assert kwargs == {}

    monkeypatch.setattr("bugle.workers.dispatcher.execute_analysis.delay", fake_delay)

    CeleryAnalysisJobDispatcher().dispatch(job_id)

    assert sent == [(str(job_id),)]
    assert isinstance(sent[0][0], str)
