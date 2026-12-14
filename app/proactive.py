"""Proactive messaging: per-companion settings and the fire-decision engine.

The companion may speak first, inside user-set rules. This module holds
the durable settings (one JSON file per companion), the tolerant parser
for the model's structured proactive reply, and the PURE decision engine
(should_fire / clamp helpers) so all timing logic is testable without a
model, a clock thread, or a browser.

Delivery contract (backlog item 4 decision): a proactive message is a
normal transcript message with source "proactive". If no browser is
connected the scheduler defers until the user returns within the same
window/day; there are no push notifications at this stage.
"""

import json
from dataclasses import dataclass, field
from pathlib import Path

SETTINGS_FILENAME = "proactive.json"

INITIATIVE_GAPS = {
    # Default gap between proactive messages, per persona tendency.
    "low": 360,
    "medium": 120,
    "high": 45,
}

# Hard clamps on any model-proposed next-contact delay (minutes).
MIN_DELAY_MINUTES = 30
MAX_DELAY_MINUTES = 24 * 60

_INITIATIVE_ALIASES = {
    "low": "low",
    "medium": "medium",
    "med": "medium",
    "high": "high",
}


@dataclass
class ProactiveSettings:
    enabled: bool = False
    window_start: str = "09:00"
    window_end: str = "22:00"
    initiative: str = "medium"
    min_idle_minutes: int = 30
    min_gap_minutes: int | None = None  # None -> initiative default
    max_per_day: int = 3
    # Optional fixed schedule: [{"time": "21:00", "prompt": "..."}].
    fixed_times: list = field(default_factory=list)

    def gap_minutes(self):
        if self.min_gap_minutes is not None:
            return max(MIN_DELAY_MINUTES, int(self.min_gap_minutes))
        return INITIATIVE_GAPS.get(self.initiative, 120)


def clamp_delay_minutes(value, settings):
    """Clamp a model-proposed next-contact delay to user bounds.

    Returns None for anything unparseable so callers fall back to the
    initiative gap. Never below the idle floor, never above 24h.
    """
    try:
        minutes = int(float(value))
    except (TypeError, ValueError):
        return None
    if minutes < MIN_DELAY_MINUTES:
        return MIN_DELAY_MINUTES
    if minutes > MAX_DELAY_MINUTES:
        return MAX_DELAY_MINUTES
    return minutes


def _clean_hhmm(value, label, default):
    if not isinstance(value, str):
        return default
    parts = value.strip().split(":")
    if len(parts) != 2:
        return default
    try:
        hour, minute = int(parts[0]), int(parts[1])
    except ValueError:
        return default
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return default
    return f"{hour:02d}:{minute:02d}"


def _positive_int(value, default, maximum=None):
    if isinstance(value, bool) or not isinstance(value, int):
        return default
    if value < 1:
        return default
    if maximum is not None and value > maximum:
        return maximum
    return value


def settings_from_mapping(raw):
    """Build settings from a loose dict, clamping every field."""
    if not isinstance(raw, dict):
        return ProactiveSettings()

    initiative = str(raw.get("initiative", "medium")).strip().lower()
    initiative = _INITIATIVE_ALIASES.get(initiative, "medium")

    min_gap = raw.get("min_gap_minutes")
    if isinstance(min_gap, bool) or not isinstance(min_gap, int):
        min_gap = None
    elif min_gap < MIN_DELAY_MINUTES:
        min_gap = MIN_DELAY_MINUTES

    fixed = []
    for entry in raw.get("fixed_times", []) or []:
        if not isinstance(entry, dict):
            continue
        time_text = _clean_hhmm(entry.get("time"), "time", None)
        if time_text is None:
            continue
        prompt = entry.get("prompt")
        prompt = (
            prompt.strip()[:200]
            if isinstance(prompt, str) and prompt.strip()
            else None
        )
        fixed.append({"time": time_text, "prompt": prompt})

    return ProactiveSettings(
        enabled=raw.get("enabled") is True,
        window_start=_clean_hhmm(
            raw.get("window_start"), "window_start", "09:00"
        ),
        window_end=_clean_hhmm(
            raw.get("window_end"), "window_end", "22:00"
        ),
        initiative=initiative,
        min_idle_minutes=_positive_int(
            raw.get("min_idle_minutes"), 30, maximum=24 * 60
        ),
        min_gap_minutes=min_gap,
        max_per_day=_positive_int(
            raw.get("max_per_day"), 3, maximum=24
        ),
        fixed_times=fixed[:8],
    )


