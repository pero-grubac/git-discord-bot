from dataclasses import dataclass
from datetime import date, timedelta


@dataclass(frozen=True)
class Streak:
    current: int
    longest: int


def _run_ending_at(day: date, commit_days: set[date]) -> int:
    length = 0
    while day in commit_days:
        length += 1
        day -= timedelta(days=1)
    return length


def calculate_streak(commit_days: set[date], today: date, window: int = 90) -> Streak:
    """Current streak counts today or, if today has no commit yet, up to yesterday."""
    current = _run_ending_at(today, commit_days)
    if current == 0:
        current = _run_ending_at(today - timedelta(days=1), commit_days)

    longest = run = 0
    for offset in range(window):
        if today - timedelta(days=offset) in commit_days:
            run += 1
            longest = max(longest, run)
        else:
            run = 0

    return Streak(current=current, longest=longest)
