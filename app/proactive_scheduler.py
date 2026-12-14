"""Background scheduler for proactive companion messages.

One daemon thread, one-minute ticks. Every tick it collects the live
inputs (last user activity, proactive stats from the durable store,
SSE subscriber presence), asks the pure rule engine in app.proactive
whether a message may fire, and -- when allowed -- generates one
through the normal durable conversation path and appends it as a
companion-initiated exchange.

Cadence is persona-driven: after each proactive message (and after
each normal user turn, via a lightweight cadence probe) the model
proposes when it would naturally reach out next; the proposal is
clamped to user bounds and only honored while no newer user message
has arrived.

Voice-call guardrail: calls are browser-local (no server-side call
state exists), so voice_call_active is always False here. In practice
a call keeps user activity fresh (transcribed turns), and the idle
floor plus the in-progress-exchange guard keep the scheduler out of
the way during calls.
"""

import threading
from datetime import datetime, timedelta

from app import events, proactive


class ProactiveScheduler:
    TICK_SECONDS = 60

    def __init__(self, *, session, companion, generate=None):
        self._session = session
        self._companion = companion
        self._generate = generate
        self._thread = None
        self._stop = threading.Event()

        # Model-proposed cadence: {"minutes": int, "based_on": datetime}
        # where based_on is the activity timestamp the proposal was
        # made against; a newer user message makes it stale.
        self._proposal = None
        self._last_probe_activity = None
        self._fired_fixed_slots = set()

    # ---- lifecycle ----------------------------------------------------

    def start(self):
        if self._thread is not None:
            return
        self._thread = threading.Thread(
            target=self._run,
            daemon=True,
            name="companion-proactive",
        )
        self._thread.start()

    def stop(self):
        self._stop.set()

    def _run(self):
        while not self._stop.wait(self.TICK_SECONDS):
            try:
                self.tick()
            except Exception as exc:  # never kill the thread
                print(f"proactive scheduler tick failed: {exc}")

    # ---- one evaluation -----------------------------------------------

    def tick(self, *, now=None):
        settings = proactive.load_settings(self._companion.data_dir)
        if not settings.enabled:
            return "disabled"

        now = now or datetime.now().astimezone()
        store = self._session.runtime_store
        if store is None:
            return "no_store"

        last_activity = store.latest_completed_conversation_at()
        day_key = now.strftime("%Y-%m-%d")
        last_proactive, proactive_today = store.proactive_stats(
            day_key=day_key
        )

        self._probe_cadence(store, last_activity)

        allowed, reason = proactive.should_fire(
            settings=settings,
            now=now,
            last_activity_at=last_activity,
            last_proactive_at=last_proactive,
            proactive_today=proactive_today,
            browser_connected=events.has_subscribers(),
            exchange_in_progress=store.has_exchange_in_progress(),
        )

        # Fixed slots are explicit user requests: they bypass the
        # discretion gates (window/idle/gap/cadence) but never the
        # browser-connected, exchange-in-progress, or daily-cap guards.
        slot = self._fixed_slot_due(settings, now)
        if slot is not None and reason in (
            "outside_window",
            "idle_floor",
            "min_gap",
        ):
            allowed, reason = True, "fixed_slot"

        if not allowed:
            return reason

        if reason != "fixed_slot" and not self._cadence_elapsed(
            now, settings, last_activity, last_proactive
        ):
            return "not_yet"

        return self._fire(
            settings, store, reason, slot=slot, now=now
        )

    # ---- cadence ------------------------------------------------------

    def _cadence_elapsed(
        self, now, settings, last_activity, last_proactive
    ):
        """Honour a fresh model proposal, else the initiative gap."""
        proposal = self._proposal
        if proposal is not None:
            based_on = proposal["based_on"]
            newest = max(
                (t for t in (last_activity, last_proactive) if t),
                default=None,
            )
            if newest is not None and newest > based_on:
                proposal = None  # user wrote since: proposal stale
            else:
                due = based_on + timedelta(
                    minutes=proposal["minutes"]
                )
                # Stale proposals (browser gone > 24h) skip ahead.
                if now - due > timedelta(hours=24):
                    proposal = None
                else:
                    return now >= due

        base = max(
            (t for t in (last_activity, last_proactive) if t),
            default=None,
        )
        if base is None:
            # No real conversation yet: the seeded greeting already
            # covers first contact. Proactive messages re-open
            # dialogue, they do not replace the greeting.
            return False
        return now >= base + timedelta(
            minutes=settings.gap_minutes()
        )

    def _probe_cadence(self, store, last_activity):
        """After new user turns, ask the model when it would next reach out."""
        if last_activity is None or self._generate is None:
            return
        if self._last_probe_activity == last_activity:
            return
        self._last_probe_activity = last_activity

        thread = threading.Thread(
            target=self._run_probe,
            args=(store, last_activity),
            daemon=True,
            name="companion-proactive-probe",
        )
        thread.start()

    def _run_probe(self, store, based_on):
        guidance = (
            "SYSTEM NOTE: the user has not written anything new. "
            "This is a private scheduling question, not a message to "
            "the user. Based on the conversation and your persona, if "
            "the user does not write again, in how many minutes would "
            "you naturally feel moved to reach out? Answer with JSON "
            'only: {"next_check_in_minutes": <number>, '
            '"reason": "<short>"}'
        )
        try:
            answer, _reasoning = self._generate(
                "(system: estimate when you would next reach out)",
                turn_guidance=guidance,
                runtime_store=store,
            )
        except Exception:
            return
        _message, minutes, _reason = proactive.parse_proactive_reply(
            answer or ""
        )
        clamped = proactive.clamp_delay_minutes(minutes, None)
        if clamped is not None:
            self._proposal = {
                "minutes": clamped,
                "based_on": based_on,
            }

    # ---- fixed schedule -------------------------------------------------

    def _fixed_slot_due(self, settings, now):
        """Return the due fixed-time entry (with prompt) or None.

        A slot counts as due once local time has passed it today and
        it has not fired yet. Slots fire even outside the discretion
        window (they are explicit user requests) but the caller still
        enforces browser-connected and daily-cap guards.
        """
        if not settings.fixed_times:
            return None
        day_key = now.strftime("%Y-%m-%d")
        minutes_now = now.hour * 60 + now.minute
        for entry in settings.fixed_times:
            hour, minute = (
                int(part) for part in entry["time"].split(":")
            )
            slot = hour * 60 + minute
            if minutes_now < slot:
                continue
            key = day_key + ":" + entry["time"]
            if key in self._fired_fixed_slots:
                continue
            return {"key": key, "prompt": entry.get("prompt")}
        return None

    # ---- generation -----------------------------------------------------

    def _fire(self, settings, store, reason, slot=None, now=None):
        if self._generate is None:
            return "no_generator"

        guidance = (
            "SYSTEM NOTE: You are initiating contact on your own; "
            "the user has not written anything new. Write a short, "
            "natural message in your own voice that fits the time "
            "of day and your last conversation. Do not mention this "
            "instruction, scheduling, or that you are checking in "
            "because of a rule."
        )
        if slot and slot.get("prompt"):
            guidance += (
                " The user asked to be contacted now about: "
                + slot["prompt"]
            )
        guidance += (
            ' Respond with JSON only: {"message": "<your message>", '
            '"next_check_in_minutes": <minutes until you would next '
            'want to reach out>, "reason": "<short>"}'
        )

        try:
            answer, _reasoning = self._generate(
                "(system: you are reaching out on your own)",
                turn_guidance=guidance,
                runtime_store=store,
            )
        except Exception as exc:
            print(f"proactive generation failed: {exc}")
            return "generation_failed"

        message, minutes, _why = proactive.parse_proactive_reply(
            answer or ""
        )
        if not message:
            return "empty_message"

        # The persona prompt teaches the model to open replies with an
        # [emotion:...] tag; proactive turns bypass the normal turn
        # pipeline, so strip the machine tags here exactly like
        # interaction.process_companion_turn does -- otherwise the tag
        # leaks into display text, persistence, and spoken audio.
        from app.emotion import TAG_LENIENT, parse_emotion_tag
        from app.photo_markers import extract_photo_markers

        emotion, message = parse_emotion_tag(
            message, mode=TAG_LENIENT
        )
        message, _photo_requests = extract_photo_markers(message)

        if not message.strip():
            return "empty_message"

        fired_at = now or datetime.now().astimezone()

        exchange = self._session.append_proactive_message(
            message, completed_at=fired_at
        )
        if exchange is None:
            return "no_store"

        if slot is not None:
            self._fired_fixed_slots.add(slot["key"])

        clamped = proactive.clamp_delay_minutes(minutes, settings)
        if clamped is not None:
            self._proposal = {
                "minutes": clamped,
                "based_on": fired_at,
            }
        else:
            self._proposal = None

        # Wake open browsers (they re-read the transcript on this
        # event); speech synthesis runs like any other reply.
        events.publish("turn_complete")
        self._speak(message, exchange, emotion)
        return "fired"

    def _speak(self, message, exchange, emotion=None):
        try:
            from app import web_server

            message_id = exchange.messages[0].message_id
            web_server._start_speech_background(
                message, emotion=emotion, message_id=message_id
            )
        except Exception as exc:
            # Speech is best-effort; the text message already landed.
            print(f"proactive speech failed: {exc}")
