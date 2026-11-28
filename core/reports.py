from dataclasses import dataclass, field
from datetime import date, tzinfo

from services.github import Commit, IssueStats


@dataclass
class RepoSummary:
    name: str
    commits: list[str] = field(default_factory=list)
    opened: list[str] = field(default_factory=list)
    closed: list[str] = field(default_factory=list)


@dataclass
class ActivityReport:
    label: str
    repos: list[RepoSummary]
    total_commits: int
    total_opened: int
    total_closed: int

    @property
    def is_empty(self) -> bool:
        return not (self.total_commits or self.total_opened or self.total_closed)


def build_report(commits: dict[str, list[Commit]], issues: IssueStats, label: str) -> ActivityReport:
    names = sorted(set(commits) | set(issues.opened_by_repo) | set(issues.closed_by_repo))
    repos = [
        RepoSummary(
            name=name,
            commits=[c.title for c in commits.get(name, [])],
            opened=issues.opened_by_repo.get(name, []),
            closed=issues.closed_by_repo.get(name, []),
        )
        for name in names
    ]
    # Busiest repositories first, so truncation in Discord drops the quiet ones
    repos.sort(key=lambda r: -(len(r.commits) + len(r.opened) + len(r.closed)))
    return ActivityReport(
        label=label,
        repos=repos,
        total_commits=sum(len(c) for c in commits.values()),
        total_opened=issues.opened,
        total_closed=issues.closed,
    )


def commit_days(commits: dict[str, list[Commit]], tz: tzinfo) -> set[date]:
    """Days with a commit, in the bot's time zone: a commit at 00:30 local time counts for that day."""
    return {c.at.astimezone(tz).date() for repo_commits in commits.values() for c in repo_commits}


def most_active_repo(commits: dict[str, list[Commit]]) -> tuple[str, int] | None:
    """Repository with the most commits; ties go to the alphabetically first name."""
    ranked = sorted(((name, len(c)) for name, c in commits.items() if c), key=lambda x: (-x[1], x[0]))
    return ranked[0] if ranked else None
