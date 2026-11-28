from dataclasses import replace
from datetime import UTC, datetime, time, timedelta
from unittest.mock import AsyncMock, MagicMock, patch
from zoneinfo import ZoneInfo

import pytest

from cogs.activity import Activity
from cogs.common import label_autocomplete, repo_autocomplete
from cogs.help import Help
from cogs.issues import Issues, open_issue_autocomplete
from cogs.reminders import Reminders
from cogs.repos import Repos
from cogs.stats import Stats
from services.github import Commit, GitHubError, IssueStats
from tests.fakes import make_interaction, sent
from ui import embeds, views

ISSUE = {"number": 12, "title": "Crash on start", "html_url": "https://github.com/octo/api/issues/12", "body": None}


@pytest.fixture
def repos(storage):
    storage.add_repos([{"name": "api", "private": False}, {"name": "secret-api", "private": True}])


# Autocomplete


async def test_repo_autocomplete_filters_case_insensitively(interaction, repos):
    choices = await repo_autocomplete(interaction, "SECRET")
    assert [c.value for c in choices] == ["secret-api"]


async def test_label_autocomplete():
    assert [c.value for c in await label_autocomplete(None, "doc")] == ["documentation"]


async def test_issue_autocomplete_uses_the_chosen_repo(bot, storage):
    storage.save_issue("api", 3, "Crash", [], 1)
    storage.save_issue("web", 4, "Docs", [], 2)
    interaction = make_interaction(client=bot, repo="api")
    choices = await open_issue_autocomplete(interaction, "")
    assert [(c.name, c.value) for c in choices] == [("#3 Crash", 3)]


async def test_issue_autocomplete_waits_for_a_repo(bot):
    assert await open_issue_autocomplete(make_interaction(client=bot), "") == []


# /add


async def test_add_creates_issue_with_detected_and_chosen_labels(bot, interaction, github, storage, repos):
    github.create_issue.return_value = ISSUE

    await Issues.add_issue.callback(Issues(bot), interaction, "api", "Crash on start", "documentation")

    github.create_issue.assert_called_once_with("api", "Crash on start", ["bug", "documentation"], None)
    [row] = storage.open_issues()
    assert (row["repo_name"], row["github_issue_number"], row["discord_msg_id"]) == ("api", 12, "111")
    message = sent(interaction)
    assert message["embed"].title == "#12 Crash on start"
    link, close = message["view"].children
    assert link.url == ISSUE["html_url"]
    assert close.custom_id == "issue:close:12:api"
    assert bot.echoes.consume(("opened", "api", "Crash on start"))  # its webhook will be silenced


async def test_add_without_a_title_opens_the_form(bot, interaction, github):
    await Issues.add_issue.callback(Issues(bot), interaction, "api", None, "bug")

    form = interaction.response.send_modal.await_args.args[0]
    assert isinstance(form, views.IssueForm)
    assert (form.repo, form.label, form.title) == ("api", "bug", "New issue · api")
    interaction.response.defer.assert_not_awaited()  # a form has to be the first answer
    github.create_issue.assert_not_called()


async def test_add_refuses_unregistered_repo(bot, interaction, github):
    await Issues.add_issue.callback(Issues(bot), interaction, "ghost", "Title")
    github.create_issue.assert_not_called()
    assert "not registered" in sent(interaction)["embed"].description


async def test_add_saves_nothing_when_github_fails(bot, interaction, github, storage, repos):
    github.create_issue.side_effect = GitHubError("GitHub returned 422: Validation Failed", 422)
    with pytest.raises(GitHubError):
        await Issues.add_issue.callback(Issues(bot), interaction, "api", "Title")
    assert storage.open_issues() == []
    assert len(bot.echoes) == 0


# /list, /today


async def test_list_shows_open_issues(bot, interaction, storage):
    storage.save_issue("api", 1, "One", [], 1)
    storage.save_issue("api", 2, "Two", [], 2)
    storage.set_issue_status("api", 2, "closed")

    await Issues.list_issues.callback(Issues(bot), interaction)

    message = sent(interaction)
    assert message["embed"].title == "🔵 Open issues · 1"
    assert "`#1` One" in message["embed"].fields[0].value
    [select] = message["view"].children  # one page: no arrows, just the menu
    assert [o.value for o in select.item.options] == ["1:api"]


