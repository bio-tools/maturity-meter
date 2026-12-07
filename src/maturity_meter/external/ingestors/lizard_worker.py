"""Run one Lizard scan in a child process, under a memory limit.

:class:`~maturity_meter.external.ingestors.code_metrics.CodeMetricsIngestor`
runs this file as a script, not as a module of the package, so the child
loads only Lizard and the standard library, not the whole application::

    python -P lizard_worker.py <complexity|duplicate-code> <checkout> <MiB>

The memory limit (in MiB, 0 for none; enforced on Linux) is applied before
Lizard is imported. The result is written to standard output as JSON; a scan
that runs out of memory exits with :data:`MEMORY_LIMIT_EXIT_CODE`. Keep this
file free of imports from the package.
"""

import contextlib
import errno
import json
import sys
from pathlib import Path
from typing import Any

# Python itself exits with 1 (uncaught exception) or 2 (bad command line).
MEMORY_LIMIT_EXIT_CODE = 3
SCANS = ("complexity", "duplicate-code")


def _limit_memory(mib: int) -> None:
    """Cap this process's address space at ``mib`` MiB (Linux; 0 for none)."""
    if mib <= 0 or sys.platform != "linux":
        return
    import resource

    limit = mib * 1024**2
    soft, hard = resource.getrlimit(resource.RLIMIT_AS)
    if soft != resource.RLIM_INFINITY:
        limit = min(limit, soft)
    resource.setrlimit(resource.RLIMIT_AS, (limit, hard))


def complexity(path: Path) -> dict[str, Any]:
    """Complexity and size metrics of the code under ``path``.

    Parameters
    ----------
    path : pathlib.Path
        Directory to analyse.

    Returns
    -------
    dict
        ``files``, ``functions``, ``total_nloc``, ``total_ccn``, ``avg_ccn``
        and ``nloc_per_file`` (None without functions or files).
    """
    import lizard

    total_nloc = total_ccn = functions = files = 0
    for file_result in lizard.analyze([str(path)]):
        files += 1
        for function in file_result.function_list:
            total_nloc += function.nloc
            total_ccn += function.cyclomatic_complexity
            functions += 1
    return {
        "files": files,
        "functions": functions,
        "total_nloc": total_nloc,
        "total_ccn": total_ccn,
        "avg_ccn": round(total_ccn / functions, 2) if functions else None,
        "nloc_per_file": round(total_nloc / files, 2) if files else None,
    }


def duplicate_rate(path: Path) -> float:
    """Duplicate-code rate (%) of the code under ``path``.

    Lizard's duplicate-code extension keeps the tokens of the whole code base
    in memory (about 1 GB for a 120 MB repository), hence the memory limit.

    Parameters
    ----------
    path : pathlib.Path
        Directory to analyse.

    Returns
    -------
    float
        The rate in percent, to two decimals.
    """
    import lizard
    from lizard_ext.lizardduplicate import LizardExtension

    duplicate = LizardExtension()
    for _ in lizard.analyze([str(path)], exts=lizard.get_extensions([duplicate])):
        pass
    for _ in duplicate.get_duplicates():
        pass
    return float(f"{duplicate.duplicate_rate() * 100:.2f}")


def main(argv: list[str]) -> int:
    """Run the scan named in ``argv`` and print its result as JSON.

    Parameters
    ----------
    argv : list[str]
        The scan, the directory to analyse and the memory limit in MiB.

    Returns
    -------
    int
        The exit code: 0, or MEMORY_LIMIT_EXIT_CODE.
    """
    scan, path, memory_mib = argv
    if scan not in SCANS:
        raise SystemExit(f"Unknown scan: {scan!r}")
    _limit_memory(int(memory_mib))
    try:
        # Lizard prints warnings to stdout; keep stdout for the result.
        with contextlib.redirect_stdout(sys.stderr):
            result: dict[str, Any] | float = (
                complexity(Path(path))
                if scan == "complexity"
                else duplicate_rate(Path(path))
            )
    except MemoryError:
        return MEMORY_LIMIT_EXIT_CODE
    except OSError as error:
        # Allocations outside Python's heap (e.g. reading files while
        # importing) fail with ENOMEM instead.
        if error.errno == errno.ENOMEM:
            return MEMORY_LIMIT_EXIT_CODE
        raise
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
