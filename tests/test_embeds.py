from datetime import UTC, datetime

import pytest

from core.reports import ActivityReport, RepoSummary
from core.streaks import Streak
from ui import embeds


def test_clip():
    assert embeds.clip("short", 10) == "short"
    assert embeds.clip("a" * 20, 10) == "a" * 9 + "…"


def test_join_lines_never_cuts_a_line_and_counts_the_rest():
    lines = [f"line {i:03}" for i in range(500)]
    text = embeds.join_lines(lines, 200)
    assert len(text) <= 200
    assert text.splitlines()[-1].startswith("… ")
    kept = len(text.splitlines()) - 1
    assert text.splitlines()[-1] == f"… {500 - kept} more"


def test_join_lines_keeps_everything_that_fits():
    assert embeds.join_lines(["a", "b"]) == "a\nb"
    assert embeds.join_lines([]) == "—"


@pytest.mark.parametrize("count, text", [(0, "0 days"), (1, "1 day"), (2, "2 days")])
def test_plural(count, text):
    assert embeds.plural(count, "day") == text


def test_plural_with_irregular_form():
    assert embeds.plural(3, "repository", "repositories") == "3 repositories"


def test_issue_created_card():
    e = embeds.issue_created({"number": 5, "title": "Crash", "html_url": "https://x/5", "body": "Steps"},
                             "api", ["bug"])
    assert e.title == "#5 Crash"
    assert e.url == "https://x/5"
    assert e.colour == embeds.GREEN
    assert {f.name: f.value for f in e.fields} == {"Repository": "`api`", "Labels": "`🐞 bug`"}


async def test_link_button():  # a View needs a running event loop
    [button] = embeds.link_button("https://x").children
    assert button.url == "https://x"


def test_issue_list_groups_by_repository():
    issues = [
        {"repo_name": "web", "github_issue_number": 2, "title": "B", "labels": [], "status": "open"},
        {"repo_name": "api", "github_issue_number": 1, "title": "A", "labels": ["bug"], "status": "closed"},
    ]
    e = embeds.issue_list("Open", issues, show_status=True)
    assert [f.name for f in e.fields] == ["📁 api · 1", "📁 web · 1"]
    assert e.fields[0].value == "✅ `#1` A 🐞"
    assert e.footer.text == "2 issues"


def test_issue_list_stays_within_discord_limits():
    issues = [
        {"repo_name": f"repo-{r:02}", "github_issue_number": n, "title": "x" * 80, "labels": [], "status": "open"}
        for r in range(30) for n in range(30)
    ]
    e = embeds.issue_list("Open", issues)
    assert len(e.fields) == 25
    assert all(len(f.value) <= 1024 for f in e.fields)
    assert "5 more repositories" in e.footer.text


def test_repo_list_splits_public_and_private():
    e = embeds.repo_list([{"name": "a", "private": False}, {"name": "b", "private": True}])
    assert [f.name for f in e.fields] == ["🌐 Public · 1", "🔒 Private · 1"]


def test_repos_synced():
    assert "Already" in embeds.repos_synced([]).title
    e = embeds.repos_synced([{"name": "b", "private": True}, {"name": "a", "private": False}])
    assert e.title == "Added 2 repositories"
    assert e.description == "🌐 `a`\n🔒 `b`"


def test_repo_info_uses_a_discord_timestamp():
    e = embeds.repo_info({"name": "api", "html_url": "u", "pushed_at": "2026-10-01T00:00:00Z",
                          "language": None, "private": True})
    fields = {f.name: f.value for f in e.fields}
    assert fields["Last push"] == "<t:1790812800:R>"
    assert fields["Language"] == "—"
    assert fields["Visibility"] == "🔒 Private"
    assert e.description == "*No description*"


def test_empty_report_is_a_notice():
    e = embeds.report(ActivityReport("Last 7 days", [], 0, 0, 0))
    assert "No activity" in e.description


def test_report_card():
    rep = ActivityReport("Last 7 days", [RepoSummary("api", ["Fix"], ["New"], [])], 1, 1, 0)
    e = embeds.report(rep)
    assert [f.name for f in e.fields][:3] == ["Commits", "Issues opened", "Issues closed"]
    assert e.fields[3].name == "📁 api"
    assert e.fields[3].value == "🔨 1 · 🟢 1\n• Fix\n🟢 New"