async def test_list_when_empty(bot, interaction):
    await Issues.list_issues.callback(Issues(bot), interaction)
    message = sent(interaction)
    assert "No open issues" in message["embed"].title
    assert "view" not in message


async def test_today_shows_status(bot, interaction, storage, db):
    db.now = lambda: datetime.now(UTC) - timedelta(days=2)
    storage.save_issue("api", 1, "Old", [], 1)
    db.now = lambda: datetime.now(UTC)
    storage.save_issue("api", 2, "New", [], 2)

    await Issues.today_issues.callback(Issues(bot), interaction)

    assert sent(interaction)["embed"].fields[0].value == "🔵 `#2` New"


async def test_today_when_empty(bot, interaction):
    await Issues.today_issues.callback(Issues(bot), interaction)
    assert "Nothing created today" in sent(interaction)["embed"].title


# /done


async def test_done_closes_on_github_then_in_the_database(bot, interaction, github, storage):
    storage.save_issue("api", 3, "Crash", [], 1)
    github.close_issue.return_value = {"html_url": "https://github.com/octo/api/issues/3"}

    await Issues.close_issue.callback(Issues(bot), interaction, "api", 3)

    github.close_issue.assert_called_once_with("api", 3)
    assert storage.find_open_issue("api", 3) is None
    assert bot.echoes.consume(("closed", "api", 3))  # the webhook echo will be silenced
    assert sent(interaction)["embed"].colour == embeds.PURPLE


async def test_done_keeps_issue_open_when_github_fails(bot, interaction, github, storage):
    # Regression: the database used to be updated even when GitHub refused
    storage.save_issue("api", 3, "Crash", [], 1)
    github.close_issue.side_effect = GitHubError("GitHub returned 403: Forbidden", 403)
    with pytest.raises(GitHubError):
        await Issues.close_issue.callback(Issues(bot), interaction, "api", 3)
    assert storage.find_open_issue("api", 3) is not None
    assert len(bot.echoes) == 0  # no webhook will come, so nothing to silence


async def test_done_unknown_issue(bot, interaction, github):
    await Issues.close_issue.callback(Issues(bot), interaction, "api", 99)
    github.close_issue.assert_not_called()
    assert "No open issue #99" in sent(interaction)["embed"].description


# Repositories


async def test_repos_list(bot, interaction, repos):
    await Repos.list_repos.callback(Repos(bot), interaction)
    assert len(sent(interaction)["embed"].fields) == 2


async def test_repos_list_when_empty(bot, interaction):
    await Repos.list_repos.callback(Repos(bot), interaction)
    assert "No repositories" in sent(interaction)["embed"].title


async def test_register_takes_visibility_from_github(bot, interaction, github, storage):
    github.get_repo.return_value = {"name": "Api", "private": True, "html_url": "u"}
    await Repos.register_repo.callback(Repos(bot), interaction, "api")
    assert storage.list_repos() == [{"name": "Api", "private": True}]
    assert sent(interaction)["embed"].title == "Registered Api"


async def test_register_unknown_repo(bot, interaction, github, storage):
    github.get_repo.return_value = None
    await Repos.register_repo.callback(Repos(bot), interaction, "nope")
    assert storage.list_repos() == []
    assert "not found" in sent(interaction)["embed"].description


async def test_register_twice(bot, interaction, github, repos):
    github.get_repo.return_value = {"name": "api", "private": False}
    await Repos.register_repo.callback(Repos(bot), interaction, "api")
    assert "already registered" in sent(interaction)["embed"].title


async def test_repo_info(bot, interaction, github):
    github.get_repo.return_value = {"name": "api", "html_url": "https://github.com/octo/api", "stargazers_count": 4}
    await Repos.repo_info.callback(Repos(bot), interaction, "api")
    message = sent(interaction)
    assert message["embed"].title == "api"
    assert message["view"].children[0].url == "https://github.com/octo/api"


async def test_repo_info_unknown(bot, interaction, github):
    github.get_repo.return_value = None
    await Repos.repo_info.callback(Repos(bot), interaction, "api")
    assert "not found" in sent(interaction)["embed"].description


