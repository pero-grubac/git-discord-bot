"""Opening and closing issues, shared by slash commands, the form and the buttons."""
import asyncio

from core.labels import resolve_labels


async def open_issue(
        bot, repo: str, title: str, description: str | None, label: str | None, interaction_id: int | None
) -> tuple[dict, list[str]] | None:
    """The new GitHub issue and its labels, or None when the repository is not registered."""
    if not await asyncio.to_thread(bot.storage.repo_exists, repo):
        return None

    labels = resolve_labels(title, label)
    # Marked before the request: GitHub's webhook can arrive before the request returns
    echo = ("opened", repo, title)
    bot.echoes.expect(echo)
    try:
        issue = await asyncio.to_thread(bot.github.create_issue, repo, title, labels, description)
    except Exception:
        bot.echoes.forget(echo)
        raise
    await asyncio.to_thread(bot.storage.save_issue, repo, issue["number"], title, labels, interaction_id)
    return issue, labels


async def close_issue(bot, repo: str, number: int) -> tuple[dict, dict] | None:
    """The stored issue and GitHub's answer, or None when no such open issue is tracked."""
    issue = await asyncio.to_thread(bot.storage.find_open_issue, repo, number)
    if not issue:
        return None

    echo = ("closed", repo, number)
    bot.echoes.expect(echo)
    try:
        # GitHub first: if it fails, the database still says "open", which is the truth
        closed = await asyncio.to_thread(bot.github.close_issue, repo, number)
    except Exception:
        bot.echoes.forget(echo)
        raise
    await asyncio.to_thread(bot.storage.set_issue_status, repo, number, "closed")
    return issue, closed
