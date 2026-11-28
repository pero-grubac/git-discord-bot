import asyncio
import logging
from datetime import datetime, time

import discord
from discord import app_commands
from discord.ext import commands, tasks

from core.periods import Period, previous_month, resolve_period
from core.reports import ActivityReport, build_report
from ui import embeds, views

log = logging.getLogger(__name__)

REPORT_HOUR = 9


class Stats(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def cog_load(self):
        # 09:00 in the configured time zone, daylight saving included
        self.monthly_report.change_interval(time=time(hour=REPORT_HOUR, tzinfo=self.bot.settings.timezone))
        self.monthly_report.start()

    async def cog_unload(self):
        self.monthly_report.cancel()

    async def collect(self, period: Period) -> ActivityReport:
        github = self.bot.github
        commits, issues = await asyncio.gather(
            asyncio.to_thread(github.commits_by_repo, period.since, period.until),
            asyncio.to_thread(github.issue_stats, period.since, period.until),
        )
        return build_report(commits, issues, period.label)

    async def send_monthly_report(self, now: datetime) -> bool:
        if now.day != 1:
            return False
        channel = self.bot.get_channel(self.bot.settings.stats_channel_id)
        if channel is None:
            log.warning("Stats channel %s not found, monthly report skipped", self.bot.settings.stats_channel_id)
            return False
        report = await self.collect(previous_month(now))
        # Nobody is there to turn pages, so every page is its own message
        for page in range(embeds.report_page_count(report)):
            await channel.send(embed=embeds.report(report, "🗓️ Monthly report ·", page=page))
        return True

    @tasks.loop(time=time(hour=REPORT_HOUR))
    async def monthly_report(self):
        await self.send_monthly_report(datetime.now(self.bot.settings.timezone))

    @monthly_report.before_loop
    async def before_monthly_report(self):
        await self.bot.wait_until_ready()

    @monthly_report.error
    async def monthly_report_error(self, error: BaseException):
        log.exception("Monthly report failed", exc_info=error)

    @app_commands.command(name="stats", description="Show commit and issue stats")
    @app_commands.choices(period=[
        app_commands.Choice(name="Last 7 days", value="week"),
        app_commands.Choice(name="This month", value="month"),
        app_commands.Choice(name="Last month", value="last_month"),
    ])
    async def stats(self, interaction: discord.Interaction, period: str = "week"):
        await interaction.response.defer()
        report = await self.collect(resolve_period(period, datetime.now(self.bot.settings.timezone)))
        embed = embeds.report(report)
        if embeds.report_page_count(report) == 1:
            await interaction.followup.send(embed=embed)
            return
        pager = views.ReportPager(report)
        pager.message = await interaction.followup.send(embed=embed, view=pager, wait=True)


async def setup(bot):
    await bot.add_cog(Stats(bot))
