"""GitHub's REST API: what the status bar asks every few seconds.

`runner_status` and `job_progress` ask here and not through `gh`: one
request through the app's network (`http.fetch`), with the token of
`gh`, and no process per question. Each answer keeps its `ETag`, and
the next request for the same URL sends it in `If-None-Match`: if
nothing changed GitHub answers 304, which spends no quota, and the
answer kept is read again.
"""

import json
import re
import threading
from typing import Any

from pydantic import BaseModel, Field, ValidationError

from app.api import http

API = "https://api.github.com/"
# Seconds a request may last before it counts as no answer.
TIMEOUT = 30.0

_LOCK = threading.Lock()
# url -> (its ETag, its body and the URL of its next page)
_KEPT: dict[str, tuple[str, bytes, str]] = {}
# `<https://api.github.com/…?page=2>; rel="next"`
_NEXT = re.compile(r'<([^>]+)>;\s*rel="next"')


class Plan(BaseModel):
    """The account's plan: `free`, `pro`."""

    name: str


class User(BaseModel):
    """The account of the token."""

    login: str
    plan: Plan


class Repo(BaseModel):
    """A repo of the account."""

    name: str
    private: bool


class Variable(BaseModel):
    """A variable of GitHub Actions of a repo."""

    name: str
    value: str


class Run(BaseModel):
    """A run of a workflow."""

    id: int
    workflow_id: int


class _Variables(BaseModel):
    variables: list[Variable]


class _Runners(BaseModel):
    runners: list[dict[str, Any]]


class _Runs(BaseModel):
    total_count: int
    workflow_runs: list[Run]


class _Jobs(BaseModel):
    jobs: list[dict[str, Any]]


class _Usage(BaseModel):
    items: list[dict[str, Any]] = Field(default_factory=list[dict[str, Any]], alias="usageItems")


class GitHubError(OSError):
    """GitHub refused, did not answer, or answered something else."""


def _page(token: str, url: str) -> tuple[bytes, str]:
    """Return a page's body and the URL of the next, or nothing.

    With a body kept for the URL it sends its ETag, and a 304 gives it
    back.
    """
    with _LOCK:
        kept = _KEPT.get(url)
    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if kept is not None:
        headers["If-None-Match"] = kept[0]
    try:
        answer = http.fetch(url, headers=headers, timeout=TIMEOUT)
    except http.HttpError as exc:
        raise GitHubError(_said(exc)) from exc
    except OSError as exc:
        raise GitHubError(f"GitHub: {exc}") from exc
    if answer.status == 304 and kept is not None:
        return kept[1], kept[2]
    found = _NEXT.search(answer.headers.get("link", ""))
    following = found.group(1) if found else ""
    etag = answer.headers.get("etag", "")
    if etag:
        with _LOCK:
            _KEPT[url] = (etag, answer.body, following)
    return answer.body, following


def _said(exc: http.HttpError) -> str:
    """Return «GitHub: 404 Not Found», with GitHub's own message."""
    try:
        message = str(json.loads(exc.body or b"{}").get("message", ""))
    except (ValueError, AttributeError):
        message = ""
    return f"GitHub: {exc.status} {message or exc}".strip()


def _read[M: BaseModel](body: bytes, shape: type[M]) -> M:
    """Read an answer with its model; `GitHubError` if it is not."""
    try:
        return shape.model_validate_json(body)
    except ValidationError as exc:
        raise GitHubError(f"GitHub: {exc}") from exc


def _pages(token: str, path: str) -> list[bytes]:
    """Return the body of each page of a list."""
    bodies: list[bytes] = []
    url = API + path
    while url:
        body, url = _page(token, url)
        bodies.append(body)
    return bodies


def user(token: str) -> User:
    """Return the account of the token, with its plan."""
    return _read(_page(token, API + "user")[0], User)


def owned_repos(token: str) -> list[Repo]:
    """Return the repos the account owns, public and private."""
    found: list[Repo] = []
    for body in _pages(token, "user/repos?affiliation=owner&per_page=100"):
        try:
            found += [Repo.model_validate(item) for item in json.loads(body)]
        except ValueError as exc:  # ValidationError is one
            raise GitHubError(f"GitHub: {exc}") from exc
    return found


def variables(token: str, repo: str) -> dict[str, str]:
    """Return the repo's variables of GitHub Actions, by name."""
    found: dict[str, str] = {}
    for body in _pages(token, f"repos/{repo}/actions/variables?per_page=30"):
        found |= {item.name: item.value for item in _read(body, _Variables).variables}
    return found


def runners(token: str, repo: str) -> list[dict[str, Any]]:
    """Return the repo's own runners: name, status, busy and labels."""
    found: list[dict[str, Any]] = []
    for body in _pages(token, f"repos/{repo}/actions/runners?per_page=100"):
        found += _read(body, _Runners).runners
    return found


def queued(token: str, repo: str) -> int:
    """Return how many runs of the repo wait for a runner."""
    path = f"repos/{repo}/actions/runs?status=queued&per_page=1"
    return _read(_page(token, API + path)[0], _Runs).total_count


def running(token: str, repo: str) -> list[Run]:
    """Return the repo's runs in progress."""
    found: list[Run] = []
    for body in _pages(token, f"repos/{repo}/actions/runs?status=in_progress&per_page=100"):
        found += _read(body, _Runs).workflow_runs
    return found


def jobs(token: str, repo: str, run: int) -> list[dict[str, Any]]:
    """Return the jobs of a run, each with its steps."""
    found: list[dict[str, Any]] = []
    for body in _pages(token, f"repos/{repo}/actions/runs/{run}/jobs?per_page=100"):
        found += _read(body, _Jobs).jobs
    return found


def successful(token: str, repo: str, workflow: int, count: int) -> list[int]:
    """Return the ids of the workflow's last `count` successful runs."""
    path = f"repos/{repo}/actions/workflows/{workflow}/runs?status=success&per_page={count}"
    return [run.id for run in _read(_page(token, API + path)[0], _Runs).workflow_runs]


def usage(token: str, login: str, year: int, month: int) -> list[dict[str, Any]]:
    """Return the account's billing detail of the month."""
    path = f"users/{login}/settings/billing/usage?year={year}&month={month}"
    return _read(_page(token, API + path)[0], _Usage).items
