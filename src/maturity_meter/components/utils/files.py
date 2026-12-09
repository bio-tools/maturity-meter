"""Repository file patterns the metrics look for (manifests, build and
linter configuration, tests, containers, packages and environments)."""

from pathlib import PurePosixPath

# Files that declare a project's dependencies, by ecosystem.
DEPENDENCY_MANIFESTS = {
    "requirements.txt",  # Python
    "pyproject.toml",
    "setup.py",
    "setup.cfg",
    "pipfile",
    "environment.yml",  # conda
    "environment.yaml",
    "package.json",  # JavaScript
    "description",  # R
    "renv.lock",
    "cargo.toml",  # Rust
    "go.mod",  # Go
    "pom.xml",  # Java
    "build.gradle",
    "build.gradle.kts",
    "gemfile",  # Ruby
    "cpanfile",  # Perl
    "project.toml",  # Julia
    "conanfile.txt",  # C/C++
    "vcpkg.json",
}


# Configuration files of dependency update tools (Dependabot, Renovate).
DEPENDENCY_UPDATE_FILES = (
    ".github/dependabot.yml",
    ".github/dependabot.yaml",
    "renovate.json",
    "renovate.json5",
    ".renovaterc",
    ".renovaterc.json",
    ".github/renovate.json",
    ".github/renovate.json5",
    ".gitlab/renovate.json",
)


BUILD_FILES = {
    "makefile", "cmakelists.txt", "configure", "configure.ac", "meson.build",
    "pyproject.toml", "setup.py", "pom.xml", "build.gradle", "build.gradle.kts",
    "cargo.toml", "go.mod", "package.json", "description", "snakefile", "justfile",
}  # fmt: skip


LINTER_FILES = {
    ".pre-commit-config.yaml", ".flake8", "ruff.toml", ".ruff.toml", ".pylintrc",
    ".golangci.yml", ".golangci.yaml", ".lintr", ".clang-tidy", ".clang-format",
    ".rubocop.yml", ".prettierrc", "biome.json", ".markdownlint.yaml",
}  # fmt: skip


def is_test_path(path: str) -> bool:
    parts = PurePosixPath(path).parts
    name = parts[-1] if parts else ""
    return (
        any(p in ("test", "tests", "testing", "__tests__", "spec") for p in parts[:-1])
        or name.startswith("test_")
        or "_test." in name
        or ".test." in name
    )


def is_bioconda_file(name: str) -> bool:
    return name.startswith("bioconda_") and name.endswith(".yaml")


# Continuous integration configuration (paths relative to the repository root).
CI_CONFIG_FILES = {
    ".gitlab-ci.yml", ".travis.yml", "azure-pipelines.yml", "jenkinsfile",
    "bitbucket-pipelines.yml", "appveyor.yml", ".appveyor.yml",
}  # fmt: skip
CI_CONFIG_DIRS = (".github/workflows/", ".circleci/", ".woodpecker/")

# Conda recipes: conda-build's meta.yaml and rattler-build's recipe.yaml.
CONDA_RECIPE_FILES = {"meta.yaml", "recipe.yaml"}

# Packaging files of language package managers: a package can be built from
# the repository.
PACKAGING_FILES = {
    # Python
    "pyproject.toml", "setup.py", "setup.cfg",
    # R (CRAN, Bioconductor)
    "description",
    # Julia
    "project.toml", "juliaproject.toml",
    # JavaScript and TypeScript
    "package.json", "deno.json", "jsr.json",
    # Rust, Go
    "cargo.toml", "go.mod",
    # Java and JVM
    "pom.xml", "build.gradle", "build.gradle.kts", "build.sbt",
    # Perl, PHP
    "makefile.pl", "build.pl", "dist.ini", "composer.json",
    # C and C++
    "conanfile.py", "conanfile.txt", "vcpkg.json",
    # Other languages
    "mix.exs", "pubspec.yaml", "package.swift", "shard.yml", "dune-project",
}  # fmt: skip

# Packaging files named after the package, by extension: Ruby gems, Haskell
# Cabal packages, OCaml opam files, Nim packages, NuGet specs, Lua rocks.
PACKAGING_EXTENSIONS = (
    ".gemspec", ".cabal", ".opam", ".nimble", ".nuspec", ".rockspec",
)  # fmt: skip


