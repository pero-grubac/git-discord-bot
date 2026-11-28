from dataclasses import dataclass
from math import ceil


@dataclass(frozen=True)
class Page:
    items: list
    number: int  # zero-based
    count: int

    @property
    def has_previous(self) -> bool:
        return self.number > 0

    @property
    def has_next(self) -> bool:
        return self.number < self.count - 1

    @property
    def label(self) -> str:
        return f"{self.number + 1}/{self.count}"


def paginate(items: list, number: int, per_page: int) -> Page:
    """The requested page, clamped into range, so stale buttons still land somewhere sensible."""
    count = max(1, ceil(len(items) / per_page))
    number = min(max(number, 0), count - 1)
    start = number * per_page
    return Page(items[start: start + per_page], number, count)
