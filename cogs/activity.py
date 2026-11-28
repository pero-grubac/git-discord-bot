import asyncio
from datetime import datetime, timedelta

import discord
from discord import app_commands
from discord.ext import commands

from core.periods import start_of_month
from core.reports import commit_days, most_active_repo
from core.streaks import calculate_streak
from ui import embeds

STREAK_WINDOW_DAYS = 90


class Activity(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(name="streak", description="Show your current commit streak")
    async def streak(self, interaction: discord.Interaction):
        await interaction.response.defer()
        tz = self.bot.settings.timezone
        now = datetime.now(tz)
        commits = await asyncio.to_thread(
            self.bot.github.commits_by_repo, now - timedelta(days=STREAK_WINDOW_DAYS))
        result = calculate_streak(commit_days(commits, tz), now.date(), STREAK_WINDOW_DAYS)
        await interaction.followup.send(embed=embeds.streak(result))

    @app_commands.command(name="top-repo", description="Show the most active repo this month")
    async def top_repo(self, interaction: discord.Interaction):
        await interaction.response.defer()
        now = datetime.now(self.bot.settings.timezone)
        commits = await asyncio.to_thread(self.bot.github.commits_by_repo, start_of_month(now))

        top = most_active_repo(commits)
        if not top:
            await interaction.followup.send(embed=embeds.notice("😴 No commits this month"))
            return

        name, count = top
        url = f"https://github.com/{self.bot.github.username}/{name}"
        await interaction.followup.send(embed=embeds.top_repo(name, count, url, now.strftime("%B %Y")))


async def setup(bot):
    await bot.add_cog(Activity(bot))
