"""Tests for the environment files metric and its file patterns."""

import pytest

from maturity_meter.components.compatibility.metrics import environment_files
from maturity_meter.components.utils.files import (
    is_conda_environment_file,
    is_environment_file,
)
from maturity_meter.models import EvaluationRequest, IngestedData

URL = "https://github.com/example/tool"


def _data(files: list[str] | None, truncated: bool = False) -> IngestedData:
    repository: dict = {} if files is None else {"files": files}
    if truncated:
        repository["files_truncated"] = True
    return IngestedData(
        request=EvaluationRequest(repository=URL), repository=repository
    )


@pytest.mark.parametrize(
    "path",
    [
        "environment.yml",
        "environment.yaml",
        "binder/environment.yml",
        "environment-dev.yml",
        "environment_gpu.yaml",
        "conda.yaml",
        "conda-lock.yml",
        "linux-64.conda-lock.yml",
        "pixi.toml",
        "pixi.lock",
        "workflow/envs/samtools.yaml",
    ],
)
def test_conda_environment_files(path):
    assert is_conda_environment_file(path)


@pytest.mark.parametrize(
    "path",
    [
        "poetry.lock",
        "uv.lock",
        "pipfile.lock",
        "pylock.toml",
        "pylock.dev.toml",
        "renv.lock",
        "manifest.toml",
        "manifest-v1.11.toml",
        "package-lock.json",
        "yarn.lock",
        "cargo.lock",
        "go.sum",
        "gemfile.lock",
        "spack.yaml",
        "flake.lock",
        "guix.scm",
        "tool.opam.locked",
    ],
)
def test_other_environment_files(path):
    assert is_environment_file(path)


@pytest.mark.parametrize(
    "path",
    [
        "requirements.txt",
        "pyproject.toml",
        "description",
        "dockerfile",
        "environments.yml",
        ".github/workflows/environment.py",
        "envs/readme.md",
        "config.yaml",
    ],
)
def test_not_environment_files(path):
    assert not is_conda_environment_file(path)
    assert not is_environment_file(path)


def test_environment_file_found():
    result = environment_files(_data(["README.md", "envs/Tool.yaml", "uv.lock"]))
    assert result.value == 1
    assert "Tool.yaml" in result.note and "uv.lock" in result.note
    assert not result.suggestions


def test_no_environment_file():
    result = environment_files(_data(["README.md", "requirements.txt"]))
    assert result.value == 0
    assert result.suggestions


def test_unknown_without_a_complete_file_list():
    assert environment_files(_data(None)).value is None
    assert environment_files(_data(["README.md"], truncated=True)).value is None
