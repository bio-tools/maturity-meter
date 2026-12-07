"""Tests for recognising repository root URLs."""

import pytest

from maturity_meter.models import (
    NotRepositoryRootError,
    is_known_forge,
    repository_root,
)


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://github.com/a/b", "https://github.com/a/b"),
        (" http://www.github.com/a/b.git/ ", "https://github.com/a/b"),
        (
            "https://gitlab.com/group/sub/project",
            "https://gitlab.com/group/sub/project",
        ),
        (
            "https://gitlab.example.org/group/tool",
            "https://gitlab.example.org/group/tool",
        ),
    ],
)
def test_repository_root_is_canonical(url, expected):
    assert repository_root(url) == expected


@pytest.mark.parametrize(
    "url",
    [
        "https://github.com/a/b/releases",
        "https://gitlab.com/group/project/-/tree/main",
        "https://gitlab.example.org/group/project/-/releases",
    ],
)
def test_url_inside_a_repository_is_not_a_root(url):
    with pytest.raises(NotRepositoryRootError):
        repository_root(url)


@pytest.mark.parametrize(
    "url",
    [
        "https://github.com/a",
        "https://github.com/a/b?tab=readme",
        "https://github.com/a/b#readme",
        "ftp://github.com/a/b",
    ],
)
def test_invalid_repository_url(url):
    with pytest.raises(ValueError) as error:
        repository_root(url)
    assert not isinstance(error.value, NotRepositoryRootError)


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://github.com/a/b", True),
        ("https://www.github.com/a/b", True),
        ("https://gitlab.com/a/b", True),
        ("https://gitlab.lcsb.uni.lu/a/b", True),
        ("https://example.org/a/b", False),
        ("https://user.github.io/a/b", False),
        ("https://user.gitlab.io/a/b", False),
        ("https://mygitlab.org/a/b", False),
    ],
)
def test_known_forge(url, expected):
    assert is_known_forge(url) is expected
