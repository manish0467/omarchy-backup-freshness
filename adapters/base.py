"""Base adapter definitions and data models for backup freshness sources."""

from __future__ import annotations

import re
import time
from dataclasses import asdict, dataclass
from typing import Any, Dict, Optional


def parse_duration(val: Any, default_seconds: float = 86400.0) -> float:
    """Parse human readable durations like '12h', '2d', '30m', '1w' to seconds."""
    if isinstance(val, (int, float)):
        return float(val)
    if not isinstance(val, str):
        return default_seconds

    s = val.strip().lower()
    if not s:
        return default_seconds

    units = {
        "s": 1.0,
        "sec": 1.0,
        "second": 1.0,
        "seconds": 1.0,
        "m": 60.0,
        "min": 60.0,
        "minute": 60.0,
        "minutes": 60.0,
        "h": 3600.0,
        "hr": 3600.0,
        "hour": 3600.0,
        "hours": 3600.0,
        "d": 86400.0,
        "day": 86400.0,
        "days": 86400.0,
        "w": 604800.0,
        "week": 604800.0,
        "weeks": 604800.0,
    }

    match = re.match(r"^(\d+(?:\.\d+)?)\s*([a-z]+)?$", s)
    if not match:
        return default_seconds

    num = float(match.group(1))
    unit = match.group(2) or "s"
    multiplier = units.get(unit, 1.0)
    return num * multiplier


def format_human_age(seconds: Optional[float]) -> str:
    """Format elapsed seconds into a compact human readable string (e.g. 5m, 3h, 2d)."""
    if seconds is None:
        return "never"
    if seconds < 0:
        return "now"

    if seconds < 60:
        return f"{int(seconds)}s"
    minutes = seconds / 60
    if minutes < 60:
        return f"{int(minutes)}m"
    hours = minutes / 60
    if hours < 24:
        return f"{int(hours)}h"
    days = hours / 24
    if days < 7:
        return f"{int(days)}d"
    weeks = days / 7
    if weeks < 4:
        return f"{int(weeks)}w"
    months = days / 30.4
    if months < 12:
        return f"{int(months)}mo"
    years = days / 365.25
    return f"{int(years)}y"


@dataclass
class SourceStatus:
    name: str
    adapter: str
    last_success: Optional[float] = None
    age_seconds: Optional[float] = None
    human_age: str = "never"
    state: str = "unknown"  # "ok", "warning", "stale", "error", "unknown"
    detail: str = ""
    error: Optional[str] = None
    backup_command: Optional[str] = None
    warning_after: float = 43200.0  # 12h default
    stale_after: float = 86400.0  # 24h default
    notified_stale: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    def evaluate_state(self, now: Optional[float] = None) -> None:
        """Compute state, age_seconds, and human_age based on current time."""
        if now is None:
            now = time.time()

        if self.error:
            self.state = "error"
            if self.last_success is not None:
                self.age_seconds = max(0.0, now - self.last_success)
                self.human_age = format_human_age(self.age_seconds)
            else:
                self.age_seconds = None
                self.human_age = "never"
            return

        if self.last_success is None:
            self.state = "unknown"
            self.age_seconds = None
            self.human_age = "never"
            return

        age = max(0.0, now - self.last_success)
        self.age_seconds = age
        self.human_age = format_human_age(age)

        if age >= self.stale_after:
            self.state = "stale"
        elif age >= self.warning_after:
            self.state = "warning"
        else:
            self.state = "ok"


class BaseAdapter:
    """Abstract base adapter for checking backup/sync freshness."""

    adapter_name = "base"

    def check(self, config: Dict[str, Any], global_defaults: Dict[str, Any]) -> SourceStatus:
        raise NotImplementedError
