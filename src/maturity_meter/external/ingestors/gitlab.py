"""
Async client for the GitLab API.
Fetches a project and related metadata and returns the raw JSON.
"""

import asyncio
import logging
from typing import Any, cast
from urllib.parse import quote

from maturity_meter.external.http import get_json, get_json_optional, get_pages
from maturity_meter.external.protocols import Ingestor

logger = logging.getLogger(__name__)


def get_gitlab_headers(
    host: str = "gitlab.com", token: str | None = None
) -> dict[str, str]:
    """
    Construct headers for GitLab API requests.

    The ``PRIVATE-TOKEN`` header is only included for ``gitlab.com``. The
    token is never sent to other hosts, since any GitLab instance can be
    requested.

    Parameters
    ----------
    host : str, default="gitlab.com"
        GitLab instance the request is for.
    token : str | None, optional
        gitlab.com token.

    Returns
    -------
    dict
        A dictionary containing the accept header and, for gitlab.com with a
        token, the token header.
    """
    headers = {"Accept": "application/json"}
    if token and host == "gitlab.com":
        headers["PRIVATE-TOKEN"] = token
    return headers


PER_PAGE = 100
# Paginated lists are capped so large projects do not exhaust the rate limit:
# at most this many pages (of PER_PAGE items) per list; file trees get more.
MAX_PAGES = 3
MAX_TREE_PAGES = 10


