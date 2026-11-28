from zoneinfo import ZoneInfo

import pytest

from config import REQUIRED, ConfigError, load_settings

VALID = {
    "DISCORD_TOKEN": "token",
    "SERVER_ID": "100",
    "DISCORD_ISSUE_CHANNEL_ID": "200",
    "DISCORD_STATS_CHANNEL_ID": "300",
    "GITHUB_TOKEN": "gh",
    "GITHUB_USERNAME": "octo",
    "GITHUB_WEBHOOK_SECRET": "secret",
    "SUPABASE_URL": "https://x.supabase.co",
    "SUPABASE_KEY": "key",
}


def test_reads_every_value_with_the_right_type():
    s = load_settings(VALID)
    assert s.server_id == 100
    assert s.issue_channel_id == 200
    assert s.stats_channel_id == 300
    assert s.github_username == "octo"
    assert s.port == 5000


def test_stats_channel_is_its_own_variable():
    # Regression: it used to be read from GITHUB_WEBHOOK_SECRET
    assert load_settings(VALID).stats_channel_id != load_settings(VALID).github_webhook_secret


def test_port_comes_from_the_host():
    assert load_settings({**VALID, "PORT": "10000"}).port == 10000


def test_lists_every_missing_variable_at_once():
    with pytest.raises(ConfigError) as e:
        load_settings({"DISCORD_TOKEN": "x"})
    for name in REQUIRED[1:]:
        assert name in str(e.value)


def test_blank_value_counts_as_missing():
    with pytest.raises(ConfigError, match="GITHUB_TOKEN"):
        load_settings({**VALID, "GITHUB_TOKEN": "   "})


@pytest.mark.parametrize("name", ["SERVER_ID", "DISCORD_ISSUE_CHANNEL_ID", "DISCORD_STATS_CHANNEL_ID"])
def test_ids_must_be_numbers(name):
    with pytest.raises(ConfigError, match=f"not a number: {name}"):
        load_settings({**VALID, name: "general"})


def test_optional_settings_have_safe_defaults():
    s = load_settings(VALID)
    assert s.owner_ids == frozenset()
    assert s.timezone == ZoneInfo("UTC")
    assert s.stale_issue_days == 14


def test_optional_settings():
    s = load_settings({**VALID, "OWNER_IDS": " 1, 22 ", "TIMEZONE": "Europe/Sarajevo", "STALE_ISSUE_DAYS": "30"})
    assert s.owner_ids == frozenset({1, 22})
    assert s.timezone == ZoneInfo("Europe/Sarajevo")
    assert s.stale_issue_days == 30


@pytest.mark.parametrize("name, value, problem", [
    ("OWNER_IDS", "pero", "not a number: OWNER_IDS"),
    ("STALE_ISSUE_DAYS", "0", "not a number: STALE_ISSUE_DAYS"),
    ("TIMEZONE", "Mars/Olympus", "unknown TIMEZONE: Mars/Olympus"),
])
def test_invalid_optional_settings(name, value, problem):
    with pytest.raises(ConfigError, match=problem):
        load_settings({**VALID, name: value})
