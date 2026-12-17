"""The time of an alarm for duplicates and cases: when its events happened, not when Nexum imported it. Alarms
fetched late (a backlog, a connector that was down) keep their real place in time."""

from datetime import datetime

from sqlalchemy import func

from app.models import Alarm

# SQL: the alarm's first event, else its import time (a source without event times).
EVENT_AT = func.coalesce(Alarm.first_event_at, Alarm.created_at)


def event_at(alarm: Alarm) -> datetime:
    return alarm.first_event_at or alarm.created_at


def last_event_at(alarm: Alarm) -> datetime:
    return alarm.last_event_at or alarm.first_event_at or alarm.created_at


__all__ = ["EVENT_AT", "event_at", "last_event_at"]
