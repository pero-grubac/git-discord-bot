"""In-memory stand-ins for Supabase and Discord, so tests never touch the network."""
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

DEFAULTS = {
    "repos": {"private": False},
    "issues": {"labels": [], "status": "open"},
}
UNIQUE = {"repos": ("name",), "issues": ("repo_name", "github_issue_number")}


class FakeQuery:
    def __init__(self, db: "FakeSupabase", table: str):
        self.db = db
        self.table = table
        self.filters = []
        self.columns = None
        self.order_by = None
        self.max_rows = None
        self.action = "select"
        self.payload = None

    def select(self, columns: str):
        self.columns = None if columns.strip() == "*" else [c.strip() for c in columns.split(",")]
        return self

    def eq(self, column, value):
        self.filters.append(lambda row: row.get(column) == value)
        return self

    def gte(self, column, value):
        self.filters.append(lambda row: str(row.get(column)) >= str(value))
        return self

    def lt(self, column, value):
        self.filters.append(lambda row: str(row.get(column)) < str(value))
        return self

    def order(self, column):
        self.order_by = column
        return self

    def limit(self, count: int):
        self.max_rows = count
        return self

    def insert(self, rows):
        self.action, self.payload = "insert", rows if isinstance(rows, list) else [rows]
        return self

    def upsert(self, rows, on_conflict: str):
        self.action, self.payload = "upsert", rows if isinstance(rows, list) else [rows]
        self.conflict = tuple(c.strip() for c in on_conflict.split(","))
        return self

    def update(self, values):
        self.action, self.payload = "update", values
        return self

    def execute(self):
        rows = self.db.tables.setdefault(self.table, [])
        if self.action in ("insert", "upsert"):
            key = UNIQUE.get(self.table, ())
            for new in self.payload:
                same = [r for r in rows if key and all(r.get(k) == new.get(k) for k in key)]
                if same and self.action == "upsert":
                    same[0].update(new)
                    continue
                if same:
                    raise ValueError(f"duplicate key value violates unique constraint {key}")
                rows.append({
                    "id": len(rows) + 1,
                    "created_at": self.db.now().isoformat(),
                    **DEFAULTS.get(self.table, {}),
                    **new,
                })
            return SimpleNamespace(data=self.payload)

        matched = [r for r in rows if all(f(r) for f in self.filters)]
        if self.action == "update":
            for row in matched:
                row.update(self.payload)
            return SimpleNamespace(data=matched)

        if self.order_by:
            matched = sorted(matched, key=lambda r: r[self.order_by])
        if self.columns:
            matched = [{c: r[c] for c in self.columns} for r in matched]
        else:
            matched = [dict(r) for r in matched]
        if self.max_rows is not None:
            matched = matched[:self.max_rows]
        return SimpleNamespace(data=matched)


class FakeSupabase:
    def __init__(self, now=lambda: datetime.now(UTC)):
        self.tables: dict[str, list[dict]] = {"repos": [], "issues": []}
        self.now = now

    def table(self, name: str) -> FakeQuery:
        return FakeQuery(self, name)


OWNER_ID = 42


def make_interaction(client=None, interaction_id: int = 111, user_id: int = OWNER_ID, **namespace):
    interaction = MagicMock()
    interaction.id = interaction_id
    interaction.client = client
    interaction.user.id = user_id
    interaction.guild.owner_id = OWNER_ID
    interaction.data = {}
    interaction.namespace = SimpleNamespace(**namespace)
    interaction.response.defer = AsyncMock()
    interaction.response.send_message = AsyncMock()
    interaction.response.send_modal = AsyncMock()
    interaction.response.edit_message = AsyncMock()
    interaction.response.is_done = MagicMock(return_value=True)
    interaction.followup.send = AsyncMock()
    interaction.edit_original_response = AsyncMock()
    return interaction


def sent(interaction) -> dict:
    """Keyword arguments of the last message the command sent."""
    call = interaction.followup.send.await_args or interaction.response.send_message.await_args
    assert call is not None, "the command did not send anything"
    return call.kwargs
