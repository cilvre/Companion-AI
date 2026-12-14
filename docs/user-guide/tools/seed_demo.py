"""Seed Nora's runtime.db with a curated demo conversation.

Deterministic content (no model calls): a work-day chat between
the operator and Nora including office gossip, plus one proactive
(companion-initiated) message so the badge is visible.
"""
from datetime import datetime, timedelta, timezone
from app.runtime_conversation import RuntimeConversationStore

RUNTIME_DB = "/root/.local/share/companion-ai/companions/nora/runtime.db"
store = RuntimeConversationStore(RUNTIME_DB)

now = datetime.now(timezone.utc)

def at(minutes_ago):
    return now - timedelta(minutes=minutes_ago)

# (user_text, companion_text, minutes_ago)
turns = [
    ("Morning! Did you see the email from Derek about the Friday deadline?",
     "Morning! Yes, and before you ask - no, he did not run it past the client first. Classic Derek.", 52),
    ("Ha, figures. Marcus looked personally attacked in standup though.",
     "Marcus looked like he swallowed something sour. I thought he was going to say something, but he just kept nodding. Very passive-aggressive nodding.", 47),
    ("Did he actually finish the API docs or was that also a lie?",
     "Half finished. I saw his branch - the auth section is still TODO. Don't quote me, but Priya says he's been leaving at four every day this week.", 41),
    ("That tracks. Anyway, my 10am got moved again, so my morning is shredded.",
     "Again? That's the third time this week. Want me to keep an eye out for where it lands this time?", 36),
    ("Please. And remind me to eat something, I've had nothing but coffee.",
     "On it. You sound like every deadline week of your life. Sandwich at noon, non-negotiable.", 31),
    ("Yes ma'am. How's your side of the chaos?",
     "Quiet, suspiciously so. Which in this office means someone big is about to drop something on all of us. I'm keeping my desk clear.", 26),
]

for user_text, companion_text, mins in turns:
    ex = store.begin_exchange(user_text, source="text", created_at=at(mins))
    store.complete_exchange(ex.exchange_id, companion_text, completed_at=at(mins - 1))

# Proactive message: Nora reached out on her own (badge shows in UI).
store.append_companion_message(
    "Hey - Derek just closed the Friday deadline thread with 'per my last email.' "
    "The whole office heard him sigh. You alive over there?",
    source="proactive", kind="conversation", completed_at=at(14),
)

print("seeded", len(turns), "turns + 1 proactive")
