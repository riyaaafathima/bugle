import pytest

from bugle.modules.repository.application import (
    InvalidRepositoryUrlError,
    UnsupportedRepositoryUrlError,
    normalize_github_clone_url,
)

VALID = "https://github.com/acme/payments-api.git"


def test_normalizes_public_github_https_url() -> None:
    assert normalize_github_clone_url("https://github.com/acme/payments-api") == VALID
    assert (
        normalize_github_clone_url("  https://github.com/acme/payments-api.git/  ")
        == VALID
    )


def test_lowercases_owner_and_repository() -> None:
    assert normalize_github_clone_url("https://GitHub.com/ACME/Payments-API") == VALID


@pytest.mark.parametrize(
    "remote_url",
    [
        "",
        "not a url",
        "https://github.com/acme",
        "https://github.com/acme/payments-api/tree/main",
        "https://github.com/acme/payments-api.git?token=1",
        "https://user:ghp_secret@github.com/acme/payments-api.git",
        "/tmp/payments-api.git",
        "./payments-api",
        "../payments-api",
        "file:///tmp/payments-api.git",
        "file:/tmp/payments-api.git",
        r"C:\repos\payments-api",
    ],
)
def test_rejects_invalid_urls(remote_url: str) -> None:
    with pytest.raises(InvalidRepositoryUrlError) as exc_info:
        normalize_github_clone_url(remote_url)

    assert "ghp_secret" not in str(exc_info.value)


@pytest.mark.parametrize(
    "remote_url",
    [
        "http://github.com/acme/payments-api.git",
        "git://github.com/acme/payments-api.git",
        "ssh://git@github.com/acme/payments-api.git",
        "git@github.com:acme/payments-api.git",
        "ftp://github.com/acme/payments-api.git",
        "https://gitlab.com/acme/payments-api.git",
        "https://github.com.evil.example/acme/payments-api.git",
        "https://evil.example/github.com/acme/payments-api.git",
    ],
)
def test_rejects_unsupported_protocols_and_hosts(remote_url: str) -> None:
    with pytest.raises(UnsupportedRepositoryUrlError):
        normalize_github_clone_url(remote_url)


@pytest.mark.parametrize(
    "remote_url",
    [
        "https://127.0.0.1/acme/payments-api.git",
        "https://localhost/acme/payments-api.git",
        "https://10.0.0.12/acme/payments-api.git",
        "https://169.254.169.254/latest/meta-data",
        "https://[::1]/acme/payments-api.git",
        "https://192.168.1.10/acme/payments-api.git",
        "https://metadata.google.internal/acme/payments-api.git",
    ],
)
def test_rejects_private_and_internal_addresses(remote_url: str) -> None:
    with pytest.raises(UnsupportedRepositoryUrlError):
        normalize_github_clone_url(remote_url)
