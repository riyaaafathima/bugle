import pytest
from pydantic import ValidationError

from bugle.core.settings import Settings


def test_republish_settings_have_sensible_defaults() -> None:
    settings = Settings()

    assert settings.republish_batch_size == 50
    assert settings.republish_grace_period_seconds == 60
    assert settings.republish_dispatch_cooldown_seconds == 300


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("republish_batch_size", 0),
        ("republish_grace_period_seconds", -1),
        ("republish_dispatch_cooldown_seconds", 0),
    ],
)
def test_republish_settings_reject_invalid_values(field: str, value: int) -> None:
    with pytest.raises(ValidationError):
        Settings(**{field: value})
