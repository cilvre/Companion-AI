"""Seed Nora's runtime.db with a curated demo conversation.

Deterministic content (no model calls). Continuity rule: Nora can
only know what the operator tells her (or what she plausibly heard FROM
him) - she has no eyes on his office. the operator brings the gossip;
she reacts, teases, and remembers.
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
    ("Morning! Derek just emailed that the whole project needs to be done by Friday. Like he had anything to do with planning it.",
     "Morning! Classic Derek - arriving at the deadline fashionably late and calling it leadership. Did he at least run it past the client first?", 52),
    ("No, that's the best part. And Marcus took it personally in standup, as if Derek was talking to him.",
     "Marcus does have a gift for volunteering for things nobody assigned him. What did he say?", 47),
    ("Nothing! Just sat there nodding. The passive-aggressive kind.",
     "The most eloquent kind of nod. I'd be worried if he said nothing for a whole week, but one meeting of nodding is just office weather.", 41),
    ("He also claims the API docs are done. I've seen his branch, the auth section is pure TODO.",
     "Oh, so we're doing fiction this week. First Derek's planning, now Marcus's documentation. What are you going to do about it?", 36),
    ("Nothing, my own 10am got moved again so my morning is shredded. And I've had nothing but coffee, remind me to eat.",
     "Two things I can actually help with: I'll keep an eye out for where that meeting lands, and sandwich at noon, non-negotiable. You sound like every deadline week of your life.", 31),
    ("Yes ma'am. It's weirdly quiet here today though. Almost suspicious.",
     "Quiet before the storm, statistically speaking. Keep your desk clear and your sandwich close.", 26),
]

for user_text, companion_text, mins in turns:
    ex = store.begin_exchange(user_text, source="text", created_at=at(mins))
    store.complete_exchange(ex.exchange_id, companion_text, completed_at=at(mins - 1))

# Proactive message: Nora reaching out on her own - only references
# things the operator told her earlier.
store.append_companion_message(
    "Hey - did that rescheduled 10am ever actually happen? You've been on my mind all afternoon. If it went badly I'm available for grievances.",
    source="proactive", kind="conversation", completed_at=at(14),
)

print("seeded", len(turns), "turns + 1 proactive")
