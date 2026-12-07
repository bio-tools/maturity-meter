"""Smoke tests for the generated Python package."""

import asyncio
import importlib
from importlib.metadata import PackageNotFoundError, version

import pytest

from maturity_meter import EvaluationRequest, __version__, evaluate_maturity


def test_package_has_version():
    """Ensure the package exposes its installed distribution version."""
    try:
        installed_version = version("maturity-meter")
    except PackageNotFoundError:
        installed_version = "0+unknown"

    assert __version__ == installed_version


def test_library_api_evaluates_maturity(monkeypatch):
    """Ensure reusable service logic is available from the package API."""
    from maturity_meter.models import Evaluation, IngestedData
    from maturity_meter.services import processing

    async def fake_ingest(request):
        return IngestedData(request=request, repository={})

    monkeypatch.setattr(processing, "ingest", fake_ingest)
    request = EvaluationRequest(repository="https://github.com/o/r")
    result = asyncio.run(evaluate_maturity(request))

    assert all(
        getattr(result.maturity, dimension).value is None
        for dimension in Evaluation.model_fields
    )


@pytest.mark.parametrize(
    ("module", "name", "requires"),
    [
        ("maturity_meter.main", "main", None),
        ("maturity_meter.adapters.server_runner", "main", "uvicorn"),
        ("maturity_meter.adapters.api.app", "create_app", "fastapi"),
    ],
)
def test_entry_points_import(module, name, requires):
    """Ensure the runtime, HTTP server and API entry points import."""
    if requires:
        pytest.importorskip(requires)
    assert callable(getattr(importlib.import_module(module), name))