def settings_to_mapping(settings):
    return {
        "enabled": settings.enabled,
        "window_start": settings.window_start,
        "window_end": settings.window_end,
        "initiative": settings.initiative,
        "min_idle_minutes": settings.min_idle_minutes,
        "min_gap_minutes": settings.min_gap_minutes,
        "max_per_day": settings.max_per_day,
        "fixed_times": list(settings.fixed_times),
    }


def load_settings(data_dir):
    """Read per-companion proactive settings; defaults when absent."""
    path = Path(data_dir) / SETTINGS_FILENAME
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ProactiveSettings()
    return settings_from_mapping(raw)


def save_settings(data_dir, settings):
    path = Path(data_dir) / SETTINGS_FILENAME
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(
        json.dumps(settings_to_mapping(settings), indent=2),
        encoding="utf-8",
    )
    tmp.replace(path)
    return path


# ---------------------------------------------------------------------------
# Pure decision engine. All time inputs are explicit (timezone-aware
# datetimes) so every rule is unit-testable without threads or clocks.
# ---------------------------------------------------------------------------

def in_window(now, settings):
    """True when local wall-clock time is inside the active window.

    A window whose end precedes its start wraps past midnight
    (e.g. 20:00-02:00).
    """
    start_h, start_m = (int(p) for p in settings.window_start.split(":"))
    end_h, end_m = (int(p) for p in settings.window_end.split(":"))
    minutes = now.hour * 60 + now.minute
    start = start_h * 60 + start_m
    end = end_h * 60 + end_m
    if start <= end:
        return start <= minutes < end
    return minutes >= start or minutes < end


def should_fire(
    *,
    settings,
    now,
    last_activity_at,
    last_proactive_at,
    proactive_today,
    browser_connected,
    voice_call_active=False,
    exchange_in_progress=False,
):
    """Decide whether a proactive message may be generated right now.

    Returns (bool, reason). ``reason`` is a short machine-readable code
    for logs/tests. Every guardrail from the product decision is here:
    enabled, window, idle floor, min gap, daily cap, browser
    connected, not mid voice call, not mid exchange.
    """
    if not settings.enabled:
        return False, "disabled"
    if not in_window(now, settings):
        return False, "outside_window"
    if not browser_connected:
        return False, "no_browser"
    if voice_call_active:
        return False, "voice_call"
    if exchange_in_progress:
        return False, "exchange_active"
    if proactive_today >= settings.max_per_day:
        return False, "daily_cap"

    if last_activity_at is not None:
        idle = (now - last_activity_at).total_seconds() / 60
        if idle < settings.min_idle_minutes:
            return False, "idle_floor"

    if last_proactive_at is not None:
        gap = (now - last_proactive_at).total_seconds() / 60
        if gap < settings.gap_minutes():
            return False, "min_gap"

    return True, "ok"


def parse_proactive_reply(raw_text):
    """Tolerantly parse the model's structured proactive reply.

    The generation prompt asks for a JSON object:
        {"message": "...", "next_check_in_minutes": 90, "reason": "..."}
    Small local models wrap, truncate, or forget the braces, so the
    parser tries, in order: strict JSON, the first {...} span, then a
    whole-reply fallback (the entire text is the message, no proposal).

    Returns (message, proposed_minutes_or_None, reason).
    message is None when nothing usable was produced.
    """
    if not isinstance(raw_text, str) or not raw_text.strip():
        return None, None, ""

    text = raw_text.strip()
    candidates = [text]

    start = text.find("{")
    if start != -1:
        end = text.rfind("}")
        if end > start:
            candidates.append(text[start : end + 1])

    for candidate in candidates:
        try:
            data = json.loads(candidate)
        except ValueError:
            continue
        if not isinstance(data, dict):
            continue
        message = data.get("message")
        if not isinstance(message, str) or not message.strip():
            continue
        proposed = data.get("next_check_in_minutes")
        reason = data.get("reason")
        return (
            message.strip(),
            proposed if isinstance(proposed, (int, float)) else None,
            reason.strip() if isinstance(reason, str) else "",
        )

    # Fallback: treat the whole reply as the message. A model that
    # ignored the format still gets to speak; cadence falls back to
    # the initiative gap.
    return text, None, ""
