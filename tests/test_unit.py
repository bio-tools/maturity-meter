"""Unit tests for reusable processing behavior."""

import logging

from maturity_meter.config import Settings
from maturity_meter.logging_config import configure_logging


def test_runtime_settings_read_project_environment(monkeypatch):
    """Ensure project-prefixed environment variables override defaults."""
    monkeypatch.setenv("MATURITY_METER_LOG_LEVEL", "DEBUG")

    settings = Settings(_env_file=None)

    assert settings.log_level == "DEBUG"


def test_logging_configuration_sets_package_level():
    """Ensure configured log levels apply to package module loggers."""
    settings = Settings(_env_file=None, log_level="DEBUG")

    package_logger = configure_logging(settings)

    assert package_logger.name == "maturity_meter"
    assert (
        logging.getLogger("maturity_meter.services.processing").getEffectiveLevel()
        == logging.DEBUG
    )


def test_http_server_settings_are_typed(monkeypatch):
    """Ensure HTTP bind and public URL settings are parsed and normalized."""
    monkeypatch.setenv("MATURITY_METER_SERVER_PORT", "9000")
    monkeypatch.setenv(
        "MATURITY_METER_SERVER_ROOT_PATH",
        "services/maturity_meter/",
    )
    monkeypatch.setenv(
        "MATURITY_METER_PUBLIC_BASE_URL",
        "https://example.org/maturity_meter/",
    )

    settings = Settings(_env_file=None)

    assert settings.server_port == 9000
    assert settings.server_root_path == "/services/maturity_meter"
    assert str(settings.public_base_url) == ("https://example.org/maturity_meter/")


def test_github_headers_send_given_token():
    """Ensure the GitHub token is sent only when given."""
    from maturity_meter.external.ingestors.github import get_github_headers

    assert "Authorization" not in get_github_headers()
    assert get_github_headers("abc")["Authorization"] == "Bearer abc"


def test_repository_ingestor_gets_tokens_from_settings():
    """Tokens come from settings; GitLab's is sent to gitlab.com only."""
    from maturity_meter.config import Settings
    from maturity_meter.external.ingestors.gitlab import get_gitlab_headers
    from maturity_meter.models import ResolvedRequest
    from maturity_meter.services.ingestion import repository_ingestor

    settings = Settings(_env_file=None, github_token="gh", gitlab_token="gl")
    github = repository_ingestor(
        ResolvedRequest(repository="https://github.com/a/b"), settings
    )
    gitlab = repository_ingestor(
        ResolvedRequest(repository="https://gitlab.example.org/a/b"), settings
    )
    assert github.token == "gh"
    assert gitlab.token == "gl"
    assert get_gitlab_headers("gitlab.com", "gl")["PRIVATE-TOKEN"] == "gl"
    assert "PRIVATE-TOKEN" not in get_gitlab_headers("gitlab.example.org", "gl")
