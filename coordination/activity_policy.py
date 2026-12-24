"""Calendar and operating rules for an already loaded activity."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo


@dataclass(frozen=True)
class ActivityState:
    scheduled: bool
    finished: bool
    reviewing: bool

    @property
    def frozen(self):
        return self.finished and not self.reviewing

    @property
    def log_locked(self):
        return self.scheduled or self.frozen


def state_at(award, instant):
    today = instant.astimezone(ZoneInfo(award.time_zone)).date()
    finished = bool(award.end_date and today > award.end_date)
    return ActivityState(
        scheduled=bool(award.start_date and today < award.start_date),
        finished=finished,
        reviewing=bool(finished and award.review_until and instant < award.review_until),
    )


def closing_time(award):
    if not award.end_date:
        return None
    # Compute midnight locally before converting, including 23- and 25-hour days.
    tomorrow = award.end_date + timedelta(days=1)
    return datetime.combine(tomorrow, datetime.min.time(), ZoneInfo(award.time_zone)).astimezone(
        timezone.utc
    )


def band_plan(award, compatible):
    """Explicit cells override legacy lists but never override compatibility."""
    slots = {tuple(pair) for pair in award.allowed_slots}

    def enabled(band, mode):
        if slots:
            return (band, mode) in slots
        return (not award.allowed_bands or band in award.allowed_bands) and (
            not award.allowed_modes or mode in award.allowed_modes
        )

    return {
        band: [mode for mode in modes if enabled(band, mode)] for band, modes in compatible.items()
    }
