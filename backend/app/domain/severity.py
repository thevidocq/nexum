"""The severities of alarms, cases and verdicts: one list, the most severe first."""

SEVERITIES = ("critical", "high", "medium", "low")


def rank(severity: str) -> int:
    """How severe, the most severe highest: ranks are compared, never the places in a list, whose order they would depend on."""
    return len(SEVERITIES) - SEVERITIES.index(severity)
