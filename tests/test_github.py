import pytest
import requests

from backend.github_service import GitHubClient, GitHubError, parse_repo_url
from tests.conftest import FakeResponse, FakeSession, raw_issue

NEXT = "https://api.github.com/repositories/1/issues?after=abc"


def client(*responses):
    return GitHubClient(token="", session=FakeSession(*responses), sleep=lambda s: None)


@pytest.mark.parametrize("value", ["https://github.com/owner/repo", "github.com/owner/repo.git", "owner/repo",
                                   "https://github.com/owner/repo/issues", " https://www.github.com/owner/repo/ "])
def test_valid_urls(value):
    assert parse_repo_url(value) == ("owner", "repo")


@pytest.mark.parametrize("value", ["", "owner", "https://evil.com/owner/repo", "https://github.com.evil.com/a/b",
                                   "https://github.com@evil.com/a/b", "owner/..", "o w/repo", "a/b/c", None, 5])
def test_invalid_urls(value):
    with pytest.raises(GitHubError) as error:
        parse_repo_url(value)
    assert error.value.status == 400


def test_parsing_pagination_and_pull_request_exclusion():
    c = client(FakeResponse([raw_issue(3), raw_issue(2, pull_request={})], next_url=NEXT),
               FakeResponse([raw_issue(1)]))
    issues, warning = c.fetch_issues("o/r", 100)
    assert [i["number"] for i in issues] == [3, 1] and warning is None
    assert issues[0]["body"] == "" and issues[0]["labels"] == ["bug"]
    assert issues[0]["html_url"] == "https://github.com/o/r/issues/3"
    assert c.session.calls[1][0] == NEXT


def test_empty_repository():
    assert client(FakeResponse([])).fetch_issues("o/r") == ([], None)


def test_retry_after_timeout_and_server_error():
    c = client(requests.Timeout(), FakeResponse(status=502), FakeResponse([raw_issue(1)]))
    assert len(c.fetch_issues("o/r")[0]) == 1


def test_network_failure():
    with pytest.raises(GitHubError) as error:
        client(*[requests.ConnectionError()] * 3).get("/x")
    assert error.value.code == "network"


@pytest.mark.parametrize("response,code", [
    (FakeResponse(status=404), "not_found"), (FakeResponse(status=401), "bad_token"),
    (FakeResponse(status=403, headers={"X-RateLimit-Remaining": "0"}), "rate_limit"),
    (FakeResponse(status=429), "rate_limit"), (FakeResponse(status=410), "issues_disabled")])
def test_error_messages(response, code):
    with pytest.raises(GitHubError) as error:
        client(response).get("/x")
    assert error.value.code == code


def test_partial_results_kept_on_rate_limit():
    c = client(FakeResponse([raw_issue(1)], next_url=NEXT), FakeResponse(status=429))
    issues, warning = c.fetch_issues("o/r", 100)
    assert len(issues) == 1 and "Partial" in warning


def test_never_leaves_api_github_com():
    with pytest.raises(GitHubError):
        client(FakeResponse(status=301, headers={"Location": "https://evil.com/x"})).get("/x")


def test_token_is_sent_only_as_header():
    c = GitHubClient(token="secret", session=FakeSession(FakeResponse([])))
    c.get("/x")
    assert c.session.calls[0][1]["headers"]["Authorization"] == "Bearer secret"
    assert "secret" not in c.session.calls[0][0]