def is_packaging_file(path: str) -> bool:
    """A language packaging file: a known name (see PACKAGING_FILES) or a
    file named after the package (see PACKAGING_EXTENSIONS)."""
    name = PurePosixPath(path).name
    return name in PACKAGING_FILES or name.endswith(PACKAGING_EXTENSIONS)


# Conda environment files (conda, mamba, micromamba, conda-lock, pixi).
CONDA_ENVIRONMENT_FILES = {
    "environment.yml", "environment.yaml", "conda.yml", "conda.yaml",
    "conda-lock.yml", "conda-lock.yaml", "pixi.toml", "pixi.lock",
}  # fmt: skip


def is_conda_environment_file(path: str) -> bool:
    """A conda environment file: a known name (see CONDA_ENVIRONMENT_FILES), a
    variant such as ``environment-dev.yml`` or ``linux.conda-lock.yml``, or a
    YAML file in an ``envs`` directory (Snakemake's per-rule environments)."""
    pure = PurePosixPath(path)
    name = pure.name
    yaml = name.endswith((".yml", ".yaml"))
    return (
        name in CONDA_ENVIRONMENT_FILES
        or (yaml and name.startswith(("environment-", "environment_", "environment.")))
        or name.endswith((".conda-lock.yml", ".conda-lock.yaml"))
        or (yaml and pure.parent.name == "envs")
    )


# Other files that define or pin the software's environment: lock files and
# environment definitions of other package and environment managers. A plain
# dependency manifest (e.g. requirements.txt, DESCRIPTION) only declares the
# dependencies and counts towards requirements_specified instead.
ENVIRONMENT_FILES = {
    # Python
    "poetry.lock", "uv.lock", "pdm.lock", "pipfile", "pipfile.lock",
    "pylock.toml", "requirements.lock", "requirements-dev.lock",
    "constraints.txt",
    # R
    "renv.lock", "packrat.lock",
    # Julia
    "manifest.toml", "juliamanifest.toml",
    # JavaScript and TypeScript
    "package-lock.json", "npm-shrinkwrap.json", "yarn.lock", "pnpm-lock.yaml",
    "bun.lock", "bun.lockb", "deno.lock",
    # Rust, Go
    "cargo.lock", "go.sum", "go.work.sum",
    # Java and JVM
    "gradle.lockfile",
    # Ruby, PHP, Perl
    "gemfile.lock", "composer.lock", "cpanfile.snapshot",
    # Haskell
    "stack.yaml.lock", "cabal.project.freeze",
    # Other languages
    "mix.lock", "rebar.lock", "pubspec.lock", "package.resolved",
    "packages.lock.json", "shard.lock", "nimble.lock",
    # C and C++
    "conan.lock",
    # Build systems
    "module.bazel.lock",
    # Spack (HPC)
    "spack.yaml", "spack.lock",
    # Nix and Guix
    "flake.nix", "flake.lock", "shell.nix", "default.nix",
    "manifest.scm", "channels.scm", "guix.scm",
    # Devbox
    "devbox.json", "devbox.lock",
}  # fmt: skip


def is_environment_file(path: str) -> bool:
    """A non-conda environment file: a known name (see ENVIRONMENT_FILES) or a
    variant such as ``pylock.dev.toml``, ``Manifest-v1.11.toml`` (Julia) or
    ``tool.opam.locked``."""
    name = PurePosixPath(path).name
    return (
        name in ENVIRONMENT_FILES
        or (name.startswith("pylock.") and name.endswith(".toml"))
        or (name.startswith("manifest-v") and name.endswith(".toml"))
        or name.endswith(".opam.locked")
    )


def is_ci_config(path: str) -> bool:
    """A continuous integration configuration file."""
    return path in CI_CONFIG_FILES or path.startswith(CI_CONFIG_DIRS)


def is_workflow_file(path: str) -> bool:
    """A workflow-manager file: Snakemake, Nextflow, CWL or WDL."""
    name = PurePosixPath(path).name
    return name in ("snakefile", "nextflow.config") or name.endswith(
        (".smk", ".nf", ".cwl", ".wdl")
    )
