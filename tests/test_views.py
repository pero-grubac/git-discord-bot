from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from core.reports import ActivityReport, RepoSummary
from services.github import GitHubError
from tests.fakes import make_interaction, sent
from ui import embeds, views

CLOSED = {"html_url": "https://github.com/octo/api/issues/3"}


@pytest.fixture
def tracked(storage):
    storage.save_issue("api", 3, "Crash", ["bug"], 1)


def parts(view) -> list:
    """The buttons and menus themselves; DynamicItems wrap theirs in .item."""
    return [getattr(child, "item", child) for child in view.children]


def edited(interaction) -> dict:
    return interaction.edit_original_response.await_args.kwargs


def stranger(bot):
    interaction = make_interaction(client=bot, user_id=7)
    interaction.response.is_done.return_value = False
    return interaction


# Owner check, shared by every button and menu


async def test_strangers_cannot_press_anything(bot):
    interaction = stranger(bot)
    assert await views.CloseIssueButton("api", 3).interaction_check(interaction) is False
    assert sent(interaction)["embed"].title == "🔒 Not for you"
    assert sent(interaction)["ephemeral"] is True


async def test_configured_owners_replace_the_server_owner(bot, interaction):
    from dataclasses import replace

    bot.settings = replace(bot.settings, owner_ids=frozenset({7}))
    assert views.allowed(make_interaction(client=bot, user_id=7))
    assert not views.allowed(interaction)  # the server owner is no longer enough


# The "Close" button on an issue card


async def test_close_button_turns_the_card_purple(bot, interaction, github, storage, tracked):
    github.close_issue.return_value = CLOSED

    await views.CloseIssueButton("api", 3).callback(interaction)

    message = edited(interaction)
    assert message["embed"].colour == embeds.PURPLE
    assert [item.url for item in message["view"].children] == [CLOSED["html_url"]]  # the Close button is gone
    assert storage.find_open_issue("api", 3) is None
    assert bot.echoes.consume(("closed", "api", 3))


async def test_close_button_on_an_issue_that_is_already_closed(bot, interaction, github):
    await views.CloseIssueButton("api", 3).callback(interaction)
    github.close_issue.assert_not_called()
    assert sent(interaction)["embed"].title == "#3 is already closed"


async def test_close_button_reports_github_errors_privately(bot, interaction, github, storage, tracked):
    github.close_issue.side_effect = GitHubError("GitHub returned 403: Forbidden", 403)

    await views.CloseIssueButton("api", 3).callback(interaction)

    assert sent(interaction)["embed"].description == "GitHub returned 403: Forbidden"
    assert sent(interaction)["ephemeral"] is True
    assert storage.find_open_issue("api", 3) is not None


async def test_unexpected_errors_are_not_shown(bot, interaction, github, tracked, caplog):
    github.close_issue.side_effect = KeyError("internals")
    await views.CloseIssueButton("api", 3).callback(interaction)
    assert "internals" not in sent(interaction)["embed"].description
    assert "Interaction failed" in caplog.text


async def test_close_button_is_rebuilt_from_its_custom_id():
    match = views.CloseIssueButton.__discord_ui_compiled_template__.fullmatch("issue:close:12:my-repo.v2")
    item = await views.CloseIssueButton.from_custom_id(None, None, match)
    assert (item.repo, item.number) == ("my-repo.v2", 12)


async def test_no_close_button_when_the_id_would_be_too_long():
    view = views.issue_view("https://x", "r" * 95, 123)
    assert [item.url for item in view.children] == ["https://x"]


# /list: pages and the "Close an issue…" menu


def many_issues(storage, count):
    for n in range(1, count + 1):
        storage.save_issue("api", n, f"Issue {n}", [], n)


async def test_list_with_one_page_has_only_the_menu(storage):
    many_issues(storage, 3)
    embed, view = views.render_list(storage.open_issues(), 0)
    [select] = parts(view)
    assert [o.value for o in select.options] == ["1:api", "2:api", "3:api"]
    assert select.custom_id == "list:close:0"
    assert view.timeout is None


async def test_list_with_pages_has_arrows(storage):
    many_issues(storage, 23)
    embed, view = views.render_list(storage.open_issues(), 1)
    prev, indicator, nxt, select = parts(view)
    assert (prev.custom_id, prev.disabled) == ("list:page:0:prev", False)
    assert (indicator.label, indicator.disabled) == ("2/3", True)
    assert (nxt.custom_id, nxt.disabled) == ("list:page:2:next", False)
    assert select.custom_id == "list:close:1"
    assert len(select.options) == 10


async def test_arrows_are_disabled_at_the_ends(storage):
    many_issues(storage, 11)
    _, first = views.render_list(storage.open_issues(), 0)
    _, last = views.render_list(storage.open_issues(), 1)
    assert parts(first)[0].disabled and not parts(first)[2].disabled
    assert parts(last)[2].disabled and not parts(last)[0].disabled


async def test_empty_list_has_no_controls():
    embed, view = views.render_list([], 0)
    assert "No open issues" in embed.title
    assert view is None


async def test_page_button_shows_the_requested_page(bot, interaction, storage):
    many_issues(storage, 15)
    await views.ListPageButton(1, "next").callback(interaction)
    assert edited(interaction)["embed"].footer.text == "15 issues · page 2/2"


async def test_page_button_after_issues_were_closed_lands_on_the_last_page(bot, interaction, storage):
    many_issues(storage, 5)  # a stale "page 3" button from when there were more issues
    await views.ListPageButton(2, "next").callback(interaction)
    assert edited(interaction)["embed"].footer.text == "5 issues"


