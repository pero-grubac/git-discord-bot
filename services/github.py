import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime

import requests

from config import GITHUB_API

log = logging.getLogger(__name__)


class GitHubError(Exception):
    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class Commit:
    repo: str
    title: str
    at: datetime  # UTC; core.reports turns it into a local day


@dataclass
class IssueStats:
    opened: int = 0
    closed: int = 0
    opened_by_repo: dict[str, list[str]] = field(default_factory=dict)
    closed_by_repo: dict[str, list[str]] = field(default_factory=dict)


def _iso(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _group_by_repo(items: list[dict]) -> dict[str, list[str]]:
    grouped: dict[str, list[str]] = {}
    for item in items:
        repo = item["repository_url"].rsplit("/", 1)[-1]
        grouped.setdefault(repo, []).append(item["title"])
    return grouped


class GitHubClient:
    """Thin, synchronous GitHub REST client. Call it from a thread, never from the event loop."""

    def __init__(
            self,
            token: str,
            username: str,
            api: str = GITHUB_API,
            session: requests.Session | None = None,
            timeout: float = 10,
            max_workers: int = 8,
    ):
        self.username = username
        self.api = api
        self.timeout = timeout
        self.max_workers = max_workers
        self.session = session or requests.Session()
        self.session.headers.update({
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        })

    def _request(self, method: str, url: str, ok: tuple[int, ...] = (), **kwargs) -> requests.Response:
        if not url.startswith("http"):
            url = f"{self.api}{url}"
        try:
            response = self.session.request(method, url, timeout=self.timeout, **kwargs)
        except requests.RequestException as e:
            raise GitHubError(f"GitHub is not reachable ({e.__class__.__name__})") from e

        if response.status_code >= 400 and response.status_code not in ok:
            try:
                message = response.json().get("message", response.reason)
            except ValueError:
                message = response.reason
            raise GitHubError(f"GitHub returned {response.status_code}: {message}", response.status_code)
        return response

    def _paginate(self, url: str, params: dict | None = None, ok: tuple[int, ...] = ()) -> list[dict]:
        items: list[dict] = []
        params = {"per_page": 100, **(params or {})}
        while url:
            response = self._request("GET", url, ok=ok, params=params)
            if response.status_code in ok:
                return items
            items.extend(response.json())
            url = response.links.get("next", {}).get("url")
            params = None  # the "next" link already carries the query string
        return items

    # Repositories

    def get_repo(self, name: str) -> dict | None:
        response = self._request("GET", f"/repos/{self.username}/{name}", ok=(404,))
        return None if response.status_code == 404 else response.json()

    def list_owned_repos(self) -> list[dict]:
        return self._paginate("/user/repos", {"affiliation": "owner", "sort": "pushed"})

    # Issues

    def create_issue(self, repo: str, title: str, labels: list[str], body: str | None = None) -> dict:
        payload = {"title": title, "labels": labels, "assignees": [self.username]}
        if body:
            payload["body"] = body
        return self._request("POST", f"/repos/{self.username}/{repo}/issues", json=payload).json()

    def close_issue(self, repo: str, number: int) -> dict:
        return self._request(
            "PATCH", f"/repos/{self.username}/{repo}/issues/{number}", json={"state": "closed"}
        ).json()

    def _search_issues(self, qualifier: str, since: datetime, until: datetime) -> dict:
        query = f"author:{self.username} type:issue {qualifier}:{_iso(since)}..{_iso(until)}"
        return self._request("GET", "/search/issues", params={"q": query, "per_page": 100}).json()

    def issue_stats(self, since: datetime, until: datetime) -> IssueStats:
        opened = self._search_issues("created", since, until)
        closed = self._search_issues("closed", since, until)
        return IssueStats(
            opened=opened.get("total_count", 0),
            closed=closed.get("total_count", 0),
            opened_by_repo=_group_by_repo(opened.get("items", [])),
            closed_by_repo=_group_by_repo(closed.get("items", [])),
        )

    # Commits

    def list_commits(self, repo: str, since: datetime, until: datetime | None = None) -> list[Commit]:
        params = {"author": self.username, "since": _iso(since)}
        if until:
            params["until"] = _iso(until)
        try:
            # 409 = empty repository, 404 = repository gone since it was listed
            raw = self._paginate(f"/repos/{self.username}/{repo}/commits", params, ok=(404, 409))
        except GitHubError as e:
            if e.status != 403:
                raise
            # One repository the token cannot read must not sink a whole report
            log.warning("Commits of %s skipped: %s. Does the token have Contents: Read?", repo, e)
            return []
        return [
            Commit(
                repo=repo,
                title=c["commit"]["message"].split("\n", 1)[0],
                at=datetime.fromisoformat(c["commit"]["author"]["date"].replace("Z", "+00:00")),
            )
            for c in raw
        ]

    def commits_by_repo(self, since: datetime, until: datetime | None = None) -> dict[str, list[Commit]]:
        """Commits by the user in every owned repository, fetched in parallel.

        Repositories whose last push is older than `since` cannot hold commits in the
        range, so they are skipped without a request.
        """
        repos = [
            r["name"] for r in self.list_owned_repos()
            if not r.get("pushed_at") or r["pushed_at"] >= _iso(since)
        ]
        with ThreadPoolExecutor(max_workers=self.max_workers) as pool:
            results = pool.map(lambda name: (name, self.list_commits(name, since, until)), repos)
            return {name: commits for name, commits in results if commits}
