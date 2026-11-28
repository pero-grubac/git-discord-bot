from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from main import EXTENSIONS, GitHubBot
from services.github import GitHubError
from tests.fakes import OWNER_ID, make_interaction
from ui import views


@pytest.fixture
async def github_bot(settings, storage, github):
    bot = GitHubBot(settings, github, storage)
    yield bot
    for extension in list(bot.extensions):
        await bot.unload_extension(extension)


def test_needs_no_privileged_intents(github_bot):
    assert not github_bot.intents.message_content
    assert not github_bot.intents.members


async def test_setup_hook_loads_every_cog_and_syncs_to_the_server(github_bot, settings):
    # The monthly loop would wait for a Discord login that never happens here
    with patch.object(github_bot.tree, "sync", AsyncMock()) as sync, patch("discord.ext.tasks.Loop.start"):
        await github_bot.setup_hook()

    assert set(github_bot.extensions) == set(EXTENSIONS)
    guild_commands = {c.name for c in github_bot.tree.get_commands(guild=discord.Object(settings.server_id))}
    assert guild_commands == {
        "add", "list", "done", "today", "repos", "register", "repo-info", "sync-repos",
        "stats", "streak", "top-repo", "help", "stale",
    }
    assert github_bot.tree.get_commands() == []  # nothing global, so nothing shows up twice
    assert sync.await_args_list[0].kwargs["guild"].id == settings.server_id


def deferred_interaction():
    interaction = MagicMock()
    interaction.response.is_done.return_value = True
    interaction.followup.send = AsyncMock()
    return interaction


async def test_github_errors_are_shown_to_the_user(github_bot):
    interaction = deferred_interaction()
    error = discord.app_commands.CommandInvokeError(MagicMock(), GitHubError("GitHub returned 401: Bad credentials"))

    await github_bot.on_app_command_error(interaction, error)

    embed = interaction.followup.send.await_args.kwargs["embed"]
    assert embed.description == "GitHub returned 401: Bad credentials"


async def test_unexpected_errors_stay_in_the_log(github_bot, caplog):
    interaction = deferred_interaction()
    error = discord.app_commands.CommandInvokeError(MagicMock(), KeyError("supabase internals"))

    await github_bot.on_app_command_error(interaction, error)

    embed = interaction.followup.send.await_args.kwargs["embed"]
    assert "supabase" not in embed.description
    assert "failed" in caplog.text


async def test_error_before_defer_is_ephemeral(github_bot):
    interaction = MagicMock()
    interaction.response.is_done.return_value = False
    interaction.response.send_message = AsyncMock()

    await github_bot.on_app_command_error(interaction, discord.app_commands.CheckFailure("nope"))

    assert interaction.response.send_message.await_args.kwargs["ephemeral"] is True


async def test_buttons_survive_a_restart(github_bot):
    with patch.object(github_bot.tree, "sync", AsyncMock()), patch("discord.ext.tasks.Loop.start"):
        await github_bot.setup_hook()
    registered = set(github_bot._connection._view_store._dynamic_items.values())
    assert {views.CloseIssueButton, views.ListPageButton, views.CloseIssueSelect} <= registered


def command_interaction(user_id, kind=discord.InteractionType.application_command):
    interaction = make_interaction(user_id=user_id)
    interaction.type = kind
    interaction.client = SimpleNamespace(settings=SimpleNamespace(owner_ids=frozenset()))
    interaction.response.is_done.return_value = False
    return interaction


async def test_the_owner_may_use_commands(github_bot):
    assert await github_bot.tree.interaction_check(command_interaction(OWNER_ID)) is True


async def test_anyone_else_is_turned_away_privately(github_bot):
    interaction = command_interaction(7)
    assert await github_bot.tree.interaction_check(interaction) is False
    message = interaction.response.send_message.await_args.kwargs
    assert message["ephemeral"] is True
    assert message["embed"].title == "🔒 Not for you"


async def test_strangers_get_no_autocomplete(github_bot):
    interaction = command_interaction(7, discord.InteractionType.autocomplete)
    assert await github_bot.tree.interaction_check(interaction) is False
    interaction.response.send_message.assert_not_awaited()
