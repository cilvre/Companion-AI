"""Proactive messaging: settings, rule engine, parser, scheduler."""

import asyncio
import json
import os
import tempfile
from datetime import datetime, timedelta

import pytest

from app import events, proactive
from app.proactive_scheduler import ProactiveScheduler
from app.runtime_conversation import RuntimeConversationStore


TZ = datetime.now().astimezone().tzinfo


def at(day_hour, minute=0):
    return datetime(2026, 12, 14, day_hour, minute, tzinfo=TZ)


# ---- settings ---------------------------------------------------------


def test_defaults_off_and_roundtrip(tmp_path):
    settings = proactive.load_settings(tmp_path)
    assert settings.enabled is False
    assert settings.gap_minutes() == 120  # medium

    settings.enabled = True
    settings.fixed_times = [{"time": "21:00", "prompt": "ask about the game"}]
    proactive.save_settings(tmp_path, settings)

    loaded = proactive.load_settings(tmp_path)
    assert loaded.enabled is True
    assert loaded.fixed_times == [
        {"time": "21:00", "prompt": "ask about the game"}
    ]


def test_mapping_clamps_garbage():
    settings = proactive.settings_from_mapping(
        {
            "enabled": "yes",  # not True -> stays off
            "window_start": "25:99",
            "initiative": "CLINGY",
            "min_idle_minutes": -5,
            "min_gap_minutes": 2,
            "max_per_day": 999,
            "fixed_times": [
                {"time": "9:5"},  # normalized
                {"time": "nope"},  # dropped
                "junk",  # dropped
                {"time": "21:00", "prompt": " x " * 200},
            ],
        }
    )
    assert settings.enabled is False
    assert settings.window_start == "09:00"
    assert settings.initiative == "medium"
    assert settings.min_idle_minutes == 30
    assert settings.min_gap_minutes == proactive.MIN_DELAY_MINUTES
    assert settings.max_per_day == 24
    assert [e["time"] for e in settings.fixed_times] == ["09:05", "21:00"]
    assert len(settings.fixed_times[1]["prompt"]) == 200


def test_gap_follows_initiative_or_override():
    s = proactive.ProactiveSettings(initiative="high")
    assert s.gap_minutes() == 45
    s.min_gap_minutes = 90
    assert s.gap_minutes() == 90


# ---- window / engine ----------------------------------------------------


def test_window_inclusive_start_exclusive_end():
    s = proactive.ProactiveSettings(
        enabled=True, window_start="09:00", window_end="22:00"
    )
    assert proactive.in_window(at(9), s)
    assert proactive.in_window(at(21, 59), s)
    assert not proactive.in_window(at(22), s)
    assert not proactive.in_window(at(8, 59), s)


def test_window_wraps_midnight():
    s = proactive.ProactiveSettings(
        enabled=True, window_start="22:00", window_end="02:00"
    )
    assert proactive.in_window(at(23), s)
    assert proactive.in_window(at(1), s)
    assert not proactive.in_window(at(3), s)


def _fire_kwargs(**over):
    base = dict(
        settings=proactive.ProactiveSettings(
            enabled=True, window_start="09:00", window_end="22:00"
        ),
        now=at(12),
        last_activity_at=at(10),
        last_proactive_at=None,
        proactive_today=0,
        browser_connected=True,
    )
    base.update(over)
    return base


def test_should_fire_guardrails():
    assert proactive.should_fire(**_fire_kwargs()) == (True, "ok")

    off = proactive.ProactiveSettings(enabled=False)
    assert proactive.should_fire(**_fire_kwargs(settings=off)) == (
        False,
        "disabled",
    )
    assert proactive.should_fire(**_fire_kwargs(now=at(23))) == (
        False,
        "outside_window",
    )
    assert proactive.should_fire(
        **_fire_kwargs(browser_connected=False)
    ) == (False, "no_browser")
    assert proactive.should_fire(**_fire_kwargs(voice_call_active=True)) == (
        False,
        "voice_call",
    )
    assert proactive.should_fire(
        **_fire_kwargs(exchange_in_progress=True)
    ) == (False, "exchange_active")
    assert proactive.should_fire(**_fire_kwargs(proactive_today=3)) == (
        False,
        "daily_cap",
    )
    assert proactive.should_fire(
        **_fire_kwargs(last_activity_at=at(11, 45))
    ) == (False, "idle_floor")
    assert proactive.should_fire(
        **_fire_kwargs(last_proactive_at=at(11, 30))
    ) == (False, "min_gap")


