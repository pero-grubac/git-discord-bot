import asyncio

import discord
from discord import app_commands
from discord.ext import commands

from cogs.common import repo_autocomplete
from ui import embeds


class Repos(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(name="repos", description="List all registered repos")
    async def list_repos(self, interaction: discord.Interaction):
        await interaction.response.defer()
        repos = await asyncio.to_thread(self.bot.storage.list_repos)
        if not repos:
            await interaction.followup.send(
                embed=embeds.notice("📭 No repositories yet", "Use `/sync-repos` or `/register`."))
            return
        await interaction.followup.send(embed=embeds.repo_list(repos))

    @app_commands.command(name="register", description="Register one GitHub repo")
    @app_commands.describe(repo="Repository name, without the owner")
    async def register_repo(self, interaction: discord.Interaction, repo: str):
        await interaction.response.defer()
        storage, github = self.bot.storage, self.bot.github

        data = await asyncio.to_thread(github.get_repo, repo)
        if data is None:
            await interaction.followup.send(embed=embeds.error(f"Repository `{repo}` was not found on GitHub."))
            return
        if await asyncio.to_thread(storage.repo_exists, data["name"]):
            await interaction.followup.send(embed=embeds.notice(f"`{data['name']}` is already registered"))
            return

        # Visibility comes from GitHub, so it can never be registered wrong
        await asyncio.to_thread(storage.add_repos, [data])
        await interaction.followup.send(embed=embeds.repo_registered(data))

    @app_commands.command(name="repo-info", description="Show details about a repo")
    @app_commands.autocomplete(repo=repo_autocomplete)
    async def repo_info(self, interaction: discord.Interaction, repo: str):
        await interaction.response.defer()
        data = await asyncio.to_thread(self.bot.github.get_repo, repo)
        if data is None:
            await interaction.followup.send(embed=embeds.error(f"Repository `{repo}` was not found on GitHub."))
            return
        await interaction.followup.send(embed=embeds.repo_info(data), view=embeds.link_button(data["html_url"]))

    @app_commands.command(name="sync-repos", description="Register every GitHub repo you own")
    async def sync_repos(self, interaction: discord.Interaction):
        await interaction.response.defer()
        storage, github = self.bot.storage, self.bot.github

        remote = await asyncio.to_thread(github.list_owned_repos)
        known = {r["name"] for r in await asyncio.to_thread(storage.list_repos)}
        new_repos = [r for r in remote if r["name"] not in known]

        await asyncio.to_thread(storage.add_repos, new_repos)
        await interaction.followup.send(embed=embeds.repos_synced(new_repos))


async def setup(bot):
    await bot.add_cog(Repos(bot))
