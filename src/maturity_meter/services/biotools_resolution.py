"""Resolve an evaluation request into one with a known repository.

A request with a bio.tools ID is completed from the tool's bio.tools entry:
its repository, if none is given, and its publications' DOIs, added to any
given ones. Ingestion resolves every request this way first, so each
interface treats repositories, IDs and DOIs alike.
"""

import logging
import re
from typing import Any

import httpx
from pydantic import ValidationError

from maturity_meter.external import (
    BiotoolsIngestor,
    EuropePMCIngestor,
    EuropePMCNotFoundError,
)
from maturity_meter.models import (
    EvaluationRequest,
    ResolvedRequest,
    SuppliedData,
    is_known_forge,
    normalize_doi,
    repository_root,
)

logger = logging.getLogger(__name__)


class BiotoolsResolutionError(ValueError):
    """A bio.tools entry could not be resolved into an evaluation request."""


async def _entry(identifier: str, supplied: SuppliedData) -> dict[str, Any]:
    """The supplied bio.tools entry, or else the one fetched from bio.tools."""
    try:
        entry = (
            supplied.biotools
            if supplied.biotools is not None
            else await BiotoolsIngestor(identifier).fetch()
        )
    except (httpx.HTTPError, ValueError, TypeError, AttributeError) as error:
        raise BiotoolsResolutionError(
            f"Could not fetch bio.tools entry {identifier!r}: {error}"
        ) from error
    if not isinstance(entry, dict):
        raise BiotoolsResolutionError(f"Invalid bio.tools entry for {identifier!r}")
    return entry


def _repository_candidate(url: Any) -> str | None:
    """The repository root ``url`` points to, if on a GitHub or GitLab host."""
    if not isinstance(url, str) or not is_known_forge(url):
        return None
    try:
        return repository_root(url)
    except ValueError:
        return None


def _repository(identifier: str, entry: dict[str, Any]) -> str | None:
    """The first GitHub or GitLab repository root in the entry, if any.

    The homepage is checked first, then the links and downloads in their
    listed order. Only GitHub and recognisable GitLab hosts count (see
    :func:`~maturity_meter.models.is_known_forge`), since bio.tools links
    also point to project websites and other forges.
    """
    candidates: list[str | None] = [_repository_candidate(entry.get("homepage"))]
    for field in ("link", "download"):
        links = entry.get(field) or []
        if not isinstance(links, list):
            raise BiotoolsResolutionError(
                f"Invalid {field} in bio.tools entry {identifier!r}"
            )
        candidates.extend(
            _repository_candidate(link.get("url"))
            for link in links
            if isinstance(link, dict)
        )
    return next((c for c in candidates if c is not None), None)


def _listed_doi(identifier: str, doi: Any) -> str:
    """A DOI as listed in the entry, normalised."""
    if not isinstance(doi, str):
        raise BiotoolsResolutionError(f"Invalid DOI in bio.tools entry {identifier!r}")
    try:
        return normalize_doi(doi)
    except ValueError as error:
        raise BiotoolsResolutionError(
            f"Invalid publication DOI in bio.tools entry {identifier!r}: {doi!r}"
        ) from error


async def _europe_pmc_doi(
    identifier: str, pmid: Any, pmcid: Any
) -> tuple[str, dict[str, Any]] | None:
    """The DOI and Europe PMC record of a publication listed without a DOI.

    None, with a warning, if Europe PMC has no such publication or no DOI
    for it.
    """
    if (pmid and (not isinstance(pmid, str) or not re.fullmatch(r"\d+", pmid))) or (
        pmcid and (not isinstance(pmcid, str) or not re.fullmatch(r"PMC\d+", pmcid))
    ):
        raise BiotoolsResolutionError(
            f"Invalid publication identifier in bio.tools entry {identifier!r}"
        )
    try:
        record = await EuropePMCIngestor(pmid=pmid, pmcid=pmcid).fetch()
    except (httpx.HTTPError, EuropePMCNotFoundError) as error:
        logger.warning(
            "Could not resolve publication %s / %s in bio.tools entry %s: %s",
            pmid,
            pmcid,
            identifier,
            error,
        )
        return None
    found_doi = record.get("doi")
    if not isinstance(found_doi, str) or not found_doi:
        logger.warning(
            "Publication %s / %s in bio.tools entry %s has no DOI in Europe PMC",
            pmid,
            pmcid,
            identifier,
        )
        return None
    try:
        return normalize_doi(found_doi), record
    except ValueError as error:
        logger.warning("Invalid DOI returned by Europe PMC: %s", error)
        return None