def test_huge_report_is_split_into_pages_that_fit():
    repos = [RepoSummary(f"repo-{i:02}", [f"commit {n} " + "x" * 80 for n in range(50)]) for i in range(60)]
    rep = ActivityReport("Busy", repos, 3000, 0, 0)

    assert embeds.report_page_count(rep) == 10
    for page in range(10):
        e = embeds.report(rep, page=page)
        assert len(e) <= 6000
        assert len(e.fields) == 3 + 6
        assert e.footer.text == f"Page {page + 1}/10 · 60 repositories"
    assert embeds.report(rep, page=1).fields[3].name == "📁 repo-06"


def test_short_report_has_no_page_footer():
    rep = ActivityReport("Quiet", [RepoSummary("api", ["Fix"])], 1, 0, 0)
    assert embeds.report(rep).footer.text is None


@pytest.mark.parametrize("value, total, bar", [
    (0, 0, "▱" * 10), (5, 10, "▰" * 5 + "▱" * 5), (12, 10, "▰" * 10), (1, 3, "▰" * 3 + "▱" * 7),
])
def test_progress_bar(value, total, bar):
    assert embeds.progress_bar(value, total) == bar


@pytest.mark.parametrize("current, colour", [(0, embeds.GREY), (3, embeds.GREEN), (8, embeds.GOLD)])
def test_streak_colour_follows_the_streak(current, colour):
    assert embeds.streak(Streak(current, max(current, 1))).colour == colour


def test_help_card_groups_known_commands():
    e = embeds.help_card([("add", "Create"), ("stats", "Stats"), ("help", "Help"), ("stale", "Old")])
    assert [f.name for f in e.fields] == ["🐞 Issues", "📊 Activity"]
    assert e.fields[0].value == "`/add` Create\n`/stale` Old"



def issue(repo, number, title="T"):
    return {"repo_name": repo, "github_issue_number": number, "title": title, "labels": [], "status": "open"}


def test_open_issues_page_is_sorted_and_numbered():
    issues = [issue("web", n) for n in range(12, 0, -1)] + [issue("Api", 5)]
    e, page = embeds.open_issues_page(issues, 1)
    assert (page.number, page.count) == (1, 2)
    assert [i["github_issue_number"] for i in page.items] == [10, 11, 12]
    assert e.title == "🔵 Open issues · 13"
    assert e.footer.text == "13 issues · page 2/2"


def test_single_page_has_no_page_in_the_footer():
    e, _ = embeds.open_issues_page([issue("api", 1)], 0)
    assert e.footer.text == "1 issue"


def test_stale_issues_card():
    now = datetime(2026, 10, 26, tzinfo=UTC)
    rows = [{**issue("web", 2, "B"), "created_at": "2026-10-01T00:00:00+00:00"},
            {**issue("api", 1, "A"), "created_at": "2026-09-26T00:00:00+00:00"}]
    e = embeds.stale_issues(rows, now, 14)
    assert e.title == "🧹 2 issues open for more than 14 days"
    assert e.description.splitlines() == ["`#1` **api** A · 30 d", "`#2` **web** B · 25 d"]


def test_pull_request_cards():
    opened = embeds.pull_request("api", 3, "Pager", "u", "octo", "feature", "master", merged=False)
    merged = embeds.pull_request("api", 3, "Pager", "u", "octo", "feature", "master", merged=True)
    assert (opened.author.name, opened.colour) == ("Pull request opened", embeds.GREEN)
    assert (merged.author.name, merged.colour) == ("Pull request merged", embeds.PURPLE)
    assert {f.name: f.value for f in opened.fields}["Branch"] == "`feature` → `master`"


def test_release_without_a_name_uses_the_tag():
    assert embeds.release("api", "v2", None, None, "u").title == "🚀 v2"


def test_issue_card_says_where_it_was_opened():
    data = {"number": 1, "title": "T", "html_url": "u"}
    assert embeds.issue_created(data, "api", []).footer.text is None
    assert embeds.issue_created(data, "api", [], source="GitHub").footer.text == "Opened via GitHub"
