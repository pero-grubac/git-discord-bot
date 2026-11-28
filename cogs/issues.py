import asyncio
from datetime import datetime

import discord
from discord import app_commands
from discord.ext import commands

from cogs.common import label_autocomplete, repo_autocomplete
from services import issue_actions
from ui import embeds, views


async def open_issue_autocomplete(interaction: discord.Interaction, current: str) -> list[app_commands.Choice[int]]:
    repo = getattr(interaction.namespace, "repo", None)
    if not repo:
        return []
    issues = await asyncio.to_thread(interaction.client.storage.open_issues, repo)
    return [
        app_commands.Choice(name=embeds.clip(f"#{i['github_issue_number']} {i['title']}", 100),
                            value=i["github_issue_number"])
        for i in issues
        if current.lower() in f"{i['github_issue_number']} {i['title']}".lower()
    ][:25]


def with_view(view) -> dict:
    return {"view": view} if view is not None else {}


class Issues(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(name="add", description="Create a new GitHub issue")
    @app_commands.describe(
        repo="Repository to open the issue in",
        title="Short title; leave it out to get a form with a description field",
        label="Extra label",
    )
    @app_commands.autocomplete(repo=repo_autocomplete, label=label_autocomplete)
    async def add_issue(
            self,
            interaction: discord.Interaction,
            repo: str,
            title: str | None = None,
            label: str | None = None,
    ):
        if not title:
            await interaction.response.send_modal(views.IssueForm(repo, label))
            return

        await interaction.response.defer()
        result = await issue_actions.open_issue(self.bot, repo, title, None, label, interaction.id)
        await views.send_new_issue(interaction, repo, result)

    @app_commands.command(name="list", description="Show all open issues")
    async def list_issues(self, interaction: discord.Interaction):
        await interaction.response.defer()
        issues = await asyncio.to_thread(self.bot.storage.open_issues)
        embed, view = views.render_list(issues, 0)
        await interaction.followup.send(embed=embed, **with_view(view))

    @app_commands.command(name="done", description="Close a GitHub issue")
    @app_commands.describe(repo="Repository of the issue", issue_number="Issue to close")
    @app_commands.autocomplete(repo=repo_autocomplete, issue_number=open_issue_autocomplete)
    async def close_issue(self, interaction: discord.Interaction, repo: str, issue_number: int):
        await interaction.response.defer()
        result = await issue_actions.close_issue(self.bot, repo, issue_number)
        if result is None:
            await interaction.followup.send(embed=embeds.error(f"No open issue #{issue_number} in `{repo}`."))
            return
        issue, closed = result
        await interaction.followup.send(
            embed=embeds.issue_closed(repo, issue_number, issue["title"], closed.get("html_url")))

    @app_commands.command(name="today", description="Show issues created today")
    async def today_issues(self, interaction: discord.Interaction):
        await interaction.response.defer()
        now = datetime.now(self.bot.settings.timezone)
        midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
        issues = await asyncio.to_thread(self.bot.storage.issues_since, midnight)
        if not issues:
            await interaction.followup.send(embed=embeds.notice("📭 Nothing created today"))
            return
        await interaction.followup.send(embed=embeds.issue_list("📅 Created today", issues, show_status=True))


async def setup(bot):
    await bot.add_cog(Issues(bot))
