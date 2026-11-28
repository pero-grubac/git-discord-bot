import asyncio
import logging
from datetime import datetime, time, timedelta

import discord
from discord import app_commands
from discord.ext import commands, tasks

from ui import embeds

log = logging.getLogger(__name__)

REMINDER_HOUR = 9
MONDAY = 0


class Reminders(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def cog_load(self):
        self.weekly_reminder.change_interval(time=time(hour=REMINDER_HOUR, tzinfo=self.bot.settings.timezone))
        self.weekly_reminder.start()
        self.database_keep_alive.start()

    async def cog_unload(self):
        self.weekly_reminder.cancel()
        self.database_keep_alive.cancel()

    @tasks.loop(hours=24)
    async def database_keep_alive(self):
        """Runs at start-up and then daily, so Supabase never sees 7 quiet days and pauses the project."""
        try:
            await asyncio.to_thread(self.bot.storage.ping)
        except Exception:
            log.exception("Database keep-alive query failed")

    async def stale_issues(self, now: datetime) -> list[dict]:
        before = now - timedelta(days=self.bot.settings.stale_issue_days)
        return await asyncio.to_thread(self.bot.storage.stale_issues, before)

    async def send_stale_reminder(self, now: datetime) -> bool:
        if now.weekday() != MONDAY:
            return False
        issues = await self.stale_issues(now)
        if not issues:
            return False  # a quiet week is not worth a message
        channel = self.bot.get_channel(self.bot.settings.issue_channel_id)
        if channel is None:
            log.warning("Issue channel %s not found, reminder skipped", self.bot.settings.issue_channel_id)
            return False
        await channel.send(embed=embeds.stale_issues(issues, now, self.bot.settings.stale_issue_days))
        return True

    @tasks.loop(time=time(hour=REMINDER_HOUR))
    async def weekly_reminder(self):
        await self.send_stale_reminder(datetime.now(self.bot.settings.timezone))

    @weekly_reminder.before_loop
    async def before_weekly_reminder(self):
        await self.bot.wait_until_ready()

    @weekly_reminder.error
    async def weekly_reminder_error(self, error: BaseException):
        log.exception("Weekly reminder failed", exc_info=error)

    @app_commands.command(name="stale", description="Show issues that have been open for too long")
    async def stale(self, interaction: discord.Interaction):
        await interaction.response.defer()
        now = datetime.now(self.bot.settings.timezone)
        issues = await self.stale_issues(now)
        days = self.bot.settings.stale_issue_days
        if not issues:
            await interaction.followup.send(embed=embeds.notice(f"✨ Nothing older than {days} days"))
            return
        await interaction.followup.send(embed=embeds.stale_issues(issues, now, days))


async def setup(bot):
    await bot.add_cog(Reminders(bot))