async def test_menu_closes_the_issue_and_refreshes_the_list(bot, interaction, github, storage):
    many_issues(storage, 2)
    github.close_issue.return_value = CLOSED
    interaction.data = {"values": ["1:api"]}

    await views.CloseIssueSelect(0, []).callback(interaction)

    github.close_issue.assert_called_once_with("api", 1)
    assert edited(interaction)["embed"].title == "🔵 Open issues · 1"
    assert sent(interaction)["embed"].title == "#1 Issue 1"  # the purple card, for everyone


async def test_menu_closing_the_last_issue_removes_the_controls(bot, interaction, github, storage):
    many_issues(storage, 1)
    github.close_issue.return_value = CLOSED
    interaction.data = {"values": ["1:api"]}
    await views.CloseIssueSelect(0, []).callback(interaction)
    assert edited(interaction)["view"] is None


async def test_menu_on_an_issue_closed_meanwhile(bot, interaction, github, storage):
    many_issues(storage, 1)
    interaction.data = {"values": ["9:api"]}
    await views.CloseIssueSelect(0, []).callback(interaction)
    github.close_issue.assert_not_called()
    assert sent(interaction)["embed"].title == "#9 was already closed"


async def test_menu_reports_github_errors(bot, interaction, github, storage):
    many_issues(storage, 1)
    github.close_issue.side_effect = GitHubError("GitHub returned 410: Gone", 410)
    interaction.data = {"values": ["1:api"]}
    await views.CloseIssueSelect(0, []).callback(interaction)
    assert sent(interaction)["embed"].description == "GitHub returned 410: Gone"
    interaction.edit_original_response.assert_not_awaited()


async def test_list_controls_are_rebuilt_from_their_custom_ids():
    page = views.ListPageButton.__discord_ui_compiled_template__.fullmatch("list:page:4:prev")
    select = views.CloseIssueSelect.__discord_ui_compiled_template__.fullmatch("list:close:2")
    assert (await views.ListPageButton.from_custom_id(None, None, page)).page == 4
    assert (await views.CloseIssueSelect.from_custom_id(None, None, select)).page == 2


# The /add form


async def test_form_creates_the_issue_with_a_description(bot, interaction, github, storage):
    storage.add_repos([{"name": "api"}])
    github.create_issue.return_value = {"number": 5, "title": "Docs", "html_url": "https://x/5", "body": "Long"}
    form = views.IssueForm("api", "documentation")
    form.issue_title._value = "  Update docs  "
    form.description._value = "Long\ntext"

    await form.on_submit(interaction)

    interaction.response.defer.assert_awaited_once_with(thinking=True)
    github.create_issue.assert_called_once_with("api", "Update docs", ["documentation"], "Long\ntext")
    assert sent(interaction)["embed"].title == "#5 Docs"


async def test_form_with_an_empty_description(bot, interaction, github, storage):
    storage.add_repos([{"name": "api"}])
    github.create_issue.return_value = {"number": 5, "title": "T", "html_url": "u"}
    form = views.IssueForm("api", None)
    form.issue_title._value = "T"
    form.description._value = "   "
    await form.on_submit(interaction)
    assert github.create_issue.call_args.args[3] is None


async def test_form_for_an_unregistered_repo(bot, interaction, github):
    form = views.IssueForm("ghost", None)
    form.issue_title._value = "T"
    form.description._value = ""
    await form.on_submit(interaction)
    assert "not registered" in sent(interaction)["embed"].description


async def test_form_errors_are_reported(bot, interaction):
    await views.IssueForm("api", None).on_error(interaction, GitHubError("GitHub returned 401: Bad credentials"))
    assert sent(interaction)["embed"].description == "GitHub returned 401: Bad credentials"


async def test_long_repo_names_fit_in_the_form_title():
    assert len(views.IssueForm("x" * 80, None).title) == 45


# /stats pager


def long_report(repos=13):
    return ActivityReport("Last 7 days", [RepoSummary(f"repo-{i:02}", ["c"]) for i in range(repos)], repos, 0, 0)


async def test_pager_starts_on_the_first_page():
    pager = views.ReportPager(long_report())
    assert (pager.previous.disabled, pager.indicator.label, pager.next.disabled) == (True, "1/3", False)


async def test_pager_moves_between_pages(bot, interaction):
    pager = views.ReportPager(long_report())

    await pager.next.callback(interaction)
    await pager.next.callback(interaction)

    kwargs = interaction.response.edit_message.await_args.kwargs
    assert kwargs["embed"].footer.text.startswith("Page 3/3")
    assert (pager.previous.disabled, pager.next.disabled) == (False, True)

    await pager.previous.callback(interaction)
    assert pager.indicator.label == "2/3"


async def test_pager_switches_itself_off(bot):
    pager = views.ReportPager(long_report())
    pager.message = MagicMock(edit=AsyncMock())
    await pager.on_timeout()
    assert all(item.disabled for item in pager.children)
    pager.message.edit.assert_awaited_once_with(view=pager)


async def test_pager_timeout_survives_a_deleted_message():
    pager = views.ReportPager(long_report())
    pager.message = MagicMock(edit=AsyncMock(side_effect=discord.NotFound(MagicMock(status=404), "gone")))
    await pager.on_timeout()  # no exception


async def test_pager_is_owner_only(bot):
    interaction = stranger(bot)
    assert await views.ReportPager(long_report()).interaction_check(interaction) is False


async def test_pager_errors_are_reported(bot, interaction):
    await views.ReportPager(long_report()).on_error(interaction, GitHubError("boom"), None)
    assert sent(interaction)["embed"].description == "boom"
