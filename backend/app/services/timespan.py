"""How long before or after an alarm something happened, computed here for the model: language models get subtractions
of times wrong, and the order and distance of the events is what an attack is read from."""

from datetime import datetime


def position(at: datetime | None, reference: datetime | None) -> str | None:
    """`at` seen from `reference`: "6 h 47 min after", "2 d 3 h before"; None when either time is unknown."""
    if at is None or reference is None:
        return None
    minutes = int(abs((at - reference).total_seconds()) // 60)
    if minutes == 0:
        return "at the same time"
    days, hours, mins = minutes // 1440, minutes // 60 % 24, minutes % 60
    parts = [(days, "d"), (hours, "h"), (mins, "min")] if not days else [(days, "d"), (hours, "h")]
    return " ".join(f"{n} {unit}" for n, unit in parts if n) + (" after" if at > reference else " before")
