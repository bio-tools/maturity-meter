"""Compatibility metric on the software's environment files."""

from pathlib import PurePosixPath

from maturity_meter.components.utils.checks import verdict_metric
from maturity_meter.components.utils.files import (
    is_conda_environment_file,
    is_environment_file,
)
from maturity_meter.components.utils.sources import has_file
from maturity_meter.models import IngestedData, MetricResult

# Names shown in the note at most; the rest are counted.
_SHOWN = 5


def environment_files(data: IngestedData) -> MetricResult:
    """Whether the repository defines the environment the software runs in.

    An environment file lets others recreate the software's dependencies, so
    it can be installed next to other tools. Sources (any one suffices):

    - conda environment: ``environment.yml`` and its variants, conda-lock and
      pixi files, and Snakemake's per-rule ``envs/*.yaml``;
    - other environment files: lock files and environment definitions of
      other package managers (e.g. ``poetry.lock``, ``uv.lock``, ``renv.lock``,
      Julia's ``Manifest.toml``, ``package-lock.json``, ``Cargo.lock``, Spack,
      Nix and Guix files).

    A plain dependency manifest (e.g. ``requirements.txt``) is not an
    environment file: it counts towards Maintainability's
    ``requirements_specified``.

    Parameters
    ----------
    data : IngestedData
        Ingested data; uses the repository's file list.

    Returns
    -------
    MetricResult
        1 if an environment file is found, 0 if not, or ``value=None`` without
        a (complete) file list.
    """
    found = sorted(
        {
            PurePosixPath(str(f)).name
            for f in data.repository.get("files") or []
            if is_conda_environment_file(str(f).lower())
            or is_environment_file(str(f).lower())
        }
    )
    shown = ", ".join(found[:_SHOWN]) + (
        f" and {len(found) - _SHOWN} more" if len(found) > _SHOWN else ""
    )
    return verdict_metric(
        "environment_files",
        {
            "conda environment": has_file(data, is_conda_environment_file),
            "other environment files": has_file(data, is_environment_file),
        },
        rule="any",
        suggestion=(
            "Provide an environment file (e.g. a conda environment.yml) or a "
            "lock file (e.g. poetry.lock, renv.lock)."
        ),
        missing="Repository file list unavailable.",
        detail=f"Found: {shown}." if found else "",
    )
