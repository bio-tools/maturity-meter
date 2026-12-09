"""Compatibility metrics on packaging and workflow integration."""

from maturity_meter.components.utils.checks import (
    Aspect,
    aspect_metric,
    resqui_verdict,
    verdict_metric,
)
from maturity_meter.components.utils.files import (
    CONDA_RECIPE_FILES,
    is_bioconda_file,
    is_packaging_file,
    is_workflow_file,
)
from maturity_meter.components.utils.sources import (
    biotools_types,
    file_name,
    has_file,
    openebench_metric,
    rsec_has,
    verdict,
)
from maturity_meter.models import IngestedData, MetricResult

# Weights of the published-package sources, as set by the consolidation
# session: OpenEBench and OpenSSF Scorecard look across package registries,
# the RSEc entries at one distribution each.
PUBLISHED_PACKAGE_WEIGHTS = {
    "Bioconda (RSEc)": 0.15,
    "Debian Med (RSEc)": 0.15,
    "OpenEBench packages": 0.35,
    "OpenSSF Scorecard": 0.35,
}


def package_availability(data: IngestedData) -> MetricResult:
    """Whether the software can be installed with a package manager.

    Aspects and their sources:

    - published package (weighted, see ``PUBLISHED_PACKAGE_WEIGHTS``):
      Bioconda (0.15) and Debian Med (0.15) entries in RSEc, OpenEBench's
      package check (0.35), and OpenSSF Scorecard's ``has_published_package``
      check (0.35). A source that could not check is left out and the others'
      weights renormalised, so it does not lower the score;
    - packaging recipe (any): a conda recipe (``meta.yaml``, ``recipe.yaml``)
      or a language packaging file in the repository (e.g. ``pyproject.toml``,
      R's ``DESCRIPTION``, ``Cargo.toml``, ``package.json``, ``pom.xml``; see
      :func:`~maturity_meter.components.utils.files.is_packaging_file`).

    OEBFAIR's ``has_published_package`` check is not used: it reported "no
    package" for every tool, including Bioconda packages.

    Parameters
    ----------
    data : IngestedData
        Ingested data.

    Returns
    -------
    MetricResult
        The aspects combined, or ``value=None`` if no source could check.
    """
    return aspect_metric(
        "package_availability",
        {
            "published package": Aspect(
                {
                    "Bioconda (RSEc)": rsec_has(data, is_bioconda_file),
                    "Debian Med (RSEc)": rsec_has(
                        data, lambda n: n.endswith(".debian.yaml")
                    ),
                    "OpenEBench packages": verdict(
                        openebench_metric(data, "distribution.packages")
                    ),
                    "OpenSSF Scorecard": resqui_verdict(
                        data, "has_published_package", {"OpenSSF Scorecard"}
                    ),
                },
                "Publish a package (e.g. in Bioconda or PyPI).",
                rule="weighted",
                weights=PUBLISHED_PACKAGE_WEIGHTS,
            ),
            "packaging recipe": Aspect(
                {
                    "conda recipe": has_file(
                        data, lambda f: file_name(f) in CONDA_RECIPE_FILES
                    ),
                    "language packaging file": has_file(data, is_packaging_file),
                },
                "Add a packaging recipe (e.g. a conda recipe, pyproject.toml, "
                "an R DESCRIPTION or Cargo.toml).",
            ),
        },
    )


def workflow_integration(data: IngestedData) -> MetricResult:
    """Whether the software can be used in workflow systems.

    Sources (any one suffices): a Galaxy entry in RSEc, a Galaxy service link
    in bio.tools, and workflow-manager files (Snakemake, Nextflow, CWL, WDL) in
    the repository.

    Parameters
    ----------
    data : IngestedData
        Ingested data.

    Returns
    -------
    MetricResult
        The reconciled verdict, or ``value=None`` if no source could check.
    """
    links = biotools_types(data, "link")
    return verdict_metric(
        "workflow_integration",
        {
            "Galaxy (RSEc)": rsec_has(data, lambda n: n.endswith(".galaxy.json")),
            "Galaxy service (bio.tools)": None
            if links is None
            else float("Galaxy service" in links),
            "workflow files": has_file(data, is_workflow_file),
        },
        rule="any",
        suggestion="Make the tool usable in Galaxy or a workflow manager.",
    )