async def test_sync_adds_only_new_repos(bot, interaction, github, storage, repos):
    github.list_owned_repos.return_value = [
        {"name": "api", "private": False}, {"name": "new-one", "private": True}]
    await Repos.sync_repos.callback(Repos(bot), interaction)
    assert storage.repo_names() == ["api", "new-one", "secret-api"]
    assert sent(interaction)["embed"].title == "Added 1 repository"


async def test_sync_when_nothing_is_new(bot, interaction, github, repos):
    github.list_owned_repos.return_value = [{"name": "api", "private": False}]
    await Repos.sync_repos.callback(Repos(bot), interaction)
    assert "Already in sync" in sent(interaction)["embed"].title


# Stats


def commits_today(repo: str, n: int):
    return [Commit(repo, f"commit {i}", datetime.now(UTC)) for i in range(n)]


async def test_stats_for_the_chosen_period(bot, interaction, github):
    github.commits_by_repo.return_value = {"api": commits_today("api", 2)}
    github.issue_stats.return_value = IssueStats(opened=1, opened_by_repo={"api": ["New"]})

    await Stats.stats.callback(Stats(bot), interaction, "month")

    since, until = github.commits_by_repo.call_args.args
    assert since.day == 1 and since.hour == 0
    embed = sent(interaction)["embed"]
    assert embed.title == f"📊 {datetime.now(UTC):%B %Y}"
    assert embed.fields[0].value == "🔨 **2**"


async def test_monthly_report_only_on_the_first(bot, github):
    assert await Stats(bot).send_monthly_report(datetime(2026, 10, 2, 9, tzinfo=UTC)) is False
    github.commits_by_repo.assert_not_called()


async def test_monthly_report_covers_the_previous_month(bot, github):
    channel = MagicMock(send=AsyncMock())
    bot.get_channel.return_value = channel
    github.commits_by_repo.return_value = {}
    github.issue_stats.return_value = IssueStats()

    assert await Stats(bot).send_monthly_report(datetime(2026, 1, 1, 9, tzinfo=UTC)) is True

    bot.get_channel.assert_called_once_with(bot.settings.stats_channel_id)
    december = (datetime(2025, 12, 1, tzinfo=UTC), datetime(2026, 1, 1, tzinfo=UTC))
    assert github.commits_by_repo.call_args.args == december
    assert "December 2025" in channel.send.await_args.kwargs["embed"].title


async def test_long_monthly_report_is_sent_page_by_page(bot, github):
    channel = MagicMock(send=AsyncMock())
    bot.get_channel.return_value = channel
    github.commits_by_repo.return_value = {f"repo-{i:02}": commits_today(f"repo-{i:02}", 1) for i in range(13)}
    github.issue_stats.return_value = IssueStats()

    await Stats(bot).send_monthly_report(datetime(2026, 1, 1, 9, tzinfo=UTC))

    footers = [c.kwargs["embed"].footer.text for c in channel.send.await_args_list]
    assert [f.split(" · ")[0] for f in footers] == ["Page 1/3", "Page 2/3", "Page 3/3"]


async def test_long_stats_get_a_pager(bot, interaction, github):
    github.commits_by_repo.return_value = {f"repo-{i:02}": commits_today(f"repo-{i:02}", 1) for i in range(8)}
    github.issue_stats.return_value = IssueStats()
    interaction.followup.send.return_value = "the message"

    await Stats.stats.callback(Stats(bot), interaction, "week")

    message = sent(interaction)
    pager = message["view"]
    assert isinstance(pager, views.ReportPager)
    assert message["wait"] is True
    assert pager.message == "the message"  # kept, so the buttons can be switched off later


async def test_monthly_report_without_a_channel(bot, github):
    assert await Stats(bot).send_monthly_report(datetime(2026, 10, 1, 9, tzinfo=UTC)) is False
    github.commits_by_repo.assert_not_called()


async def test_scheduled_jobs_run_at_nine_in_the_configured_time_zone(bot):
    # Regression: a 24-hour loop that checked hour == 9 only fired if the bot started at 9
    tz = ZoneInfo("Europe/Sarajevo")
    bot.settings = replace(bot.settings, timezone=tz)
    stats, reminders = Stats(bot), Reminders(bot)
    with patch("discord.ext.tasks.Loop.start") as start:
        await stats.cog_load()
        await reminders.cog_load()
    assert stats.monthly_report.time == [time(9, tzinfo=tz)]
    assert reminders.weekly_reminder.time == [time(9, tzinfo=tz)]
    assert start.call_count == 3  # monthly report, weekly reminder, database keep-alive


