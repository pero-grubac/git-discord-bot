"""Buttons, menus and the issue form.

The /list controls and the "Close" button are DynamicItems: their state lives in the custom_id,
so they keep working after the bot restarts. The /stats pager holds a computed report in memory
and switches itself off after a while instead.
"""
import asyncio
import logging

import discord
from discord import ui

from core.access import is_allowed
from services import issue_actions
from services.github import GitHubError
from ui import embeds

log = logging.getLogger(__name__)

CUSTOM_ID_LIMIT = 100


# Access and errors


def allowed(interaction: discord.Interaction) -> bool:
    guild = interaction.guild
    return is_allowed(interaction.user.id, interaction.client.settings.owner_ids, guild.owner_id if guild else None)


async def reply_privately(interaction: discord.Interaction, embed: discord.Embed) -> None:
    if interaction.response.is_done():
        await interaction.followup.send(embed=embed, ephemeral=True)
    else:
        await interaction.response.send_message(embed=embed, ephemeral=True)


async def report_error(interaction: discord.Interaction, error: BaseException) -> None:
    if isinstance(error, GitHubError):
        embed = embeds.error(str(error))
    else:
        log.error("Interaction failed", exc_info=error)
        embed = embeds.error("Unexpected error. The details are in the bot's log.")
    await reply_privately(interaction, embed)


async def owner_check(interaction: discord.Interaction) -> bool:
    if allowed(interaction):
        return True
    await reply_privately(interaction, embeds.not_allowed())
    return False


# A single issue


class CloseIssueButton(ui.DynamicItem[ui.Button], template=r"issue:close:(?P<number>\d+):(?P<repo>[\w.-]+)"):
    def __init__(self, repo: str, number: int):
        super().__init__(ui.Button(
            label="Close", emoji="✅", style=discord.ButtonStyle.secondary,
            custom_id=f"issue:close:{number}:{repo}",
        ))
        self.repo = repo
        self.number = number

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match["repo"], int(match["number"]))

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return await owner_check(interaction)

    async def callback(self, interaction: discord.Interaction):
        await interaction.response.defer()
        try:
            result = await issue_actions.close_issue(interaction.client, self.repo, self.number)
        except Exception as e:
            await report_error(interaction, e)
            return
        if result is None:
            await reply_privately(interaction, embeds.notice(f"#{self.number} is already closed"))
            return
        issue, closed = result
        url = closed.get("html_url")
        await interaction.edit_original_response(
            embed=embeds.issue_closed(self.repo, self.number, issue["title"], url),
            view=embeds.link_button(url) if url else None,
        )


def issue_view(url: str, repo: str, number: int) -> ui.View:
    view = embeds.link_button(url)
    if len(f"issue:close:{number}:{repo}") <= CUSTOM_ID_LIMIT:
        view.add_item(CloseIssueButton(repo, number))
    return view


async def send_new_issue(interaction: discord.Interaction, repo: str, result) -> None:
    if result is None:
        await interaction.followup.send(embed=embeds.error(
            f"Repository `{repo}` is not registered. See `/repos` or add it with `/register`."))
        return
    issue, labels = result
    await interaction.followup.send(
        embed=embeds.issue_created(issue, repo, labels),
        view=issue_view(issue["html_url"], repo, issue["number"]),
    )


class IssueForm(ui.Modal):
    """The long way to /add: a real form with room for a description."""

    issue_title = ui.TextInput(label="Title", max_length=256,
                               placeholder="Words like 'bug', 'crash' or 'docs' add labels")
    description = ui.TextInput(label="Description", style=discord.TextStyle.paragraph, required=False,
                               max_length=4000, placeholder="Steps, expected result, links… Markdown works")

    def __init__(self, repo: str, label: str | None):
        super().__init__(title=embeds.clip(f"New issue · {repo}", 45))
        self.repo = repo
        self.label = label

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(thinking=True)
        result = await issue_actions.open_issue(
            interaction.client, self.repo, self.issue_title.value.strip(),
            self.description.value.strip() or None, self.label, interaction.id,
        )
        await send_new_issue(interaction, self.repo, result)

    async def on_error(self, interaction: discord.Interaction, error: Exception):
        await report_error(interaction, error)


# /list