def test_no_activity_history_fires_idle_gate():
    # A brand-new companion has no activity: the idle floor cannot
    # block, the scheduler's own cadence gate suppresses it instead.
    assert proactive.should_fire(
        **_fire_kwargs(last_activity_at=None)
    ) == (True, "ok")


# ---- parser / clamp ------------------------------------------------------


def test_parse_structured_wrapped_and_plain():
    assert proactive.parse_proactive_reply(
        '{"message": "hi", "next_check_in_minutes": 90, "reason": "r"}'
    ) == ("hi", 90, "r")

    assert proactive.parse_proactive_reply(
        'Sure!\n{"message": "hi", "next_check_in_minutes": 90}\nDone.'
    ) == ("hi", 90, "")

    assert proactive.parse_proactive_reply("just talking") == (
        "just talking",
        None,
        "",
    )
    assert proactive.parse_proactive_reply("") == (None, None, "")
    assert proactive.parse_proactive_reply(None) == (None, None, "")


def test_clamp_bounds():
    s = proactive.ProactiveSettings()
    assert proactive.clamp_delay_minutes(5, s) == 30
    assert proactive.clamp_delay_minutes(99999, s) == 1440
    assert proactive.clamp_delay_minutes("60", s) == 60
    assert proactive.clamp_delay_minutes("soon", s) is None
    assert proactive.clamp_delay_minutes(None, s) is None


# ---- store ---------------------------------------------------------------


def test_store_companion_only_exchange_and_stats():
    with tempfile.TemporaryDirectory() as tmp:
        store = RuntimeConversationStore(os.path.join(tmp, "rt.db"))

        rec = store.append_companion_message(
            "thinking of you", source="proactive", kind="proactive"
        )
        assert rec.messages[0].role == "companion"
        assert rec.kind == "proactive"

        last, count = store.proactive_stats(
            day_key=datetime.now().strftime("%Y-%m-%d")
        )
        assert last is not None and count == 1
        assert store.proactive_stats(day_key="1999-01-01") == (last, 0)

        begun = store.begin_exchange("hi", source="text", kind="turn")
        assert store.has_exchange_in_progress()
        with pytest.raises(Exception):
            store.append_companion_message(
                "nope", source="proactive", kind="proactive"
            )
        store.interrupt_exchange(begun.exchange_id)
        assert not store.has_exchange_in_progress()


# ---- scheduler -------------------------------------------------------------


class FakeSession:
    def __init__(self, store):
        self.runtime_store = store
        self.appended = []

    def append_proactive_message(self, text, completed_at=None):
        rec = self.runtime_store.append_companion_message(
            text,
            source="proactive",
            kind="proactive",
            completed_at=completed_at,
        )
        self.appended.append(rec)
        return rec


@pytest.fixture()
def sched_env(monkeypatch):
    tmp = tempfile.mkdtemp()
    store = RuntimeConversationStore(os.path.join(tmp, "rt.db"))
    data_dir = os.path.join(tmp, "data")
    os.makedirs(data_dir)

    proactive.save_settings(
        data_dir,
        proactive.ProactiveSettings(
            enabled=True,
            window_start="00:00",
            window_end="23:59",
            initiative="high",
            min_idle_minutes=30,
        ),
    )

    session = FakeSession(store)
    replies = []

    def generate(text, *, turn_guidance=None, runtime_store=None):
        reply = replies.pop(0) if replies else (
            '{"message": "hello there", "next_check_in_minutes": 45}'
        )
        return reply, ""

    sched = ProactiveScheduler(
        session=session,
        companion=type("C", (), {"data_dir": data_dir})(),
        generate=generate,
    )
    sched._speak = lambda *a: None
    sched._probe_cadence = lambda *a: None

    monkeypatch.setattr(events, "has_subscribers", lambda: True)

    # seed a real conversation two hours before the test clock
    base = at(8)
    begun = store.begin_exchange(
        "hi", source="text", kind="conversation", created_at=base
    )
    store.complete_exchange(
        begun.exchange_id, "hey", kind="conversation", completed_at=base
    )

    return sched, store, session, replies