async def test_database_keep_alive_queries_the_database(bot, storage):
    bot.storage = MagicMock(wraps=storage)
    await Reminders(bot).database_keep_alive.coro(Reminders(bot))
    bot.storage.ping.assert_called_once()


async def test_database_keep_alive_survives_a_failed_query(bot):
    bot.storage = MagicMock()
    bot.storage.ping.side_effect = RuntimeError("project paused")
    await Reminders(bot).database_keep_alive.coro(Reminders(bot))  # logged, not raised
    bot.storage.ping.assert_called_once()


# Activity


async def test_streak(bot, interaction, github):
    now = datetime.now(UTC)
    github.commits_by_repo.return_value = {
        "api": [Commit("api", "x", now - timedelta(days=d)) for d in range(3)]}

    await Activity.streak.callback(Activity(bot), interaction)

    assert sent(interaction)["embed"].title.endswith("3 days in a row")


async def test_top_repo(bot, interaction, github):
    github.commits_by_repo.return_value = {"api": commits_today("api", 1), "web": commits_today("web", 4)}
    await Activity.top_repo.callback(Activity(bot), interaction)
    embed = sent(interaction)["embed"]
    assert embed.title == "🏆 web"
    assert embed.url == "https://github.com/octo/web"


async def test_top_repo_without_commits(bot, interaction, github):
    github.commits_by_repo.return_value = {}
    await Activity.top_repo.callback(Activity(bot), interaction)
    assert "No commits" in sent(interaction)["embed"].title


# Help


async def test_help_lists_the_servers_commands(bot, interaction):
    command = MagicMock()
    command.name, command.description = "list", "Show all open issues"
    bot.tree = MagicMock()
    bot.tree.get_commands.return_value = [command]

    await Help.help.callback(Help(bot), interaction)

    assert bot.tree.get_commands.call_args.kwargs["guild"].id == bot.settings.server_id
    message = sent(interaction)
    assert message["ephemeral"] is True
    assert message["embed"].fields[0].value == "`/list` Show all open issues"



# Reminders

MONDAY = datetime(2026, 10, 26, 9, tzinfo=UTC)


@pytest.fixture
def old_and_new(storage, db):
    db.now = lambda: MONDAY - timedelta(days=20)
    storage.save_issue("api", 1, "Old", [], 1)
    storage.save_issue("api", 2, "Old but closed", [], 2)
    storage.set_issue_status("api", 2, "closed")
    db.now = lambda: MONDAY - timedelta(days=3)
    storage.save_issue("api", 3, "Fresh", [], 3)


async def test_stale_reminder_on_mondays(bot, old_and_new):
    channel = MagicMock(send=AsyncMock())
    bot.get_channel.return_value = channel

    assert await Reminders(bot).send_stale_reminder(MONDAY) is True

    bot.get_channel.assert_called_once_with(bot.settings.issue_channel_id)
    embed = channel.send.await_args.kwargs["embed"]
    assert embed.title == "🧹 1 issue open for more than 14 days"
    assert embed.description == "`#1` **api** Old · 20 d"


async def test_no_reminder_on_other_days(bot, old_and_new):
    assert await Reminders(bot).send_stale_reminder(MONDAY + timedelta(days=1)) is False
    bot.get_channel.assert_not_called()


async def test_no_reminder_when_nothing_is_stale(bot):
    assert await Reminders(bot).send_stale_reminder(MONDAY) is False
    bot.get_channel.assert_not_called()


async def test_reminder_without_a_channel(bot, old_and_new):
    assert await Reminders(bot).send_stale_reminder(MONDAY) is False


async def test_stale_command(bot, interaction, storage, db):
    db.now = lambda: datetime.now(UTC) - timedelta(days=30)
    storage.save_issue("api", 1, "Old", [], 1)
    await Reminders.stale.callback(Reminders(bot), interaction)
    assert sent(interaction)["embed"].title.startswith("🧹 1 issue")


async def test_stale_command_when_all_is_fresh(bot, interaction):
    await Reminders.stale.callback(Reminders(bot), interaction)
    assert sent(interaction)["embed"].title == "✨ Nothing older than 14 days"
