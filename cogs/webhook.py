import asyncio
import hashlib
import hmac
import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass, field

import discord
from discord.ext import commands
from flask import Flask, jsonify, request
from werkzeug.serving import make_server

from ui import embeds, views

log = logging.getLogger(__name__)

FAILED_CONCLUSIONS = {"failure", "timed_out", "startup_failure"}


@dataclass(frozen=True)
class IssueEvent:
    action: str  # opened, closed, reopened
    repo: str
    number: int
    title: str
    url: str
    labels: tuple[str, ...] = ()
    body: str | None = None


@dataclass(frozen=True)
class PullRequestEvent:
    action: str  # opened, merged
    repo: str
    number: int
    title: str
    url: str
    author: str
    head: str
    base: str


@dataclass(frozen=True)
class WorkflowFailedEvent:
    repo: str
    workflow: str
    branch: str
    commit: str
    url: str
    conclusion: str


@dataclass(frozen=True)
class ReleaseEvent:
    repo: str
    tag: str
    url: str
    name: str | None = None
    body: str | None = field(default=None, repr=False)


Event = IssueEvent | PullRequestEvent | WorkflowFailedEvent | ReleaseEvent


def verify_signature(secret: str, payload: bytes, signature: str) -> bool:
    if not secret or not signature:
        return False
    expected = "sha256=" + hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


def parse_event(name: str | None, data: dict) -> Event | None:
    """The part of a GitHub delivery the bot cares about, or None for everything else."""
    action = data.get("action")
    repo = (data.get("repository") or {}).get("name")

    if name == "issues" and action in ("opened", "closed", "reopened"):
        issue = data["issue"]
        return IssueEvent(
            action=action, repo=repo, number=issue["number"], title=issue["title"], url=issue["html_url"],
            labels=tuple(label["name"] for label in issue.get("labels") or []), body=issue.get("body"),
        )

    if name == "pull_request":
        pr = data["pull_request"]
        if action == "closed" and pr.get("merged"):
            action = "merged"
        if action in ("opened", "merged"):
            return PullRequestEvent(
                action=action, repo=repo, number=pr["number"], title=pr["title"], url=pr["html_url"],
                author=pr["user"]["login"], head=pr["head"]["ref"], base=pr["base"]["ref"],
            )

    if name == "workflow_run" and action == "completed":
        run = data["workflow_run"]
        if run.get("conclusion") in FAILED_CONCLUSIONS:
            message = ((run.get("head_commit") or {}).get("message") or "").split("\n", 1)[0]
            return WorkflowFailedEvent(
                repo=repo, workflow=run["name"], branch=run.get("head_branch") or "—", commit=message,
                url=run["html_url"], conclusion=run["conclusion"],
            )

    if name == "release" and action == "published":
        rel = data["release"]
        return ReleaseEvent(repo=repo, tag=rel["tag_name"], url=rel["html_url"], name=rel.get("name"),
                            body=rel.get("body"))

    return None


def create_app(secret: str, on_event: Callable[[Event], None]) -> Flask:
    app = Flask(__name__)

    @app.get("/health")
    def health():
        return jsonify({"status": "ok"}), 200

    @app.post("/webhook")
    def github_webhook():
        if not verify_signature(secret, request.get_data(), request.headers.get("X-Hub-Signature-256", "")):
            return jsonify({"error": "Invalid signature"}), 401

        name = request.headers.get("X-GitHub-Event")
        if name == "ping":
            return jsonify({"ok": True, "pong": True}), 200

        event = parse_event(name, request.get_json(silent=True) or {})
        if event is None:
            return jsonify({"ok": True, "ignored": name}), 202
        on_event(event)
        return jsonify({"ok": True}), 200

    return app


class Webhook(commands.Cog):
    """Receives GitHub webhooks on a small HTTP server next to the bot."""

    def __init__(self, bot):
        self.bot = bot
        self.server = None

    async def cog_load(self):
        app = create_app(self.bot.settings.github_webhook_secret, self.handle_event)
        self.server = make_server("0.0.0.0", self.bot.settings.port, app, threaded=True)
        threading.Thread(target=self.server.serve_forever, name="webhook", daemon=True).start()
        log.info("Webhook server listening on port %s", self.bot.settings.port)

    async def cog_unload(self):
        if self.server:
            self.server.shutdown()

    # Everything below runs on the HTTP thread

    def handle_event(self, event: Event) -> None:
        if isinstance(event, IssueEvent):
            self.handle_issue_event(event)
        elif isinstance(event, PullRequestEvent):
            self.announce(embeds.pull_request(
                event.repo, event.number, event.title, event.url, event.author, event.head, event.base,
                merged=event.action == "merged"), event.url)
        elif isinstance(event, WorkflowFailedEvent):
            self.announce(embeds.workflow_failed(
                event.repo, event.workflow, event.branch, event.commit, event.url, event.conclusion),
                event.url, "Open the run")
        elif isinstance(event, ReleaseEvent):
            self.announce(embeds.release(event.repo, event.tag, event.name, event.body, event.url), event.url)

    def handle_issue_event(self, event: IssueEvent) -> None:
        storage, echoes = self.bot.storage, self.bot.echoes

        if event.action == "opened":
            # Only registered repositories are tracked (repo_name is a foreign key)
            if storage.repo_exists(event.repo):
                storage.save_issue(event.repo, event.number, event.title, list(event.labels))
            if echoes.consume(("opened", event.repo, event.title)):
                return  # opened with /add, which already answered in Discord
            embed = embeds.issue_created(
                {"number": event.number, "title": event.title, "html_url": event.url, "body": event.body},
                event.repo, list(event.labels), source="GitHub")
            self.announce(embed, event.url, close=(event.repo, event.number))
            return

        storage.set_issue_status(event.repo, event.number, "closed" if event.action == "closed" else "open")
        if event.action != "closed" or echoes.consume(("closed", event.repo, event.number)):
            return  # reopened needs no card; closed with /done already answered
        self.announce(embeds.issue_closed(event.repo, event.number, event.title, event.url, source="GitHub"))

    def announce(self, embed: discord.Embed, url: str | None = None, label: str = "Open on GitHub",
                 close: tuple[str, int] | None = None) -> None:
        channel = self.bot.get_channel(self.bot.settings.issue_channel_id)
        if channel is None:
            log.warning("Issue channel %s not found", self.bot.settings.issue_channel_id)
            return

        async def send():
            # Views need a running event loop, so they are built on the bot's loop, not here
            if close:
                view = views.issue_view(url, *close)
            elif url:
                view = embeds.link_button(url, label)
            else:
                view = None
            await channel.send(embed=embed, **({"view": view} if view else {}))

        asyncio.run_coroutine_threadsafe(send(), self.bot.loop)


async def setup(bot):
    await bot.add_cog(Webhook(bot))
