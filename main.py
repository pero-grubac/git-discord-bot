import logging

import discord
from discord import app_commands
from discord.ext import commands
from supabase import create_client

from config import Settings, load_settings
from core.echo import EchoFilter
from services.github import GitHubClient, GitHubError
from services.storage import Storage
from ui import embeds, views

EXTENSIONS = (
    "cogs.issues",
    "cogs.repos",
    "cogs.stats",
    "cogs.activity",
    "cogs.reminders",
    "cogs.webhook",
    "cogs.help",
)

log = logging.getLogger("bot")


class OwnerOnlyTree(app_commands.CommandTree):
    """Every slash command and autocomplete goes through here first."""

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.type is discord.InteractionType.autocomplete:
            return views.allowed(interaction)  # no suggestions, and nothing to answer with
        return await views.owner_check(interaction)


class GitHubBot(commands.Bot):
    def __init__(self, settings: Settings, github: GitHubClient, storage: Storage):
        # Slash commands only, so no privileged intents are needed
        super().__init__(
            command_prefix=commands.when_mentioned,
            intents=discord.Intents.default(),
            help_command=None,
            tree_cls=OwnerOnlyTree,
        )
        self.settings = settings
        self.github = github
        self.storage = storage
        # Changes the bot just made on GitHub; their webhook echo is not announced again
        self.echoes = EchoFilter()
        self.tree.on_error = self.on_app_command_error

    async def setup_hook(self):
        # Runs once per process, unlike on_ready which fires again after every reconnect
        for extension in EXTENSIONS:
            await self.load_extension(extension)
        # Buttons and menus on old messages keep working after a restart
        self.add_dynamic_items(views.CloseIssueButton, views.ListPageButton, views.CloseIssueSelect)

        # Register commands on the one server only: instant updates and no duplicates
        guild = discord.Object(id=self.settings.server_id)
        self.tree.copy_global_to(guild=guild)
        await self.tree.sync(guild=guild)
        self.tree.clear_commands(guild=None)
        await self.tree.sync()

    async def on_ready(self):
        log.info("Bot online as %s", self.user)

    async def on_app_command_error(self, interaction: discord.Interaction, error: app_commands.AppCommandError):
        original = getattr(error, "original", error)
        if isinstance(original, GitHubError):
            embed = embeds.error(str(original))
        else:
            log.exception("Command /%s failed", interaction.command and interaction.command.name, exc_info=original)
            embed = embeds.error("Unexpected error. The details are in the bot's log.")

        if interaction.response.is_done():
            await interaction.followup.send(embed=embed)
        else:
            await interaction.response.send_message(embed=embed, ephemeral=True)


def create_bot(settings: Settings) -> GitHubBot:
    github = GitHubClient(settings.github_token, settings.github_username)
    storage = Storage(create_client(settings.supabase_url, settings.supabase_key))
    return GitHubBot(settings, github, storage)


if __name__ == "__main__":
    discord.utils.setup_logging()
    app_settings = load_settings()
    create_bot(app_settings).run(app_settings.discord_token, log_handler=None)
