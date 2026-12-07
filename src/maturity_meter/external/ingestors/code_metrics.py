"""
Source-code metrics with Lizard (https://github.com/terryyin/lizard).
Analyses a local checkout of the repository and computes
cyclomatic complexity, lines of code and the duplicate-code rate, following
the FAIR Toolbox maturity model's analyzer.

Each scan runs in a child process (:mod:`.lizard_worker`) with its own memory
limit and timeout, so one very large repository cannot exhaust the machine's
memory or hold up an evaluation.
"""

import asyncio
import contextlib
import json
import logging
import sys
from pathlib import Path
from typing import Any

from maturity_meter.external.protocols import Ingestor

from .lizard_worker import MEMORY_LIMIT_EXIT_CODE

logger = logging.getLogger(__name__)

# Run as a script, so the child does not import this package (see the module).
WORKER = Path(__file__).with_name("lizard_worker.py")


class CodeMetricsError(Exception):
    """Raised when the repository cannot be analysed."""


class CodeMetricsIngestor(Ingestor):
    """
    Compute source-code metrics for a repository.

    Parameters
    ----------
    checkout : pathlib.Path
        Local checkout of the repository to analyse.
    memory_mib : int | None, optional
        Memory limit of each scan in MiB, enforced on Linux; none by default.
    timeout_seconds : float | None, optional
        Time limit of each scan; none by default.
    """

    def __init__(
        self,
        checkout: Path,
        *,
        memory_mib: int | None = None,
        timeout_seconds: float | None = None,
    ):
        self.checkout = checkout
        self.memory_mib = memory_mib
        self.timeout_seconds = timeout_seconds

    async def _scan(self, scan: str) -> Any:
        """Run one scan in a child process and read its JSON result.

        Raises
        ------
        TimeoutError
            If the scan takes longer than the time limit; it is stopped.
        CodeMetricsError
            If the scan runs out of memory or fails.
        """
        process = await asyncio.create_subprocess_exec(
            sys.executable,
            # -P: do not put the worker's folder on sys.path, where the other
            # ingestors' modules could shadow libraries.
            "-P",
            str(WORKER),
            scan,
            str(self.checkout),
            str(self.memory_mib or 0),
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        output = asyncio.create_task(process.communicate())
        try:
            stdout, _ = await asyncio.wait_for(
                asyncio.shield(output), timeout=self.timeout_seconds
            )
        except BaseException:
            with contextlib.suppress(ProcessLookupError):
                process.kill()
            await output
            raise
        if process.returncode == MEMORY_LIMIT_EXIT_CODE:
            raise CodeMetricsError(
                f"Lizard {scan} scan ran out of memory (limit: {self.memory_mib} MiB)"
            )
        if process.returncode != 0:
            raise CodeMetricsError(
                f"Lizard {scan} scan exited with {process.returncode}"
            )
        try:
            return json.loads(stdout)
        except ValueError as error:
            raise CodeMetricsError(
                f"Lizard {scan} scan returned invalid JSON"
            ) from error

    async def fetch(self) -> dict[str, Any]:
        """
        Analyse the checkout.

        The complexity scan is required; if only the duplicate-code scan
        fails, its rate is None and the other metrics are kept.

        Returns
        -------
        dict
            ``files``, ``functions``, ``total_nloc``, ``total_ccn``,
            ``avg_ccn`` and ``nloc_per_file`` (None without functions or
            files), and ``duplicate_rate`` in percent (None if unavailable).

        Raises
        ------
        CodeMetricsError
            If the complexity scan fails or times out.
        """
        try:
            complexity = await self._scan("complexity")
        except TimeoutError as error:
            raise CodeMetricsError("Lizard complexity scan timed out") from error
        try:
            duplicate_rate = await self._scan("duplicate-code")
        except TimeoutError:
            logger.warning("Lizard duplicate-code scan timed out")
            duplicate_rate = None
        except CodeMetricsError as error:
            logger.warning(f"Skipping duplicate-code rate: {error}")
            duplicate_rate = None
        metrics = {**complexity, "duplicate_rate": duplicate_rate}
        logger.info(f"Computed code metrics for {self.checkout}")
        return metrics