def test_scheduler_defers_without_browser(monkeypatch, sched_env):
    sched, store, session, _ = sched_env
    monkeypatch.setattr(events, "has_subscribers", lambda: False)
    assert sched.tick(now=at(10)) == "no_browser"
    assert session.appended == []


def test_scheduler_fires_after_idle_gap(sched_env):
    sched, store, session, _ = sched_env
    assert sched.tick(now=at(10)) == "fired"
    assert session.appended[-1].messages[0].text == "hello there"
    # immediate re-tick: min gap blocks
    assert sched.tick(now=at(10, 1)) == "min_gap"


def test_scheduler_no_history_never_fires(sched_env):
    # A brand-new companion: the seeded greeting already covers first
    # contact, so the cadence gate suppresses proactive messages until
    # a real exchange exists.
    sched, store, session, _ = sched_env
    fresh = RuntimeConversationStore(
        os.path.join(tempfile.mkdtemp(), "rt.db")
    )
    sched._session = FakeSession(fresh)
    assert sched.tick(now=at(10)) == "not_yet"
    assert session.appended == []


def test_scheduler_honours_proposal_then_caps(sched_env):
    sched, store, session, replies = sched_env
    replies.append('{"message": "one", "next_check_in_minutes": 45}')
    assert sched.tick(now=at(10)) == "fired"

    # proposal says 45 min: not yet at +30, fires at +46
    assert sched.tick(now=at(10, 30)) == "min_gap"
    assert sched.tick(now=at(10, 46)) == "fired"

    # daily cap (3): burn the third, fourth must refuse
    replies.append('{"message": "two", "next_check_in_minutes": 45}')
    assert sched.tick(now=at(11, 32)) == "fired"
    assert sched.tick(now=at(12, 18)) == "daily_cap"


def test_proposal_goes_stale_when_user_writes(sched_env):
    sched, store, session, replies = sched_env
    replies.append('{"message": "one", "next_check_in_minutes": 45}')
    assert sched.tick(now=at(10)) == "fired"

    # user writes at 10:10 -> proposal (based on the 10:00 fire) is
    # stale; the initiative gap from the newest activity governs.
    begun = store.begin_exchange(
        "user msg", source="text", kind="conversation",
        created_at=at(10, 10),
    )
    store.complete_exchange(
        begun.exchange_id, "reply", kind="conversation",
        completed_at=at(10, 10),
    )

    # 10:30: idle floor (user wrote 10:10) trips first
    assert sched.tick(now=at(10, 30)) == "idle_floor"
    # 10:50: idle + min_gap pass; proposal is stale so the initiative
    # gap from the user's 10:10 message governs: due at 10:55
    assert sched.tick(now=at(10, 50)) == "not_yet"
    assert sched.tick(now=at(10, 56)) == "fired"


def test_fixed_slot_fires_outside_window(sched_env):
    sched, store, session, replies = sched_env
    proactive.save_settings(
        sched._companion.data_dir,
        proactive.ProactiveSettings(
            enabled=True,
            window_start="12:00",
            window_end="13:00",
            initiative="low",
            min_idle_minutes=30,
            fixed_times=[{"time": "21:00", "prompt": "ask about the game"}],
        ),
    )
    replies.append('{"message": "game time?", "next_check_in_minutes": 60}')

    assert sched.tick(now=at(21, 5)) == "fired"
    assert session.appended[-1].messages[0].text == "game time?"
    # consumed for the day: back to window rules
    assert sched.tick(now=at(21, 30)) == "outside_window"
