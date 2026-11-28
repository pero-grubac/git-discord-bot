import asyncio
import hashlib
import hmac
import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from cogs.webhook import (
    IssueEvent,
    PullRequestEvent,
    ReleaseEvent,
    Webhook,
    WorkflowFailedEvent,
    create_app,
    parse_event,
    verify_signature,
)
from ui import embeds

SECRET = "s3cret"
REPO = {"name": "api"}


def sign(body: bytes, secret: str = SECRET) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def issue_payload(action="closed", repo="api", number=7, labels=()):
    return {
        "action": action,
        "repository": {"name": repo},
        "issue": {"number": number, "title": "Crash", "body": "Steps",
                  "html_url": f"https://github.com/octo/{repo}/issues/{number}",
                  "labels": [{"name": name} for name in labels]},
    }


def pr_payload(action="opened", merged=False):
    return {
        "action": action,
        "repository": REPO,
        "pull_request": {"number": 3, "title": "Add pager", "html_url": "https://github.com/octo/api/pull/3",
                         "merged": merged, "user": {"login": "octo"},
                         "head": {"ref": "feature/pager"}, "base": {"ref": "master"}},
    }


def run_payload(conclusion="failure", action="completed"):
    return {
        "action": action,
        "repository": REPO,
        "workflow_run": {"name": "CI", "head_branch": "master", "conclusion": conclusion,
                         "html_url": "https://github.com/octo/api/actions/runs/1",
                         "head_commit": {"message": "Fix pager\n\nDetails"}},
    }


def release_payload(action="published"):
    return {
        "action": action,
        "repository": REPO,
        "release": {"tag_name": "v1.2.0", "name": "Pager", "body": "Notes",
                    "html_url": "https://github.com/octo/api/releases/tag/v1.2.0"},
    }


# Parsing


def test_verify_signature():
    assert verify_signature(SECRET, b"x", sign(b"x"))
    assert not verify_signature(SECRET, b"x", sign(b"y"))
    assert not verify_signature(SECRET, b"x", sign(b"x", "other"))
    assert not verify_signature(SECRET, b"x", "")
    assert not verify_signature("", b"x", sign(b"x", ""))


@pytest.mark.parametrize("action", ["opened", "closed", "reopened"])
def test_issue_events(action):
    event = parse_event("issues", issue_payload(action, labels=["bug"]))
    assert event == IssueEvent(action, "api", 7, "Crash", "https://github.com/octo/api/issues/7", ("bug",), "Steps")


def test_pull_request_opened_and_merged():
    assert parse_event("pull_request", pr_payload()).action == "opened"
    merged = parse_event("pull_request", pr_payload("closed", merged=True))
    assert merged == PullRequestEvent("merged", "api", 3, "Add pager", "https://github.com/octo/api/pull/3",
                                      "octo", "feature/pager", "master")


@pytest.mark.parametrize("conclusion", ["failure", "timed_out", "startup_failure"])
def test_failed_workflow_runs(conclusion):
    event = parse_event("workflow_run", run_payload(conclusion))
    assert event == WorkflowFailedEvent("api", "CI", "master", "Fix pager",
                                        "https://github.com/octo/api/actions/runs/1", conclusion)


def test_release_published():
    event = parse_event("release", release_payload())
    assert event == ReleaseEvent("api", "v1.2.0", "https://github.com/octo/api/releases/tag/v1.2.0", "Pager",
                                 "Notes")


@pytest.mark.parametrize("name, payload", [
    ("issues", issue_payload("labeled")),
    ("pull_request", pr_payload("closed", merged=False)),  # closed without merging
    ("pull_request", pr_payload("synchronize")),
    ("workflow_run", run_payload("success")),
    ("workflow_run", run_payload("cancelled")),
    ("workflow_run", run_payload("failure", action="requested")),
    ("release", release_payload("created")),
    ("push", {"ref": "refs/heads/master"}),
    (None, {}),
])
def test_everything_else_is_ignored(name, payload):
    assert parse_event(name, payload) is None


# HTTP


@pytest.fixture
def received():
    return []


@pytest.fixture
def client(received):
    return create_app(SECRET, received.append).test_client()


def post(client, payload, event="issues", signature=None):
    body = json.dumps(payload).encode()
    return client.post("/webhook", data=body, content_type="application/json", headers={
        "X-GitHub-Event": event,
        "X-Hub-Signature-256": signature if signature is not None else sign(body),
    })


def test_health(client):
    assert client.get("/health").get_json() == {"status": "ok"}


@pytest.mark.parametrize("signature", ["", "sha256=deadbeef", sign(b"something else")])
def test_rejects_unsigned_or_forged_requests(client, received, signature):
    assert post(client, issue_payload(), signature=signature).status_code == 401
    assert received == []


def test_answers_githubs_ping(client):
    assert post(client, {"zen": "hi"}, event="ping").get_json()["pong"] is True


def test_forwards_known_events(client, received):
    assert post(client, issue_payload("closed")).status_code == 200
    assert post(client, run_payload(), event="workflow_run").status_code == 200
    assert [type(e).__name__ for e in received] == ["IssueEvent", "WorkflowFailedEvent"]


def test_accepts_but_ignores_the_rest(client, received):
    assert post(client, {"ref": "x"}, event="push").status_code == 202
    assert received == []


