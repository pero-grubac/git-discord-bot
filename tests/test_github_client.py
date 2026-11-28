import json
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest
import requests
import responses
from responses import matchers

from services.github import GitHubClient, GitHubError

API = "https://api.github.com"
SINCE = datetime(2026, 10, 1, tzinfo=UTC)
UNTIL = datetime(2026, 10, 23, tzinfo=UTC)


@pytest.fixture
def gh():
    return GitHubClient("tok", "octo", max_workers=2)


def commit_json(message, day="2026-10-05"):
    return {"commit": {"message": message, "author": {"date": f"{day}T10:00:00Z"}}}


@responses.activate
def test_every_request_is_authenticated(gh):
    responses.get(f"{API}/repos/octo/api", json={"name": "api"},
                  match=[matchers.header_matcher({"Authorization": "Bearer tok"})])
    assert gh.get_repo("api") == {"name": "api"}


@responses.activate
def test_missing_repo_is_none(gh):
    responses.get(f"{API}/repos/octo/nope", status=404, json={"message": "Not Found"})
    assert gh.get_repo("nope") is None


@responses.activate
def test_errors_carry_githubs_message(gh):
    responses.get(f"{API}/repos/octo/api", status=401, json={"message": "Bad credentials"})
    with pytest.raises(GitHubError, match="401: Bad credentials") as e:
        gh.get_repo("api")
    assert e.value.status == 401


@responses.activate
def test_network_failure_becomes_github_error(gh):
    responses.get(f"{API}/repos/octo/api", body=requests.ConnectionError("down"))
    with pytest.raises(GitHubError, match="not reachable"):
        gh.get_repo("api")


@responses.activate
def test_owned_repos_follow_pagination(gh):
    page2 = f"{API}/user/repos?page=2"
    responses.get(f"{API}/user/repos", json=[{"name": "a"}], headers={"Link": f'<{page2}>; rel="next"'},
                  match=[matchers.query_param_matcher({"per_page": "100", "affiliation": "owner", "sort": "pushed"})])
    responses.get(page2, json=[{"name": "b"}])
    assert [r["name"] for r in gh.list_owned_repos()] == ["a", "b"]


@responses.activate
def test_error_page_does_not_loop_forever(gh):
    # Regression: an error dict used to be "truthy", so /sync-repos paged forever
    responses.get(f"{API}/user/repos", status=403, json={"message": "rate limit"})
    with pytest.raises(GitHubError, match="rate limit"):
        gh.list_owned_repos()
    assert len(responses.calls) == 1


@responses.activate
def test_create_issue_assigns_the_user(gh):
    responses.post(f"{API}/repos/octo/api/issues", json={"number": 7, "html_url": "u"})
    gh.create_issue("api", "Crash", ["bug"], "body")
    assert json.loads(responses.calls[0].request.body) == {
        "title": "Crash", "labels": ["bug"], "assignees": ["octo"], "body": "body"}


@responses.activate
def test_create_issue_without_body(gh):
    responses.post(f"{API}/repos/octo/api/issues", json={"number": 7})
    gh.create_issue("api", "Crash", [])
    assert "body" not in json.loads(responses.calls[0].request.body)


@responses.activate
def test_close_issue_fails_loudly(gh):
    # Regression: the result of the PATCH used to be ignored
    responses.patch(f"{API}/repos/octo/api/issues/3", status=403, json={"message": "Forbidden"})
    with pytest.raises(GitHubError):
        gh.close_issue("api", 3)


@responses.activate
def test_list_commits_keeps_first_line_and_day(gh):
    responses.get(f"{API}/repos/octo/api/commits", json=[commit_json("Fix bug\n\nlong text", "2026-10-05")])
    [c] = gh.list_commits("api", SINCE, UNTIL)
    assert (c.repo, c.title, c.at) == ("api", "Fix bug", datetime(2026, 10, 5, 10, tzinfo=UTC))
    assert "until=2026-10-23T00%3A00%3A00Z" in responses.calls[0].request.url


@pytest.mark.parametrize("status", [404, 409])
@responses.activate
def test_empty_or_missing_repo_has_no_commits(gh, status):
    responses.get(f"{API}/repos/octo/api/commits", status=status, json={"message": "x"})
    assert gh.list_commits("api", SINCE) == []


@responses.activate
def test_repo_the_token_cannot_read_is_skipped_and_logged(gh, caplog):
    responses.get(f"{API}/repos/octo/secret/commits", status=403,
                  json={"message": "Resource not accessible by personal access token"})
    assert gh.list_commits("secret", SINCE) == []
    assert "Commits of secret skipped" in caplog.text
    assert "Contents: Read" in caplog.text


@responses.activate
def test_other_commit_errors_still_raise(gh):
    responses.get(f"{API}/repos/octo/api/commits", status=401, json={"message": "Bad credentials"})
    with pytest.raises(GitHubError, match="401"):
        gh.list_commits("api", SINCE)


@responses.activate
def test_commits_by_repo_skips_repos_without_recent_pushes(gh):
    responses.get(f"{API}/user/repos", json=[
        {"name": "active", "pushed_at": "2026-10-10T00:00:00Z"},
        {"name": "quiet", "pushed_at": "2026-10-11T00:00:00Z"},
        {"name": "old", "pushed_at": "2025-01-01T00:00:00Z"},
    ])
    responses.get(f"{API}/repos/octo/active/commits", json=[commit_json("a"), commit_json("b")])
    responses.get(f"{API}/repos/octo/quiet/commits", json=[])

    result = gh.commits_by_repo(SINCE)

    assert list(result) == ["active"]
    assert len(result["active"]) == 2
    assert not any("/old/" in c.request.url for c in responses.calls)


@responses.activate
def test_issue_stats_groups_by_repository(gh):
    responses.get(f"{API}/search/issues", match=[matchers.query_param_matcher(
        {"q": "author:octo type:issue created:2026-10-01T00:00:00Z..2026-10-23T00:00:00Z", "per_page": "100"})],
        json={"total_count": 2, "items": [
            {"repository_url": f"{API}/repos/octo/api", "title": "One"},
            {"repository_url": f"{API}/repos/octo/api", "title": "Two"},
        ]})
    responses.get(f"{API}/search/issues", json={"total_count": 0, "items": []})

    stats = gh.issue_stats(SINCE, UNTIL)

    assert (stats.opened, stats.closed) == (2, 0)
    assert stats.opened_by_repo == {"api": ["One", "Two"]}


@responses.activate
def test_local_times_are_sent_as_utc(gh):
    responses.get(f"{API}/repos/octo/api/commits", json=[])
    midnight_in_sarajevo = datetime(2026, 10, 1, tzinfo=ZoneInfo("Europe/Sarajevo"))
    gh.list_commits("api", midnight_in_sarajevo)
    assert "since=2026-09-30T22%3A00%3A00Z" in responses.calls[0].request.url
