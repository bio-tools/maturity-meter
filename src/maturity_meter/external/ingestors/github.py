"""
Async client for the GitHub API.
Fetches a repository and related metadata and returns the raw JSON, plus a few
trimmed lists (files, contributors, closed issues) used by the maturity metrics.
"""

import asyncio
import base64
import logging
from typing import Any, cast

import httpx

from maturity_meter.external.http import get_json, get_json_optional, get_pages
from maturity_meter.external.protocols import Ingestor

logger = logging.getLogger(__name__)


def get_github_headers(token: str | None = None) -> dict[str, str]:
    """
    Construct headers for GitHub API requests.

    Parameters
    ----------
    token : str | None, optional
        GitHub token; without one, requests are anonymous (60 an hour).

    Returns
    -------
    dict
        A dictionary containing the accept header and, with a token, the
        authorization header.
    """
    headers = {"Accept": "application/vnd.github+json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


PER_PAGE = 100
# Paginated lists are capped so large projects do not exhaust the rate limit:
# at most this many pages (of PER_PAGE items) per list.
MAX_PAGES = 3
# The API version GitHub recommends for these endpoints.
_VERSION_HEADER = {"X-GitHub-Api-Version": "2022-11-28"}


class GitHubIngestor(Ingestor):
    """
    Ingest GitHub repository metadata via the GitHub REST API (raw JSON).

    Parameters
    ----------
    owner : str
        Repository owner.
    repo : str
        Repository name.
    token : str | None, optional
        GitHub token; without one, requests are anonymous (60 an hour).
    """

    def __init__(self, owner: str, repo: str, *, token: str | None = None):
        self.api_base = "https://api.github.com"

        self.owner = owner
        self.repo = repo
        self.token = token

    def _headers(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        """Auth headers, asking for topics in the repo payload as well."""
        # The mercy preview still matters in practice for topics.
        base = get_github_headers(self.token)
        accept = base.get("Accept", "application/vnd.github+json")
        return {
            **base,
            **(extra or {}),
            "Accept": f"{accept}; application/vnd.github.mercy-preview+json",
        }

    @staticmethod
    def _missing(response: httpx.Response) -> bool:
        """Whether an error means GitHub cannot provide the data.

        That covers 404 (missing), 409 (empty repository), 422 and a 403 that
        is not a rate limit (e.g. a contributor list too large to compute).
        Rate limits and other errors still raise.
        """
        rate_limited = response.headers.get("x-ratelimit-remaining") == "0"
        return response.status_code in (404, 409, 422) or (
            response.status_code == 403 and not rate_limited
        )

    async def _get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        url = f"{self.api_base}/repos/{self.owner}/{self.repo}{path}"
        return await get_json(
            url, params=params, headers=self._headers(), follow_redirects=True
        )

    async def _get_optional(
        self,
        path: str,
        what: str,
        params: dict[str, Any] | None = None,
        *,
        only_404: bool = False,
    ) -> Any:
        """GET a repository path, or None when GitHub cannot provide it."""
        url = f"{self.api_base}/repos/{self.owner}/{self.repo}{path}"
        data = await get_json_optional(
            url,
            params=params,
            headers=self._headers(_VERSION_HEADER),
            missing=(404,) if only_404 else self._missing,
        )
        if data is None:
            logger.info(f"No {what} for {self.owner}/{self.repo}")
        return data

    async def _get_pages(
        self, path: str, what: str, params: dict[str, Any] | None = None
    ) -> list[Any] | None:
        """GET up to MAX_PAGES pages of a list endpoint, or None if unavailable."""
        url = f"{self.api_base}/repos/{self.owner}/{self.repo}{path}"
        data = await get_pages(
            url,
            params=params,
            per_page=PER_PAGE,
            max_pages=MAX_PAGES,
            headers=self._headers(),
            missing=self._missing,
        )
        if data is None:
            logger.info(f"No {what} for {self.owner}/{self.repo}")
        return data

    async def fetch(self) -> dict[str, Any]:
        """
        Fetch the repository and related metadata.

        Returns
        -------
        dict
            The repository record (GET /repos/{owner}/{repo}), latest release,
            GitHub Pages, README, languages, and the trimmed ``files``,
            ``default_branch_protected``, ``contributors``, ``closed_issues``
            and ``open_issues``.
        """
        # The repository record gives the default branch; everything else is
        # independent, so it is requested concurrently afterwards.
        repo_data = await self.fetch_repo()
        branch = repo_data.get("default_branch") or "main"
        (
            latest_release_data,
            github_pages,
            readme,
            languages,
            file_tree,
            branch_protected,
            contributors,
            closed_issues,
            open_issues,
        ) = await asyncio.gather(
            self.fetch_latest_release(),
            self.fetch_github_pages(),
            self.fetch_readme(),
            self.fetch_languages(),
            self.fetch_file_tree(branch),
            self.fetch_default_branch_protected(branch),
            self.fetch_contributors(),
            self.fetch_closed_issues(),
            self.fetch_open_issues(),
        )

        # gather() loses the element types beyond six awaitables.
        files, files_truncated = cast(tuple[list[str] | None, bool], file_tree)
        result: dict[str, Any] = {
            "repo": repo_data,
            "latest_release": latest_release_data,
            "github_pages": github_pages,
            "readme": readme,
            "languages": languages,
            "files": files,
            "files_truncated": files_truncated,
            "default_branch_protected": branch_protected,
            "contributors": contributors,
            "closed_issues": closed_issues,
            "open_issues": open_issues,
        }
        return result

    async def fetch_repo(self) -> dict[str, Any]:
        """
        Fetch the full repository object (raw JSON).

        Returns
        -------
        dict
            Raw JSON for the repository from GET /repos/{owner}/{repo}.
        """
        data: dict[str, Any] = await self._get("")
        # Registry URLs can point to a repository's old owner or name.
        full_name = data.get("full_name")
        if isinstance(full_name, str):
            owner, _, repo = full_name.partition("/")
            if owner and repo:
                self.owner, self.repo = owner, repo
        logger.info(f"Ingested data for {self.owner}/{self.repo} successfully")
        return data

    async def fetch_latest_release(self) -> dict[str, Any] | None:
        """
        Fetch the latest release (raw JSON) or return None if the repo has no releases.

        Returns
        -------
        dict | None
            Latest release JSON, or None when GitHub returns 404 (no releases).
        """
        data: dict[str, Any] | None = await self._get_optional(
            "/releases/latest", "releases", only_404=True
        )
        return data

    async def fetch_languages(self) -> dict[str, Any] | None:
        """
        Fetch the programming languages used in the repository.

        Returns
        -------
        dict | None
            Raw JSON for the languages from GET /repos/{owner}/{repo}/languages.
        """
        data: dict[str, Any] | None = await self._get_optional(
            "/languages", "languages", only_404=True
        )
        return data

    async def fetch_github_pages(self) -> dict[str, Any] | None:
        """
        Fetch the GitHub Pages information for the repository.

        Returns
        -------
        dict | None
            Raw JSON for the GitHub Pages from GET /repos/{owner}/{repo}/pages.
        """
        data: dict[str, Any] | None = await self._get_optional(
            "/pages", "GitHub Pages", only_404=True
        )
        return data

    async def fetch_readme(self) -> str | None:
        """
        Fetch the README content (decoded) or return None if not found.

        Returns
        -------
        str | None
            Decoded README content, or None if not found.
        """
        data = await self._get_optional("/readme", "README", only_404=True)
        if data is None:
            return None
        content = base64.b64decode(data.get("content", ""))
        logger.info(f"Ingested README for {self.owner}/{self.repo} successfully")
        return content.decode("utf-8", errors="replace")

    async def fetch_file_tree(self, branch: str) -> tuple[list[str] | None, bool]:
        """
        Fetch the paths of all files on a branch, and whether the list is cut off.

        Parameters
        ----------
        branch : str
            Branch to list, usually the default branch.

        Returns
        -------
        tuple[list[str] | None, bool]
            File paths from GET /git/trees/{branch}?recursive=1 (None if the
            tree is unavailable, e.g. an empty repository), and whether GitHub
            truncated the list (very large trees), in which case a file's
            absence from it proves nothing.
        """
        data = await self._get_optional(
            f"/git/trees/{branch}", "file tree", {"recursive": "1"}
        )
        if data is None:
            return None, False
        truncated = bool(data.get("truncated"))
        if truncated:
            logger.info(f"File tree of {self.owner}/{self.repo} is truncated")
        paths = [
            item["path"] for item in data.get("tree", []) if item["type"] == "blob"
        ]
        return paths, truncated

    async def fetch_files(self, branch: str) -> list[str] | None:
        """
        Fetch the paths of files on a branch (see :meth:`fetch_file_tree`).

        Parameters
        ----------
        branch : str
            Branch to list, usually the default branch.

        Returns
        -------
        list[str] | None
            File paths, or None if unavailable.
        """
        paths, _ = await self.fetch_file_tree(branch)
        return paths

    async def fetch_default_branch_protected(self, branch: str) -> bool | None:
        """
        Fetch whether a branch is protected.

        Parameters
        ----------
        branch : str
            Branch to check, usually the default branch.

        Returns
        -------
        bool | None
            The ``protected`` flag from GET /branches/{branch}, or None.
        """
        data = await self._get_optional(f"/branches/{branch}", "branch")
        return None if data is None else bool(data.get("protected"))

    async def fetch_contributors(self) -> list[dict[str, Any]] | None:
        """
        Fetch contributors and their commit counts.

        Returns
        -------
        list[dict] | None
            ``{"name", "contributions"}`` per contributor, most active first,
            capped at MAX_PAGES * PER_PAGE contributors.
        """
        data = await self._get_pages("/contributors", "contributors")
        if data is None:
            return None
        return [
            {"name": c.get("login"), "contributions": c.get("contributions", 0)}
            for c in data
        ]

    async def fetch_closed_issues(self) -> list[dict[str, Any]] | None:
        """
        Fetch the most recently closed issues (pull requests excluded).

        Returns
        -------
        list[dict] | None
            ``{"created_at", "closed_at"}`` per issue, from at most
            MAX_PAGES * PER_PAGE recently closed issues and pull requests.
        """
        data = await self._get_pages(
            "/issues", "closed issues", {"state": "closed", "sort": "updated"}
        )
        if data is None:
            return None
        return [
            {"created_at": i.get("created_at"), "closed_at": i.get("closed_at")}
            for i in data
            if "pull_request" not in i
        ]

    async def fetch_open_issues(self) -> int | None:
        """
        Fetch the number of open issues, excluding pull requests.

        The repository's ``open_issues_count`` includes pull requests, so this
        uses the search API. Its rate limit is much lower (about 10 requests a
        minute without a token, 30 with one), so any failure here, including
        that limit, only makes the count unavailable instead of failing the
        repository.

        Returns
        -------
        int | None
            Number of open issues, or None if unavailable.
        """
        query = f"repo:{self.owner}/{self.repo} type:issue state:open"
        try:
            data = await get_json(
                f"{self.api_base}/search/issues",
                params={"q": query, "per_page": 1},
                headers=self._headers(),
            )
        except httpx.HTTPError as error:
            logger.warning(
                f"Open issue count unavailable for {self.owner}/{self.repo}: {error}"
            )
            return None
        return None if data is None else int(data.get("total_count", 0))

    async def get_user(self, username: str) -> dict[str, Any]:
        """
        Fetch a GitHub user by username.

        Parameters
        ----------
        username : str
            GitHub username.

        Returns
        -------
        dict
            Raw JSON for the user from GET /users/{username}.
        """
        user: dict[str, Any] = await get_json(
            f"{self.api_base}/users/{username}", headers=self._headers()
        )
        return user
