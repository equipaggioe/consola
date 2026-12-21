"""GitHub's API asked again without spending quota (`api/github.py`)."""

from collections.abc import Mapping

import pytest

from app.api import github, http


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, dict[str, str]]]:
    """Answer like GitHub, and keep what each request sent."""
    requests: list[tuple[str, dict[str, str]]] = []
    tag = 'W/"abc"'

    def fetch(
        url: str, *, headers: Mapping[str, str] | None = None, timeout: float = 30.0
    ) -> http.Response:
        del timeout
        requests.append((url, dict(headers or {})))
        if (headers or {}).get("If-None-Match") == tag:
            return http.Response(304, {}, b"")
        if url.endswith("page=2"):
            return http.Response(200, {"etag": 'W/"two"'}, b'[{"name": "b", "private": false}]')
        following = f'<{url}&page=2>; rel="next"'
        body = b'[{"name": "a", "private": true}]'
        return http.Response(200, {"etag": tag, "link": following}, body)

    monkeypatch.setattr(github, "_KEPT", {})
    monkeypatch.setattr(http, "fetch", fetch)
    return requests


def test_an_unchanged_answer_is_read_from_what_was_kept(
    sent: list[tuple[str, dict[str, str]]],
) -> None:
    """The second time sends the ETag; a 304 gives the same answer."""
    first = github.owned_repos("token")
    assert [(r.name, r.private) for r in first] == [("a", True), ("b", False)]
    assert "If-None-Match" not in sent[0][1]
    assert sent[0][1]["Authorization"] == "Bearer token"
    again = github.owned_repos("token")
    assert again == first
    assert sent[2][1]["If-None-Match"] == 'W/"abc"'
    # the 304 of the first page keeps its link to the second
    assert len(sent) == 4


def test_a_refusal_says_what_github_said(monkeypatch: pytest.MonkeyPatch) -> None:
    """A 404 is an OSError with GitHub's message."""

    def fetch(
        url: str, *, headers: Mapping[str, str] | None = None, timeout: float = 30.0
    ) -> http.Response:
        del url, headers, timeout
        raise http.HttpError("Not Found", 404, b'{"message": "Not Found"}')

    monkeypatch.setattr(http, "fetch", fetch)
    with pytest.raises(OSError, match="GitHub: 404 Not Found"):
        github.user("token")
