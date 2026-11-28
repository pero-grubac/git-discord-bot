import logging
import time
from datetime import UTC, datetime

log = logging.getLogger(__name__)

# Postgres: ON CONFLICT names columns without a unique constraint (the migration was not run yet)
NO_UNIQUE_CONSTRAINT = "42P10"


class Storage:
    """Supabase tables `repos` and `issues`. Synchronous: call it from a thread."""

    def __init__(self, client, cache_seconds: float = 60, clock=time.monotonic):
        self.client = client
        self.cache_seconds = cache_seconds
        self.clock = clock
        self._repo_names: list[str] | None = None
        self._repo_names_at = 0.0

    def ping(self) -> None:
        """Smallest possible query: Supabase pauses a free project after 7 days without one."""
        self.client.table("repos").select("name").limit(1).execute()

    # Repositories

    def list_repos(self) -> list[dict]:
        return self.client.table("repos").select("name, private").order("name").execute().data

    def repo_names(self) -> list[str]:
        """Cached, because autocomplete asks on every keystroke."""
        if self._repo_names is None or self.clock() - self._repo_names_at > self.cache_seconds:
            self._repo_names = [r["name"] for r in self.list_repos()]
            self._repo_names_at = self.clock()
        return self._repo_names

    def repo_exists(self, name: str) -> bool:
        return bool(self.client.table("repos").select("name").eq("name", name).execute().data)

    def add_repos(self, repos: list[dict]) -> None:
        if repos:
            rows = [{"name": r["name"], "private": bool(r.get("private"))} for r in repos]
            self.client.table("repos").insert(rows).execute()
            self._repo_names = None

    # Issues

    def save_issue(
            self, repo: str, number: int, title: str, labels: list[str], interaction_id: int | None = None
    ) -> None:
        """Insert or update by (repository, number).

        /add and the "opened" webhook both save the same issue, in either order; the upsert
        keeps one row, and the Discord interaction id survives whichever comes second.
        """
        row = {"repo_name": repo, "github_issue_number": number, "title": title, "labels": labels}
        if interaction_id is not None:
            row["discord_msg_id"] = str(interaction_id)
        try:
            self.client.table("issues").upsert(row, on_conflict="repo_name,github_issue_number").execute()
        except Exception as e:
            if getattr(e, "code", None) != NO_UNIQUE_CONSTRAINT:
                raise
            log.warning("issues has no unique (repo_name, github_issue_number); run the migration in the README")
            self._save_issue_without_upsert(row)

    def _save_issue_without_upsert(self, row: dict) -> None:
        existing = (
            self.client.table("issues").select("id")
            .eq("repo_name", row["repo_name"]).eq("github_issue_number", row["github_issue_number"])
            .execute().data
        )
        if existing:
            self.client.table("issues").update(row).eq("id", existing[0]["id"]).execute()
        else:
            self.client.table("issues").insert(row).execute()

    def open_issues(self, repo: str | None = None) -> list[dict]:
        query = self.client.table("issues").select("*").eq("status", "open")
        if repo:
            query = query.eq("repo_name", repo)
        return query.order("created_at").execute().data

    def find_open_issue(self, repo: str, number: int) -> dict | None:
        rows = (
            self.client.table("issues").select("*")
            .eq("repo_name", repo).eq("github_issue_number", number).eq("status", "open")
            .execute().data
        )
        return rows[0] if rows else None

    def set_issue_status(self, repo: str, number: int, status: str) -> None:
        (
            self.client.table("issues").update({"status": status})
            .eq("repo_name", repo).eq("github_issue_number", number)
            .execute()
        )

    def issues_since(self, moment: datetime) -> list[dict]:
        return (
            self.client.table("issues").select("*")
            .gte("created_at", moment.astimezone(UTC).isoformat()).order("created_at")
            .execute().data
        )

    def stale_issues(self, created_before: datetime) -> list[dict]:
        return (
            self.client.table("issues").select("*")
            .eq("status", "open").lt("created_at", created_before.astimezone(UTC).isoformat())
            .order("created_at")
            .execute().data
        )
