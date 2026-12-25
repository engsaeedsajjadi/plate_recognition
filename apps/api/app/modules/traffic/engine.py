"""Pure access-control and parking-fee rules (no I/O, fully unit-tested)."""

from __future__ import annotations

import math
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, time


@dataclass(frozen=True)
class Rule:
    id: uuid.UUID
    effect: str  # allow | deny
    plate: str | None = None  # None: every registered, active vehicle
    priority: int = 0
    valid_from: date | None = None
    valid_until: date | None = None
    start_time: time | None = None
    end_time: time | None = None
    weekdays: str | None = None  # digits, Monday = 0

    def applies(self, plates: set[str], registered: bool, local: datetime) -> bool:
        if self.plate is None:
            if not registered:
                return False
        elif self.plate not in plates:
            return False
        if self.valid_from and local.date() < self.valid_from:
            return False
        if self.valid_until and local.date() > self.valid_until:
            return False
        now = local.time()
        start, end = self.start_time or time.min, self.end_time or time.max
        overnight = start > end
        if not (now >= start or now <= end) if overnight else not (start <= now <= end):
            return False
        # an overnight window that started yesterday belongs to yesterday's weekday
        day = local.weekday() - (1 if overnight and now <= end else 0)
        return self.weekdays is None or str(day % 7) in self.weekdays


@dataclass(frozen=True)
class Decision:
    outcome: str  # allow | deny | manual
    reason: str
    rule_id: uuid.UUID | None = None


def decide_access(
    *,
    plates: set[str],
    vehicle_status: str | None,
    certain: bool,
    rules: Iterable[Rule],
    local: datetime,
) -> Decision:
    """``certain`` is False for any reading a human should check: it can never produce ``allow``."""
    if vehicle_status == "blocked":
        return Decision("deny", "vehicle_blocked")
    registered = vehicle_status == "active"
    matching = [r for r in rules if r.applies(plates, registered, local)]
    # highest priority wins; at equal priority deny wins
    matching.sort(key=lambda r: (-r.priority, r.effect != "deny"))
    if not matching:
        return Decision("deny", "no_matching_rule")
    rule = matching[0]
    if rule.effect == "deny":
        return Decision("deny", "rule_deny", rule.id)
    if vehicle_status == "inactive":
        return Decision("deny", "vehicle_inactive", rule.id)
    if not certain:
        return Decision("manual", "uncertain_reading", rule.id)
    return Decision("allow", "rule_allow", rule.id)


def parking_fee(minutes: float, *, free_minutes: int, hourly_rate: int, daily_max: int | None) -> int:
    """Started hours after the free period, capped per 24 hours."""
    if minutes <= free_minutes:
        return 0
    billable = minutes - free_minutes
    days, rest = divmod(billable, 24 * 60)
    per_day = 24 * hourly_rate
    partial = math.ceil(rest / 60) * hourly_rate
    if daily_max is not None:
        per_day, partial = min(per_day, daily_max), min(partial, daily_max)
    return int(days) * per_day + partial
