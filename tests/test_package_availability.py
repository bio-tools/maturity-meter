"""Tests for the package availability metric and the weighted rule."""

import pytest

from maturity_meter.components.compatibility.metrics import package_availability
from maturity_meter.components.utils import reconcile, reconcile_weighted
from maturity_meter.components.utils.files import is_packaging_file
from maturity_meter.models import EvaluationRequest, IngestedData

URL = "https://github.com/example/tool"


def _data(
    *,
    rsec: list[str] | None = None,
    openebench: bool | None = None,
    openssf: str | None = None,
    files: list[str] | None = None,
) -> IngestedData:
    checks = []
    if openssf is not None:
        checks.append(
            {
                "assessesIndicator": {
                    "@id": "https://w3id.org/everse/i/indicators/has_published_package"
                },
                "checkingSoftware": {"name": "OpenSSF Scorecard"},
                "output": openssf,
            }
        )
    return IngestedData(
        request=EvaluationRequest(repository=URL),
        repository={} if files is None else {"files": files},
        rsec=None if rsec is None else {"files": rsec},
        openebench=None
        if openebench is None
        else {"metrics": {"distribution": {"packages": openebench}}},
        quality_checks={"checks": checks} if checks else None,
    )


def test_weighted_mean_of_answered_sources():
    assert reconcile_weighted([1.0, 0.0, 1.0], [0.15, 0.15, 0.35]) == pytest.approx(
        0.5 / 0.65
    )


def test_unanswered_sources_do_not_lower_the_score():
    assert reconcile_weighted([None, None, 1.0, None], [0.15, 0.15, 0.35, 0.35]) == 1
    assert reconcile_weighted([None, None], [0.5, 0.5]) is None


def test_weights_must_match_the_rule_and_sources():
    with pytest.raises(ValueError):
        reconcile({"a": 1.0}, "weighted")
    with pytest.raises(ValueError):
        reconcile({"a": 1.0}, "any", {"a": 1.0})
    with pytest.raises(ValueError):
        reconcile({"a": 1.0, "b": 0.0}, "weighted", {"a": 1.0})


def test_published_package_weights():
    # Not in Bioconda or Debian Med (RSEc knows the tool), but OpenEBench and
    # OpenSSF Scorecard find a package: 0.7 of the weight says yes.
    result = package_availability(
        _data(rsec=[], openebench=True, openssf="true", files=[])
    )
    published = 0.7
    assert result.value == pytest.approx((published + 0) / 2)
    assert "published package: 0.70" in result.note


def test_published_package_without_some_sources():
    """Only OpenEBench answers: its yes is the whole answer."""
    result = package_availability(_data(openebench=True))
    assert result.value == 1
    assert "packaging recipe: unknown" in result.note


def test_rsec_counts_a_missing_distribution_as_no():
    """RSEc knows the tool: in Bioconda (0.15) but not Debian Med (0.15)."""
    result = package_availability(_data(rsec=["bioconda_tool.yaml"]))
    assert result.value == pytest.approx(0.5)


def test_language_packaging_file_counts_as_recipe():
    result = package_availability(_data(files=["DESCRIPTION", "R/tool.R"]))
    assert result.value == 1
    assert "language packaging file yes" in result.note


@pytest.mark.parametrize(
    "path",
    [
        "pyproject.toml",
        "setup.py",
        "description",
        "project.toml",
        "package.json",
        "cargo.toml",
        "go.mod",
        "pom.xml",
        "build.gradle.kts",
        "makefile.pl",
        "conanfile.py",
        "vcpkg.json",
        "tool.gemspec",
        "tool.cabal",
        "tool.opam",
        "tool.rockspec",
    ],
)
def test_packaging_files(path):
    assert is_packaging_file(path)


@pytest.mark.parametrize(
    "path", ["requirements.txt", "cargo.lock", "tool.opam.locked", "meta.yaml"]
)
def test_not_packaging_files(path):
    assert not is_packaging_file(path)