class GitLabIngestor(Ingestor):
    """
    Ingest GitLab project metadata via the GitLab REST API v4 (raw JSON).

    Parameters
    ----------
    owner : str
        Project namespace; may contain subgroups (e.g. ``group/subgroup``).
    repo : str
        Project name.
    host : str, default="gitlab.com"
        GitLab instance hosting the project (gitlab.com or self-hosted).
    token : str | None, optional
        gitlab.com token; never sent to other hosts.
    """

    def __init__(
        self,
        owner: str,
        repo: str,
        host: str = "gitlab.com",
        *,
        token: str | None = None,
    ):
        self.host = host
        self.token = token
        self.api_base = f"https://{host}/api/v4"

        self.owner = owner
        self.repo = repo
        # GitLab addresses projects by URL-encoded full path.
        self.project_url = (
            f"{self.api_base}/projects/{quote(f'{owner}/{repo}', safe='')}"
        )

    async def _get(self, url: str, params: dict[str, Any] | None = None) -> Any:
        # Redirects are followed for e.g. the latest-release permalink.
        return await get_json(
            url,
            params=params,
            headers=get_gitlab_headers(self.host, self.token),
            follow_redirects=True,
        )

    async def _get_optional(
        self,
        url: str,
        what: str,
        params: dict[str, Any] | None = None,
        *,
        missing: tuple[int, ...] = (403, 404),
    ) -> Any | None:
        """GET ``url``, or None when missing or the feature is disabled.

        GitLab answers 403 when a project feature (e.g. releases) is off.
        """
        data = await get_json_optional(
            url,
            params=params,
            headers=get_gitlab_headers(self.host, self.token),
            follow_redirects=True,
            missing=missing,
        )
        if data is None:
            logger.info(f"No {what} for {self.owner}/{self.repo}")
        return data

    async def _get_pages(
        self,
        url: str,
        what: str,
        params: dict[str, Any] | None = None,
        max_pages: int = MAX_PAGES,
    ) -> list[Any] | None:
        """GET up to ``max_pages`` pages of a list endpoint, or None."""
        data = await get_pages(
            url,
            params=params,
            per_page=PER_PAGE,
            max_pages=max_pages,
            headers=get_gitlab_headers(self.host, self.token),
            missing=(403, 404),
        )
        if data is None:
            logger.info(f"No {what} for {self.owner}/{self.repo}")
        return data

    async def fetch(self) -> dict[str, Any]:
        """
        Fetch the project and related metadata.

        Returns
        -------
        dict
            Raw JSON for the project, latest release, README, and languages.
        """
        # The project record gives the default branch and README location;
        # everything else is independent, so it is requested concurrently.
        repo_data = await self.fetch_repo()
        branch = repo_data.get("default_branch") or "main"
        (
            latest_release_data,
            readme,
            languages,
            file_tree,
            branch_protected,
            contributors,
            closed_issues,
            open_issues,
        ) = await asyncio.gather(
            self.fetch_latest_release(),
            self.fetch_readme(repo_data),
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

    async def fetch_file_tree(self, branch: str) -> tuple[list[str] | None, bool]:
        """
        Fetch the paths of files on a branch, and whether the list is cut off.

        Parameters
        ----------
        branch : str
            Branch to list, usually the default branch.

        Returns
        -------
        tuple[list[str] | None, bool]
            File paths from GET /repository/tree?recursive=true, capped at
            MAX_TREE_PAGES * PER_PAGE entries and always including the files
            in the root directory (None if unavailable), and whether the cap
            was reached, in which case a file's absence proves nothing.
        """
        url = f"{self.project_url}/repository/tree"
        # The recursive listing puts directories first, so on large projects
        # the cap can cut off root files (manifests, licences, Dockerfiles,
        # ...). Those matter most, so the root is also listed on its own.
        recursive, root = await asyncio.gather(
            self._get_pages(
                url,
                "file tree",
                {"recursive": "true", "ref": branch},
                max_pages=MAX_TREE_PAGES,
            ),
            self._get_pages(url, "root files", {"ref": branch}),
        )
        if recursive is None and root is None:
            return None, False
        truncated = len(recursive or []) >= MAX_TREE_PAGES * PER_PAGE
        if truncated:
            logger.info(f"File tree of {self.owner}/{self.repo} is truncated")
        paths = [
            item["path"]
            for item in [*(root or []), *(recursive or [])]
            if item.get("type") == "blob"
        ]
        return list(dict.fromkeys(paths)), truncated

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
            The ``protected`` flag from GET /repository/branches/{branch}.
        """
        url = f"{self.project_url}/repository/branches/{quote(branch, safe='')}"
        data = await self._get_optional(url, "branch")
        return None if not isinstance(data, dict) else bool(data.get("protected"))

    async def fetch_contributors(self) -> list[dict[str, Any]] | None:
        """
        Fetch contributors and their commit counts.

        Returns
        -------
        list[dict] | None
            ``{"name", "contributions"}`` per contributor, most active first,
            capped at MAX_PAGES * PER_PAGE contributors.
        """
        data = await self._get_pages(
            f"{self.project_url}/repository/contributors",
            "contributors",
            {"order_by": "commits", "sort": "desc"},
        )
        if data is None:
            return None
        return [
            {"name": c.get("name"), "contributions": c.get("commits", 0)} for c in data
        ]

    async def fetch_closed_issues(self) -> list[dict[str, Any]] | None:
        """
        Fetch the most recently closed issues.

        Returns
        -------
        list[dict] | None
            ``{"created_at", "closed_at"}`` per issue, capped at
            MAX_PAGES * PER_PAGE issues.
        """
        data = await self._get_pages(
            f"{self.project_url}/issues",
            "closed issues",
            {"state": "closed", "order_by": "updated_at", "sort": "desc"},
        )
        if data is None:
            return None
        return [
            {"created_at": i.get("created_at"), "closed_at": i.get("closed_at")}
            for i in data
        ]

    async def fetch_open_issues(self) -> int | None:
        """
        Fetch the number of open issues.

        Returns
        -------
        int | None
            ``opened`` count from GET /issues_statistics, or None.
        """
        data = await self._get_optional(
            f"{self.project_url}/issues_statistics", "issue statistics"
        )
        if not isinstance(data, dict):
            return None
        return int(data.get("statistics", {}).get("counts", {}).get("opened", 0))

    async def fetch_repo(self) -> dict[str, Any]:
        """
        Fetch the full project object (raw JSON), including its license.

        Returns
        -------
        dict
            Raw JSON for the project from GET /projects/:id.
        """
        logger.debug(f"Fetching project: {self.project_url}")
        data = await self._get(self.project_url, params={"license": "true"})
        if not isinstance(data, dict):
            # Hosts that are not GitLab typically answer with an HTML page.
            raise ValueError(f"{self.host} did not return GitLab API JSON")
        logger.info(f"Ingested data for {self.owner}/{self.repo} successfully")
        return data

    async def fetch_latest_release(self) -> dict[str, Any] | None:
        """
        Fetch the latest release (raw JSON) or return None if there are none.

        Returns
        -------
        dict | None
            Latest release JSON, or None when GitLab returns 404 (no releases).
        """
        url = f"{self.project_url}/releases/permalink/latest"
        data: dict[str, Any] | None = await self._get_optional(url, "releases")
        return data

    async def fetch_languages(self) -> dict[str, Any] | None:
        """
        Fetch the programming languages used in the project.

        Returns
        -------
        dict | None
            Language name to percentage, from GET /projects/:id/languages.
        """
        url = f"{self.project_url}/languages"
        data: dict[str, Any] | None = await self._get_optional(url, "languages")
        return data

    async def fetch_readme(self, repo_data: dict[str, Any] | None = None) -> str | None:
        """
        Fetch the README content or return None if not found.

        Parameters
        ----------
        repo_data : dict, optional
            Project JSON from :meth:`fetch_repo`; fetched when omitted.

        Returns
        -------
        str | None
            README content, or None if not found.
        """
        repo_data = repo_data or await self.fetch_repo()
        readme_url = repo_data.get("readme_url")
        branch = repo_data.get("default_branch")
        if not readme_url or not branch:
            logger.info(f"No README found for {self.owner}/{self.repo}")
            return None
        # readme_url looks like https://<host>/<path>/-/blob/<branch>/<file>
        file_path = readme_url.split(f"/-/blob/{branch}/", 1)[-1]
        url = f"{self.project_url}/repository/files/{quote(file_path, safe='')}/raw"
        content: str | None = await self._get_optional(
            url, "README", {"ref": branch}, missing=(404,)
        )
        if content is None:
            return None
        logger.info(f"Ingested README for {self.owner}/{self.repo} successfully")
        return content

    async def get_user(self, username: str) -> dict[str, Any] | None:
        """
        Fetch a GitLab user by username.

        Parameters
        ----------
        username : str
            GitLab username.

        Returns
        -------
        dict | None
            Raw JSON for the user from GET /users?username=..., or None if
            no such user exists.
        """
        users: list[dict[str, Any]] = await self._get(
            f"{self.api_base}/users", params={"username": username}
        )
        return users[0] if users else None
