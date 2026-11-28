import os
from dataclasses import dataclass, field
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from dotenv import load_dotenv

GITHUB_API = "https://api.github.com"

LABEL_KEYWORDS = {
    "bug": ["bug", "error", "fix", "crash", "ne radi", "broken"],
    "enhancement": ["dodati", "add", "improve", "nova", "new", "feature"],
    "documentation": ["readme", "docs", "dokumentacija", "documentation"],
}

REQUIRED = (
    "DISCORD_TOKEN",
    "SERVER_ID",
    "DISCORD_ISSUE_CHANNEL_ID",
    "DISCORD_STATS_CHANNEL_ID",
    "GITHUB_TOKEN",
    "GITHUB_USERNAME",
    "GITHUB_WEBHOOK_SECRET",
    "SUPABASE_URL",
    "SUPABASE_KEY",
)
NUMERIC = ("SERVER_ID", "DISCORD_ISSUE_CHANNEL_ID", "DISCORD_STATS_CHANNEL_ID")


class ConfigError(RuntimeError):
    pass


@dataclass(frozen=True)
class Settings:
    discord_token: str
    server_id: int
    issue_channel_id: int
    stats_channel_id: int
    github_token: str
    github_username: str
    github_webhook_secret: str
    supabase_url: str
    supabase_key: str
    port: int = 5000
    # Empty: only the server owner may use the bot
    owner_ids: frozenset[int] = frozenset()
    timezone: ZoneInfo = field(default_factory=lambda: ZoneInfo("UTC"))
    stale_issue_days: int = 14


def load_settings(env: dict[str, str] | None = None) -> Settings:
    """Read settings from the environment and fail with every problem listed at once."""
    if env is None:
        load_dotenv()
        env = dict(os.environ)

    missing = [name for name in REQUIRED if not env.get(name, "").strip()]
    not_numeric = [
        name for name in NUMERIC
        if name not in missing and not env[name].strip().isdigit()
    ]
    owner_ids = [part.strip() for part in env.get("OWNER_IDS", "").split(",") if part.strip()]
    if any(not part.isdigit() for part in owner_ids):
        not_numeric.append("OWNER_IDS")
    stale_days = env.get("STALE_ISSUE_DAYS", "").strip() or "14"
    if not stale_days.isdigit() or int(stale_days) < 1:
        not_numeric.append("STALE_ISSUE_DAYS")
    timezone_name = env.get("TIMEZONE", "").strip() or "UTC"
    try:
        timezone = ZoneInfo(timezone_name)
    except (ZoneInfoNotFoundError, ValueError):
        timezone = None

    problems = []
    if missing:
        problems.append("missing: " + ", ".join(missing))
    if not_numeric:
        problems.append("not a number: " + ", ".join(not_numeric))
    if timezone is None:
        problems.append(f"unknown TIMEZONE: {timezone_name}")
    if problems:
        raise ConfigError("Invalid configuration (" + "; ".join(problems) + ")")

    return Settings(
        discord_token=env["DISCORD_TOKEN"].strip(),
        server_id=int(env["SERVER_ID"]),
        issue_channel_id=int(env["DISCORD_ISSUE_CHANNEL_ID"]),
        stats_channel_id=int(env["DISCORD_STATS_CHANNEL_ID"]),
        github_token=env["GITHUB_TOKEN"].strip(),
        github_username=env["GITHUB_USERNAME"].strip(),
        github_webhook_secret=env["GITHUB_WEBHOOK_SECRET"],
        supabase_url=env["SUPABASE_URL"].strip(),
        supabase_key=env["SUPABASE_KEY"].strip(),
        port=int(env.get("PORT") or 5000),
        owner_ids=frozenset(int(part) for part in owner_ids),
        timezone=timezone,
        stale_issue_days=int(stale_days),
    )
