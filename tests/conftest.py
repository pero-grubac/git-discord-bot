import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config import Settings  # noqa: E402
from core.echo import EchoFilter  # noqa: E402
from services.github import GitHubClient  # noqa: E402
from services.storage import Storage  # noqa: E402
from tests.fakes import FakeSupabase, make_interaction  # noqa: E402


@pytest.fixture
def settings() -> Settings:
    return Settings(
        discord_token="discord-token",
        server_id=1,
        issue_channel_id=2,
        stats_channel_id=3,
        github_token="gh-token",
        github_username="octo",
        github_webhook_secret="s3cret",
        supabase_url="https://example.supabase.co",
        supabase_key="key",
        port=0,
    )


@pytest.fixture
def db() -> FakeSupabase:
    return FakeSupabase()


@pytest.fixture
def storage(db) -> Storage:
    return Storage(db, cache_seconds=0)


@pytest.fixture
def github() -> MagicMock:
    client = MagicMock(spec=GitHubClient)
    client.username = "octo"
    return client


@pytest.fixture
def bot(settings, storage, github):
    """Just enough of GitHubBot for the cogs: settings, services and a channel lookup."""
    return SimpleNamespace(
        settings=settings,
        storage=storage,
        github=github,
        get_channel=MagicMock(return_value=None),
        loop=None,
        echoes=EchoFilter(),
    )


@pytest.fixture
def interaction(bot):
    return make_interaction(client=bot)