# The cog: database first, then a card in the issue channel, unless the bot caused it


@pytest.fixture
def channel(bot):
    channel = MagicMock()
    channel.send = AsyncMock()
    bot.get_channel.return_value = channel
    return channel


@pytest.fixture
def run_on_loop():
    """Stands in for run_coroutine_threadsafe: runs the coroutine to the end right away."""
    with patch("cogs.webhook.asyncio.run_coroutine_threadsafe", side_effect=lambda coro, loop: asyncio.run(coro)) as p:
        yield p


def card(channel):
    return channel.send.await_args.kwargs


def closed(number=7):
    return IssueEvent("closed", "api", number, "Crash", f"https://github.com/octo/api/issues/{number}")


def opened(repo="api"):
    return IssueEvent("opened", repo, 9, "Crash", f"https://github.com/octo/{repo}/issues/9", ("bug",), "Steps")


def test_issue_opened_on_github_is_tracked_and_announced(bot, storage, channel, run_on_loop):
    # Regression: issues opened on GitHub never showed up in /list
    storage.add_repos([{"name": "api"}])

    Webhook(bot).handle_event(opened())

    assert storage.find_open_issue("api", 9)["labels"] == ["bug"]
    message = card(channel)
    assert message["embed"].footer.text == "Opened via GitHub"
    assert [item.custom_id for item in message["view"].children if item.custom_id] == ["issue:close:9:api"]


def test_issue_in_unregistered_repo_is_announced_but_not_stored(bot, storage, channel, run_on_loop):
    Webhook(bot).handle_event(opened("elsewhere"))
    assert storage.open_issues() == []
    channel.send.assert_awaited_once()


def test_issue_opened_with_add_is_not_announced_twice(bot, storage, channel, run_on_loop):
    storage.add_repos([{"name": "api"}])
    bot.echoes.expect(("opened", "api", "Crash"))

    Webhook(bot).handle_event(opened())

    channel.send.assert_not_awaited()
    assert storage.find_open_issue("api", 9) is not None  # still tracked


def test_closed_on_github_updates_the_database(bot, storage, channel, run_on_loop):
    # Regression: closing on GitHub used to leave the issue "open" in /list
    storage.save_issue("api", 7, "Crash", [], 1)
    Webhook(bot).handle_event(closed())
    assert storage.find_open_issue("api", 7) is None
    assert card(channel)["embed"].footer.text == "Closed via GitHub"


def test_reopened_on_github_opens_it_again_quietly(bot, storage, channel, run_on_loop):
    storage.save_issue("api", 7, "Crash", [], 1)
    storage.set_issue_status("api", 7, "closed")
    Webhook(bot).handle_event(IssueEvent("reopened", "api", 7, "Crash", "u"))
    assert storage.find_open_issue("api", 7) is not None
    channel.send.assert_not_awaited()


def test_issue_closed_with_done_is_not_announced_twice(bot, storage, channel, run_on_loop):
    storage.save_issue("api", 7, "Crash", [], 1)
    bot.echoes.expect(("closed", "api", 7))

    Webhook(bot).handle_event(closed())

    channel.send.assert_not_awaited()
    assert len(bot.echoes) == 0
    assert storage.find_open_issue("api", 7) is None  # the database is still kept in step


def test_only_the_marked_issue_is_silenced(bot, channel, run_on_loop):
    bot.echoes.expect(("closed", "api", 8))
    Webhook(bot).handle_event(closed(7))
    channel.send.assert_awaited_once()
    assert len(bot.echoes) == 1


@pytest.mark.parametrize("event, title, colour, button", [
    (parse_event("pull_request", pr_payload()), "#3 Add pager", embeds.GREEN, "Open on GitHub"),
    (parse_event("pull_request", pr_payload("closed", merged=True)), "#3 Add pager", embeds.PURPLE, "Open on GitHub"),
    (parse_event("workflow_run", run_payload()), "❌ CI failed", embeds.RED, "Open the run"),
    (parse_event("workflow_run", run_payload("timed_out")), "❌ CI timed out", embeds.RED, "Open the run"),
    (parse_event("release", release_payload()), "🚀 Pager", embeds.GOLD, "Open on GitHub"),
])
def test_other_notifications(bot, channel, run_on_loop, event, title, colour, button):
    Webhook(bot).handle_event(event)
    message = card(channel)
    assert (message["embed"].title, message["embed"].colour) == (title, colour)
    assert message["view"].children[0].label == button


def test_failed_run_card_quotes_the_commit():
    e = embeds.workflow_failed("api", "CI", "master", "Fix pager", "u", "failure")
    assert e.description == "> Fix pager"
    assert {f.name: f.value for f in e.fields} == {"Repository": "`api`", "Branch": "`master`"}


def test_missing_channel_is_not_fatal(bot, run_on_loop):
    Webhook(bot).handle_event(closed())
    run_on_loop.assert_not_called()


def test_announcements_run_on_the_bots_loop(bot, channel):
    bot.loop = object()
    with patch("cogs.webhook.asyncio.run_coroutine_threadsafe") as schedule:
        Webhook(bot).handle_event(closed())
    assert schedule.call_args.args[1] is bot.loop
    schedule.call_args.args[0].close()  # never awaited on purpose
