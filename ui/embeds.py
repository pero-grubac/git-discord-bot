"""Every message the bot sends is built here, as an embed ("card").

Discord limits: title 256, description 4096, field value 1024, 25 fields, 6000 characters
per embed in total. The helpers below keep every card inside those limits.
"""
from datetime import datetime

import discord

from core.paging import Page, paginate
from core.reports import ActivityReport
from core.streaks import Streak

GREEN = discord.Colour(0x2EA043)
PURPLE = discord.Colour(0x8957E5)
BLUE = discord.Colour(0x1F6FEB)
BLURPLE = discord.Colour(0x5865F2)
GOLD = discord.Colour(0xD4A72C)
RED = discord.Colour(0xDA3633)
GREY = discord.Colour(0x6E7681)

FIELD_LIMIT = 1024
MAX_FIELDS = 25
EMBED_BUDGET = 5800  # headroom under Discord's 6000
ISSUES_PER_PAGE = 10
REPOS_PER_REPORT_PAGE = 6

LABEL_ICONS = {"bug": "🐞", "enhancement": "✨", "documentation": "📝"}


def clip(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


def join_lines(lines: list[str], limit: int = FIELD_LIMIT) -> str:
    """Join lines without cutting one in half; whatever does not fit becomes "… N more"."""
    out: list[str] = []
    size = 0
    for i, line in enumerate(lines):
        rest = len(lines) - i
        more = f"… {rest} more"
        if size + len(line) + 1 > limit - (len(more) + 1 if rest > 1 else 0):
            out.append(more)
            break
        out.append(line)
        size += len(line) + 1
    return "\n".join(out) or "—"


def format_labels(labels: list[str]) -> str:
    return " ".join(f"`{LABEL_ICONS.get(label, '🏷️')} {label}`" for label in labels) if labels else "—"


def plural(count: int, word: str, many: str | None = None) -> str:
    return f"{count} {word if count == 1 else many or word + 's'}"


def _card(title: str, colour: discord.Colour, description: str | None = None, url: str | None = None):
    return discord.Embed(
        title=clip(title, 256),
        colour=colour,
        description=clip(description, 4096) if description else None,
        url=url,
    )


# Generic


def error(message: str) -> discord.Embed:
    return _card("Something went wrong", RED, message)


def notice(title: str, message: str | None = None) -> discord.Embed:
    return _card(title, GREY, message)


def not_allowed() -> discord.Embed:
    return _card("🔒 Not for you", GREY, "This bot only takes commands from its owner.")


def link_button(url: str, label: str = "Open on GitHub") -> discord.ui.View:
    view = discord.ui.View()
    view.add_item(discord.ui.Button(label=label, url=url, emoji="🔗"))
    return view


# Issues


def issue_created(issue: dict, repo: str, labels: list[str], source: str | None = None) -> discord.Embed:
    embed = _card(f"#{issue['number']} {issue['title']}", GREEN, issue.get("body"), issue["html_url"])
    embed.set_author(name="Issue opened")
    embed.add_field(name="Repository", value=f"`{repo}`")
    embed.add_field(name="Labels", value=format_labels(labels))
    if source:
        embed.set_footer(text=f"Opened via {source}")
    return embed


def issue_closed(repo: str, number: int, title: str, url: str | None = None, source: str = "Discord") -> discord.Embed:
    embed = _card(f"#{number} {title}", PURPLE, url=url)
    embed.set_author(name="Issue closed")
    embed.add_field(name="Repository", value=f"`{repo}`")
    embed.set_footer(text=f"Closed via {source}")
    return embed


def issue_list(title: str, issues: list[dict], show_status: bool = False, footer: str | None = None) -> discord.Embed:
    by_repo: dict[str, list[dict]] = {}
    for issue in issues:
        by_repo.setdefault(issue["repo_name"], []).append(issue)

    embed = _card(title, BLUE)
    for repo in sorted(by_repo)[:MAX_FIELDS]:
        lines = []
        for issue in by_repo[repo]:
            status = ("✅ " if issue["status"] == "closed" else "🔵 ") if show_status else ""
            icons = "".join(LABEL_ICONS.get(label, "") for label in issue.get("labels") or [])
            lines.append(f"{status}`#{issue['github_issue_number']}` {issue['title']} {icons}".rstrip())
        embed.add_field(name=f"📁 {repo} · {len(lines)}", value=join_lines(lines), inline=False)
    if len(by_repo) > MAX_FIELDS:
        embed.set_footer(text=f"… and {len(by_repo) - MAX_FIELDS} more repositories")
    else:
        embed.set_footer(text=footer or plural(len(issues), "issue"))
    return embed


def sort_issues(issues: list[dict]) -> list[dict]:
    return sorted(issues, key=lambda i: (i["repo_name"].lower(), i["github_issue_number"]))


def open_issues_page(issues: list[dict], number: int) -> tuple[discord.Embed, Page]:
    """One page of /list; the page is returned too, for the buttons under it."""
    page = paginate(sort_issues(issues), number, ISSUES_PER_PAGE)
    footer = plural(len(issues), "issue") + (f" · page {page.label}" if page.count > 1 else "")
    return issue_list(f"🔵 Open issues · {len(issues)}", page.items, footer=footer), page


def stale_issues(issues: list[dict], now: datetime, days: int) -> discord.Embed:
    lines = []
    for issue in sort_issues(issues):
        created = datetime.fromisoformat(issue["created_at"].replace("Z", "+00:00"))
        age = (now - created).days
        lines.append(f"`#{issue['github_issue_number']}` **{issue['repo_name']}** {issue['title']} · {age} d")
    embed = _card(f"🧹 {plural(len(issues), 'issue')} open for more than {days} days", GOLD, join_lines(lines, 4000))
    embed.set_footer(text="Close the ones that are done with /list, or give the rest some love")
    return embed


# Repositories


def repo_list(repos: list[dict]) -> discord.Embed:
    public = [f"`{r['name']}`" for r in repos if not r["private"]]
    private = [f"`{r['name']}`" for r in repos if r["private"]]
    embed = _card("Registered repositories", BLURPLE)
    if public:
        embed.add_field(name=f"🌐 Public · {len(public)}", value=join_lines(public), inline=False)
    if private:
        embed.add_field(name=f"🔒 Private · {len(private)}", value=join_lines(private), inline=False)
    embed.set_footer(text="/sync-repos adds new ones from GitHub")
    return embed


def repo_registered(repo: dict) -> discord.Embed:
    lock = "🔒 Private" if repo["private"] else "🌐 Public"
    embed = _card(f"Registered {repo['name']}", GREEN, repo.get("description"), repo.get("html_url"))
    embed.add_field(name="Visibility", value=lock)
    return embed


def repos_synced(new_repos: list[dict]) -> discord.Embed:
    if not new_repos:
        return notice("Already in sync", "Every GitHub repository is registered.")
    names = [f"{'🔒' if r['private'] else '🌐'} `{r['name']}`" for r in sorted(new_repos, key=lambda r: r["name"])]
    return _card(f"Added {plural(len(new_repos), 'repository', 'repositories')}", GREEN, join_lines(names, 4000))


def repo_info(data: dict) -> discord.Embed:
    embed = _card(data["name"], BLURPLE, data.get("description") or "*No description*", data.get("html_url"))
    owner = data.get("owner") or {}
    if owner.get("avatar_url"):
        embed.set_thumbnail(url=owner["avatar_url"])
    embed.add_field(name="Visibility", value="🔒 Private" if data.get("private") else "🌐 Public")
    embed.add_field(name="Language", value=data.get("language") or "—")
    embed.add_field(name="Open issues", value=f"🐞 {data.get('open_issues_count', 0)}")
    embed.add_field(name="Stars", value=f"⭐ {data.get('stargazers_count', 0)}")
    embed.add_field(name="Forks", value=f"🍴 {data.get('forks_count', 0)}")
    pushed = data.get("pushed_at")
    if pushed:
        unix = int(datetime.fromisoformat(pushed.replace("Z", "+00:00")).timestamp())
        embed.add_field(name="Last push", value=f"<t:{unix}:R>")
    return embed


# Activity


def report_page_count(rep: ActivityReport) -> int:
    return paginate(rep.repos, 0, REPOS_PER_REPORT_PAGE).count


def report(rep: ActivityReport, title_prefix: str = "📊", page: int = 0) -> discord.Embed:
    if rep.is_empty:
        return notice(f"{title_prefix} {rep.label}", "😴 No activity in this period.")

    current = paginate(rep.repos, page, REPOS_PER_REPORT_PAGE)
    embed = _card(f"{title_prefix} {rep.label}", BLUE)
    embed.add_field(name="Commits", value=f"🔨 **{rep.total_commits}**")
    embed.add_field(name="Issues opened", value=f"🟢 **{rep.total_opened}**")
    embed.add_field(name="Issues closed", value=f"✅ **{rep.total_closed}**")
    if current.count > 1:
        embed.set_footer(text=f"Page {current.label} · {plural(len(rep.repos), 'repository', 'repositories')}")

    for i, repo in enumerate(current.items):
        lines = [" · ".join(part for part in (
            f"🔨 {len(repo.commits)}" if repo.commits else "",
            f"🟢 {len(repo.opened)}" if repo.opened else "",
            f"✅ {len(repo.closed)}" if repo.closed else "",
        ) if part)]
        lines += [f"• {clip(t, 90)}" for t in repo.commits]
        lines += [f"🟢 {clip(t, 90)}" for t in repo.opened]
        lines += [f"✅ {clip(t, 90)}" for t in repo.closed]
        value = join_lines(lines, 400)
        name = f"📁 {repo.name}"
        remaining = len(current.items) - i
        if len(embed.fields) >= MAX_FIELDS - 1 or len(embed) + len(name) + len(value) > EMBED_BUDGET:
            more = plural(remaining, "more repository", "more repositories")
            embed.add_field(name="…", value=f"and {more}", inline=False)
            break
        embed.add_field(name=name, value=value, inline=False)
    return embed


def progress_bar(value: int, total: int, width: int = 10) -> str:
    filled = 0 if total <= 0 else round(width * min(value, total) / total)
    return "▰" * filled + "▱" * (width - filled)


def streak(s: Streak) -> discord.Embed:
    if s.current == 0:
        colour, flame, hint = GREY, "😴", "No commits today or yesterday. Time to push something 💪"
    elif s.current >= 7:
        colour, flame, hint = GOLD, "🔥" * min(s.current // 7 + 1, 5), "A week or more in a row. Keep it up 🚀"
    else:
        colour, flame, hint = GREEN, "🔥", "Keep going, one commit a day."

    embed = _card(f"{flame} {plural(s.current, 'day')} in a row", colour, hint)
    embed.add_field(name="Current", value=f"**{s.current}**")
    embed.add_field(name="Longest (90 days)", value=f"**{s.longest}**")
    embed.add_field(name="Towards your record", value=f"`{progress_bar(s.current, s.longest)}`", inline=False)
    return embed


def top_repo(name: str, count: int, url: str | None, month: str) -> discord.Embed:
    embed = _card(f"🏆 {name}", GOLD, f"Most active repository in **{month}**", url)
    embed.add_field(name="Commits", value=f"🔨 **{count}**")
    return embed


def help_card(commands: list[tuple[str, str]]) -> discord.Embed:
    embed = _card("🤖 GitHub bot", BLURPLE, "Manage GitHub issues and follow your activity without leaving Discord.")
    groups = {
        "🐞 Issues": ("add", "list", "done", "today", "stale"),
        "📁 Repositories": ("repos", "register", "sync-repos", "repo-info"),
        "📊 Activity": ("stats", "streak", "top-repo"),
    }
    descriptions = dict(commands)
    for title, names in groups.items():
        lines = [f"`/{n}` {descriptions[n]}" for n in names if n in descriptions]
        if lines:
            embed.add_field(name=title, value="\n".join(lines), inline=False)
    embed.set_footer(text="Issues, pull requests, failed CI runs and releases from GitHub are announced here")
    return embed


# GitHub notifications (webhook)


def pull_request(repo: str, number: int, title: str, url: str, author: str, head: str, base: str,
                 merged: bool) -> discord.Embed:
    embed = _card(f"#{number} {title}", PURPLE if merged else GREEN, url=url)
    embed.set_author(name="Pull request merged" if merged else "Pull request opened")
    embed.add_field(name="Repository", value=f"`{repo}`")
    embed.add_field(name="Branch", value=f"`{head}` → `{base}`")
    embed.add_field(name="Author", value=author)
    return embed


def workflow_failed(repo: str, workflow: str, branch: str, commit: str, url: str, conclusion: str) -> discord.Embed:
    reason = "timed out" if conclusion == "timed_out" else "failed"
    embed = _card(f"❌ {workflow} {reason}", RED, f"> {clip(commit, 200)}" if commit else None, url)
    embed.set_author(name="CI")
    embed.add_field(name="Repository", value=f"`{repo}`")
    embed.add_field(name="Branch", value=f"`{branch}`")
    return embed


def release(repo: str, tag: str, name: str | None, body: str | None, url: str) -> discord.Embed:
    embed = _card(f"🚀 {name or tag}", GOLD, clip(body, 1000) if body else None, url)
    embed.set_author(name="Release published")
    embed.add_field(name="Repository", value=f"`{repo}`")
    embed.add_field(name="Tag", value=f"`{tag}`")
    return embed
