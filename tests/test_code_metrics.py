"""Tests for the Lizard code metrics, which run in a child process."""

import asyncio
import subprocess
import sys

import pytest

from maturity_meter.external.ingestors import code_metrics
from maturity_meter.services.ingestion import _optional


def test_lizard_subprocesses_preserve_code_metrics(tmp_path):
    (tmp_path / "tool.py").write_text("def run():\n    return 1\n", encoding="utf-8")

    assert asyncio.run(code_metrics.CodeMetricsIngestor(tmp_path).fetch()) == {
        "files": 1,
        "functions": 1,
        "total_nloc": 2,
        "total_ccn": 1,
        "avg_ccn": 1.0,
        "nloc_per_file": 2.0,
        "duplicate_rate": 0.0,
    }


def test_worker_does_not_import_the_application(tmp_path):
    (tmp_path / "tool.py").write_text("def run():\n    return 1\n", encoding="utf-8")
    check = tmp_path / "check.py"
    check.write_text(
        f"""import runpy, sys
sys.argv = ["lizard_worker.py", "complexity", {str(tmp_path)!r}, "0"]
try:
    runpy.run_path({str(code_metrics.WORKER)!r}, run_name="__main__")
except SystemExit as exit:
    assert exit.code == 0, exit.code
loaded = sorted(name for name in sys.modules if name.startswith("maturity_meter"))
assert not loaded, loaded
"""
    )
    result = subprocess.run(
        [sys.executable, "-P", str(check)], capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr


@pytest.mark.skipif(sys.platform != "linux", reason="address-space limit is Linux-only")
def test_lizard_memory_failure_is_optional(tmp_path, caplog):
    (tmp_path / "large.py").write_bytes(b"#" * (8 * 1024**2))
    ingestor = code_metrics.CodeMetricsIngestor(tmp_path, memory_mib=1)

    metrics = asyncio.run(_optional("code metrics", ingestor.fetch()))

    assert metrics is None
    assert "Lizard complexity scan ran out of memory" in caplog.text


def test_lizard_timeout_stops_worker(tmp_path, monkeypatch):
    worker = tmp_path / "worker.py"
    worker.write_text("import time\ntime.sleep(30)\n")
    monkeypatch.setattr(code_metrics, "WORKER", worker)
    ingestor = code_metrics.CodeMetricsIngestor(tmp_path, timeout_seconds=1)

    with pytest.raises(code_metrics.CodeMetricsError, match="scan timed out"):
        asyncio.run(ingestor.fetch())
