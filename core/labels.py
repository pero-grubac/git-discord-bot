from config import LABEL_KEYWORDS


def detect_labels(text: str, keywords: dict[str, list[str]] = LABEL_KEYWORDS) -> list[str]:
    text_lower = text.lower()
    return [
        label for label, words in keywords.items()
        if any(word in text_lower for word in words)
    ]


def resolve_labels(title: str, chosen: str | None = None) -> list[str]:
    """Labels detected from the title, plus the one picked in Discord (no duplicates)."""
    labels = detect_labels(title)
    if chosen and chosen not in labels:
        labels.append(chosen)
    return labels