class ListPageButton(ui.DynamicItem[ui.Button], template=r"list:page:(?P<page>\d+):(?P<direction>prev|next)"):
    def __init__(self, page: int, direction: str, disabled: bool = False):
        super().__init__(ui.Button(
            emoji="◀️" if direction == "prev" else "▶️", style=discord.ButtonStyle.secondary,
            custom_id=f"list:page:{page}:{direction}", disabled=disabled, row=0,
        ))
        self.page = page

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(int(match["page"]), match["direction"])

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return await owner_check(interaction)

    async def callback(self, interaction: discord.Interaction):
        await interaction.response.defer()
        issues = await _open_issues(interaction)
        embed, view = render_list(issues, self.page)
        await interaction.edit_original_response(embed=embed, view=view)


class CloseIssueSelect(ui.DynamicItem[ui.Select], template=r"list:close:(?P<page>\d+)"):
    def __init__(self, page: int, issues: list[dict]):
        options = [
            discord.SelectOption(
                label=embeds.clip(f"#{i['github_issue_number']} {i['title']}", 100),
                description=embeds.clip(i["repo_name"], 100),
                value=f"{i['github_issue_number']}:{i['repo_name']}",
                emoji="✅",
            )
            for i in issues[:25]
        ]
        super().__init__(ui.Select(
            placeholder="Close an issue…", options=options, custom_id=f"list:close:{page}", row=1,
        ))
        self.page = page

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(int(match["page"]), [])

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return await owner_check(interaction)

    async def callback(self, interaction: discord.Interaction):
        number, repo = interaction.data["values"][0].split(":", 1)
        await interaction.response.defer()
        try:
            result = await issue_actions.close_issue(interaction.client, repo, int(number))
        except Exception as e:
            await report_error(interaction, e)
            return

        issues = await _open_issues(interaction)
        embed, view = render_list(issues, self.page)
        await interaction.edit_original_response(embed=embed, view=view)
        if result is None:
            await reply_privately(interaction, embeds.notice(f"#{number} was already closed"))
            return
        issue, closed = result
        await interaction.followup.send(
            embed=embeds.issue_closed(repo, int(number), issue["title"], closed.get("html_url")))


async def _open_issues(interaction: discord.Interaction) -> list[dict]:
    return await asyncio.to_thread(interaction.client.storage.open_issues)


def render_list(issues: list[dict], page_number: int) -> tuple[discord.Embed, ui.View | None]:
    if not issues:
        return embeds.notice("📭 No open issues", "Create one with `/add`."), None

    embed, page = embeds.open_issues_page(issues, page_number)
    view = ui.View(timeout=None)
    if page.count > 1:
        view.add_item(ListPageButton(max(page.number - 1, 0), "prev", disabled=not page.has_previous))
        view.add_item(ui.Button(label=page.label, disabled=True, custom_id="list:indicator", row=0))
        view.add_item(ListPageButton(min(page.number + 1, page.count - 1), "next", disabled=not page.has_next))
    view.add_item(CloseIssueSelect(page.number, page.items))
    return embed, view


# /stats


class ReportPager(ui.View):
    def __init__(self, report, timeout: float = 900):
        super().__init__(timeout=timeout)
        self.report = report
        self.page = 0
        self.count = embeds.report_page_count(report)
        self.message: discord.Message | None = None
        self._sync()

    def _sync(self) -> None:
        self.previous.disabled = self.page == 0
        self.next.disabled = self.page >= self.count - 1
        self.indicator.label = f"{self.page + 1}/{self.count}"

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return await owner_check(interaction)

    async def _show(self, interaction: discord.Interaction) -> None:
        self._sync()
        await interaction.response.edit_message(embed=embeds.report(self.report, page=self.page), view=self)

    @ui.button(emoji="◀️", style=discord.ButtonStyle.secondary)
    async def previous(self, interaction: discord.Interaction, button: ui.Button):
        self.page = max(self.page - 1, 0)
        await self._show(interaction)

    @ui.button(label="1/1", style=discord.ButtonStyle.secondary, disabled=True)
    async def indicator(self, interaction: discord.Interaction, button: ui.Button):
        pass  # never clickable

    @ui.button(emoji="▶️", style=discord.ButtonStyle.secondary)
    async def next(self, interaction: discord.Interaction, button: ui.Button):
        self.page = min(self.page + 1, self.count - 1)
        await self._show(interaction)

    async def on_timeout(self) -> None:
        for item in self.children:
            item.disabled = True
        if self.message:
            try:
                await self.message.edit(view=self)
            except discord.HTTPException:
                pass

    async def on_error(self, interaction: discord.Interaction, error: Exception, item) -> None:
        await report_error(interaction, error)
