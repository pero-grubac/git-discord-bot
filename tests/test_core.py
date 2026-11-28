from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

from core.access import is_allowed
from core.echo import EchoFilter
from core.labels import detect_labels, resolve_labels
from core.paging import paginate
from core.periods import previous_month, resolve_period, start_of_month
from core.reports import build_report, commit_days, most_active_repo
from core.streaks import calculate_streak
from services.github import Commit, IssueStats

TODAY = date(2026, 10, 23)


def days(*offsets: int) -> set[date]:
    return {TODAY - timedelta(days=o) for o in offsets}


# Labels

@pytest.mark.parametrize("title, expected", [
    ("App crash on start", ["bug"]),
    ("Dodati dark mode", ["enhancement"]),
    ("Update README", ["documentation"]),
    ("Login NE RADI", ["bug"]),
    ("Fix docs typo", ["bug", "documentation"]),
    ("Refactor", []),
])
def test_detect_labels(title, expected):
    assert detect_labels(title) == expected


def test_chosen_label_is_added_once():
    assert resolve_labels("Fix crash", "bug") == ["bug"]
    assert resolve_labels("Fix crash", "documentation") == ["bug", "documentation"]
    assert resolve_labels("Refactor", None) == []


# Periods

NOW = datetime(2026, 10, 23, 15, 30, 45, 123, tzinfo=UTC)


def test_week_is_the_last_seven_days():
    p = resolve_period("week", NOW)
    assert (p.since, p.until) == (NOW - timedelta(days=7), NOW)


def test_month_starts_at_midnight_on_the_first():
    p = resolve_period("month", NOW)
    assert p.since == datetime(2026, 10, 1, tzinfo=UTC)
    assert p.label == "October 2026"


@pytest.mark.parametrize("now, since, until", [
    (NOW, datetime(2026, 9, 1, tzinfo=UTC), datetime(2026, 10, 1, tzinfo=UTC)),
    (datetime(2026, 1, 1, 9, tzinfo=UTC), datetime(2025, 12, 1, tzinfo=UTC), datetime(2026, 1, 1, tzinfo=UTC)),
    (datetime(2024, 3, 1, 9, tzinfo=UTC), datetime(2024, 2, 1, tzinfo=UTC), datetime(2024, 3, 1, tzinfo=UTC)),
])
def test_previous_month_handles_year_and_leap_boundaries(now, since, until):
    p = previous_month(now)
    assert (p.since, p.until) == (since, until)
    assert resolve_period("last_month", now) == p


def test_start_of_month_drops_microseconds():
    assert start_of_month(NOW).microsecond == 0


def test_unknown_period_is_rejected():
    with pytest.raises(ValueError):
        resolve_period("year", NOW)


# Streaks

@pytest.mark.parametrize("commits, current, longest", [
    (set(), 0, 0),
    (days(0), 1, 1),
    (days(0, 1, 2), 3, 3),
    (days(1, 2), 2, 2),             # nothing today yet: the streak still counts until midnight
    (days(2, 3), 0, 2),             # missed yesterday: streak is broken
    (days(0, 5, 6, 7, 8), 1, 4),
    (days(*range(10)), 10, 10),
])
def test_streak(commits, current, longest):
    s = calculate_streak(commits, TODAY)
    assert (s.current, s.longest) == (current, longest)


def test_longest_streak_ignores_days_outside_the_window():
    s = calculate_streak(days(100, 101, 102, 103), TODAY, window=90)
    assert s.longest == 0


# Reports

def commit(repo, title, day=TODAY):
    return Commit(repo=repo, title=title, at=datetime.combine(day, time(12), UTC))


def test_report_merges_commits_and_issues_busiest_first():
    commits = {"api": [commit("api", "a")], "web": [commit("web", "b"), commit("web", "c")]}
    issues = IssueStats(opened=1, closed=1, opened_by_repo={"docs": ["Write docs"]}, closed_by_repo={"api": ["Bug"]})

    r = build_report(commits, issues, "Last 7 days")

    assert [repo.name for repo in r.repos] == ["api", "web", "docs"]
    assert r.repos[0].commits == ["a"] and r.repos[0].closed == ["Bug"]
    assert (r.total_commits, r.total_opened, r.total_closed) == (3, 1, 1)
    assert not r.is_empty


def test_empty_report():
    assert build_report({}, IssueStats(), "x").is_empty


def test_commit_days_are_unique_across_repos():
    commits = {"a": [commit("a", "1"), commit("a", "2")], "b": [commit("b", "3", TODAY - timedelta(days=1))]}
    assert commit_days(commits, UTC) == days(0, 1)


def test_most_active_repo():
    commits = {"b": [commit("b", "1")] * 2, "a": [commit("a", "1")] * 2, "c": [commit("c", "1")]}
    assert most_active_repo(commits) == ("a", 2)
    assert most_active_repo({}) is None


def test_commit_days_follow_the_local_calendar():
    # 23:30 UTC on the 22nd is already 01:30 on the 23rd in Sarajevo (summer time)
    late = {"api": [Commit("api", "late", datetime(2026, 10, 22, 23, 30, tzinfo=UTC))]}
    assert commit_days(late, UTC) == {date(2026, 10, 22)}
    assert commit_days(late, ZoneInfo("Europe/Sarajevo")) == {date(2026, 10, 23)}


# Access

@pytest.mark.parametrize("user, owners, guild_owner, allowed", [
    (1, frozenset(), 1, True),          # no owners configured: the server owner
    (2, frozenset(), 1, False),
    (2, frozenset(), None, False),      # no server (DM): nobody
    (2, frozenset({2, 3}), 1, True),    # configured owners
    (1, frozenset({2, 3}), 1, False),   # ...replace the server owner
])
def test_is_allowed(user, owners, guild_owner, allowed):
    assert is_allowed(user, owners, guild_owner) is allowed


# Echo filter

def test_echo_is_consumed_once():
    echoes = EchoFilter()
    echoes.expect(("closed", "api", 1))
    assert echoes.consume(("closed", "api", 1)) is True
    assert echoes.consume(("closed", "api", 1)) is False


def test_forgotten_echo_is_not_consumed():
    echoes = EchoFilter()
    echoes.expect("x")
    echoes.forget("x")
    assert not echoes.consume("x")
    echoes.forget("never-there")  # no error


def test_echoes_expire():
    now = [0.0]
    echoes = EchoFilter(ttl=60, clock=lambda: now[0])
    echoes.expect("old")
    now[0] = 30
    echoes.expect("new")
    now[0] = 61
    assert len(echoes) == 1
    assert not echoes.consume("old")
    assert echoes.consume("new")


# Paging

@pytest.mark.parametrize("number, items, page", [
    (0, [1, 2, 3, 4], 0),
    (2, [9, 10], 2),
    (7, [9, 10], 2),      # past the end: last page
    (-1, [1, 2, 3, 4], 0),
])
def test_paginate(number, items, page):
    p = paginate(list(range(1, 11)), number, 4)
    assert (p.items, p.number, p.count) == (items, page, 3)


def test_empty_list_has_one_page():
    p = paginate([], 0, 10)
    assert (p.items, p.count, p.label, p.has_previous, p.has_next) == ([], 1, "1/1", False, False)


def test_page_neighbours():
    p = paginate(list(range(30)), 1, 10)
    assert (p.has_previous, p.has_next, p.label) == (True, True, "2/3")
