from datetime import UTC, datetime, timedelta

import pytest
from postgrest.exceptions import APIError

from services.storage import Storage


def test_repos_are_sorted_and_cached(db):
    clock = iter([0, 10, 100, 100]).__next__
    storage = Storage(db, cache_seconds=60, clock=clock)
    db.tables["repos"] += [{"name": "web", "private": False}, {"name": "api", "private": True}]

    assert storage.repo_names() == ["api", "web"]
    db.tables["repos"].append({"name": "cli", "private": False})
    assert storage.repo_names() == ["api", "web"]          # 10 s later: cached
    assert storage.repo_names() == ["api", "cli", "web"]   # 100 s later: refreshed


def test_adding_repos_clears_the_cache(storage):
    assert storage.repo_names() == []
    storage.add_repos([{"name": "api", "private": True, "stargazers_count": 3}])
    assert storage.repo_names() == ["api"]
    assert storage.list_repos() == [{"name": "api", "private": True}]


def test_ping_reads_at_most_one_row(storage, db):
    queries = []
    table = db.table
    db.table = lambda name: queries.append(table(name)) or queries[-1]
    storage.ping()
    assert [(q.table, q.max_rows) for q in queries] == [("repos", 1)]


def test_adding_nothing_is_a_no_op(storage, db):
    storage.add_repos([])
    assert db.tables["repos"] == []


def test_issue_lifecycle(storage):
    storage.save_issue("api", 7, "Crash", ["bug"], 1)
    storage.save_issue("web", 8, "Docs", [], 2)

    assert [i["github_issue_number"] for i in storage.open_issues()] == [7, 8]
    assert [i["github_issue_number"] for i in storage.open_issues("web")] == [8]
    assert storage.find_open_issue("api", 7)["title"] == "Crash"

    storage.set_issue_status("api", 7, "closed")
    assert storage.find_open_issue("api", 7) is None
    assert [i["github_issue_number"] for i in storage.open_issues()] == [8]

    storage.set_issue_status("api", 7, "open")
    assert storage.find_open_issue("api", 7) is not None


def test_same_number_in_another_repo_is_not_touched(storage):
    storage.save_issue("api", 7, "A", [], 1)
    storage.save_issue("web", 7, "B", [], 2)
    storage.set_issue_status("api", 7, "closed")
    assert storage.find_open_issue("web", 7)["title"] == "B"


def test_issues_since(db):
    now = datetime(2026, 10, 23, 12, tzinfo=UTC)
    storage = Storage(db)
    db.now = lambda: now - timedelta(days=1)
    storage.save_issue("api", 1, "Yesterday", [], 1)
    db.now = lambda: now
    storage.save_issue("api", 2, "Today", [], 2)

    midnight = now.replace(hour=0)
    assert [i["title"] for i in storage.issues_since(midnight)] == ["Today"]


def test_save_issue_keeps_one_row_whoever_comes_first(storage, db):
    # The "opened" webhook can beat /add to the database
    storage.save_issue("api", 7, "Crash", ["bug"])
    storage.save_issue("api", 7, "Crash", ["bug", "enhancement"], 555)
    [row] = db.tables["issues"]
    assert (row["discord_msg_id"], row["labels"]) == ("555", ["bug", "enhancement"])


def test_late_webhook_does_not_erase_the_interaction_id(storage, db):
    storage.save_issue("api", 7, "Crash", ["bug"], 555)
    storage.save_issue("api", 7, "Crash", ["bug"])
    assert db.tables["issues"][0]["discord_msg_id"] == "555"


def test_stale_issues_are_open_and_old(db):
    now = datetime(2026, 10, 26, 9, tzinfo=UTC)
    storage = Storage(db)
    db.now = lambda: now - timedelta(days=20)
    storage.save_issue("api", 1, "Old", [])
    storage.save_issue("api", 2, "Old, closed", [])
    storage.set_issue_status("api", 2, "closed")
    db.now = lambda: now - timedelta(days=2)
    storage.save_issue("api", 3, "New", [])

    assert [i["title"] for i in storage.stale_issues(now - timedelta(days=14))] == ["Old"]


def test_save_issue_works_before_the_migration(storage, db, monkeypatch, caplog):
    # Without the unique constraint Postgres refuses ON CONFLICT; saving must still work
    from tests.fakes import FakeQuery

    def refuse(self, rows, on_conflict):
        raise APIError({"code": "42P10", "message": "no unique or exclusion constraint"})

    monkeypatch.setattr(FakeQuery, "upsert", refuse)
    storage.save_issue("api", 7, "Crash", ["bug"])
    storage.save_issue("api", 7, "Crash", ["bug"], 555)

    [row] = db.tables["issues"]
    assert row["discord_msg_id"] == "555"
    assert "run the migration" in caplog.text


def test_other_database_errors_are_not_hidden(storage, monkeypatch):
    from tests.fakes import FakeQuery

    def refuse(self, rows, on_conflict):
        raise APIError({"code": "23503", "message": "violates foreign key constraint"})

    monkeypatch.setattr(FakeQuery, "upsert", refuse)
    with pytest.raises(APIError):
        storage.save_issue("ghost", 1, "T", [])