async def _publication_dois(
    identifier: str, entry: dict[str, Any]
) -> tuple[list[str], dict[str, dict[str, Any]]]:
    """The DOIs of the entry's publications, and the records looked up for them.

    A publication listed with only a PMID or PMCID is looked up in Europe
    PMC; the records of those lookups are returned by DOI.
    """
    publications = entry.get("publication") or []
    if not isinstance(publications, list):
        raise BiotoolsResolutionError(
            f"Invalid publications in bio.tools entry {identifier!r}"
        )
    dois: list[str] = []
    records: dict[str, dict[str, Any]] = {}
    for publication in publications:
        if not isinstance(publication, dict):
            raise BiotoolsResolutionError(
                f"Invalid publication in bio.tools entry {identifier!r}"
            )
        if publication.get("doi"):
            dois.append(_listed_doi(identifier, publication["doi"]))
        elif publication.get("pmid") or publication.get("pmcid"):
            found = await _europe_pmc_doi(
                identifier, publication.get("pmid"), publication.get("pmcid")
            )
            if found is not None:
                doi, record = found
                dois.append(doi)
                records.setdefault(doi, record)
    return dois, records


def _with_repository(
    request: EvaluationRequest,
    repository: str,
    dois: list[str] | None = None,
    data: SuppliedData | None = None,
) -> ResolvedRequest:
    """``request`` with its repository, and optionally other DOIs and data."""
    return ResolvedRequest(
        repository=repository,
        dois=request.dois if dois is None else dois,
        biotools_id=request.biotools_id,
        data=request.data if data is None else data,
    )


async def _from_entry(request: EvaluationRequest, identifier: str) -> ResolvedRequest:
    """Complete ``request`` with the repository and DOIs of its bio.tools entry."""
    supplied = request.data
    entry = await _entry(identifier, supplied)
    found = _repository(identifier, entry)
    repository = request.repository
    if repository is None:
        if found is None:
            raise BiotoolsResolutionError(
                f"No supported GitHub or GitLab repository root in bio.tools entry "
                f"{identifier!r}; provide a repository explicitly."
            )
        repository = found
    elif found is not None and found.casefold() != repository.casefold():
        # GitHub and GitLab paths are case-insensitive, hence casefold().
        logger.warning(
            f"bio.tools entry {identifier!r} points to {found}, not to the given "
            f"repository {repository}; evaluating the given one."
        )
    publication_dois, looked_up = await _publication_dois(identifier, entry)
    pmc_records = dict(supplied.europe_pmc)
    for doi, record in looked_up.items():
        pmc_records.setdefault(doi, record)
    try:
        return _with_repository(
            request,
            repository,
            # Duplicates (in normalized form) are dropped by the request.
            dois=[*request.dois, *publication_dois],
            data=supplied.model_copy(
                update={"biotools": entry, "europe_pmc": pmc_records}
            ),
        )
    except ValidationError as error:
        raise BiotoolsResolutionError(
            f"Invalid bio.tools entry {identifier!r}: {error}"
        ) from error


async def resolve_request(request: EvaluationRequest) -> ResolvedRequest:
    """Complete ``request`` with its bio.tools entry's repository and DOIs.

    With a bio.tools ID, the tool's entry (the supplied one, or else fetched)
    is read:

    - Repository: the one given is used; without one, the entry's first
      GitHub or GitLab repository root, checking the homepage, then the links
      and downloads in their listed order. If both exist and differ, the
      given one is used, with a warning.
    - DOIs: the union of the given DOIs and those of the entry's publications
      (in that order, without duplicates in normalized form). Publications
      listed with only a PMID or PMCID are looked up in Europe PMC.

    With a repository given, a bio.tools entry that cannot be fetched or read
    only causes a warning, and the request's own DOIs are used. A request
    without a bio.tools ID, or already resolved, is returned as it is.

    Parameters
    ----------
    request : EvaluationRequest
        What to evaluate.

    Returns
    -------
    ResolvedRequest
        The request with its repository and DOIs; the entry and the Europe
        PMC records looked up are added to its supplied data, so they are not
        fetched again.

    Raises
    ------
    BiotoolsResolutionError
        Without a given repository: if the entry cannot be fetched or is
        malformed, or it has no supported repository.
    """
    if isinstance(request, ResolvedRequest):
        return request
    repository = request.repository
    if request.biotools_id is None and repository is not None:
        return _with_repository(request, repository)
    identifier = request.biotools_id or ""
    if repository is None:
        return await _from_entry(request, identifier)
    try:
        return await _from_entry(request, identifier)
    except BiotoolsResolutionError as error:
        logger.warning(f"Using only the given DOIs: {error}")
        return _with_repository(request, repository)
