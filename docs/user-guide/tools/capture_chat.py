"""Capture the main chat UI states for the user guide."""
import sys, time
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from cdp import Chrome, shot_clip

BASE = "https://127.0.0.1:8765"

c = Chrome()
try:
    c.navigate(BASE + "/", settle=6)
    print("rows:", c.js("document.querySelectorAll('.message-row').length"))

    c.shot("01-chat-main.png")

    # proactive badge close-up (last companion message)
    shot_clip(c, "02-proactive-badge.png", ".proactive-badge", pad=60, scale=2)

    # history calendar open
    print("cal:", c.click("#history-cal-button"))
    time.sleep(1.2)
    c.shot("03-history-calendar.png")
    c.js("document.querySelector('#history-cal-button').click()")
    time.sleep(0.5)

    # history search with results
    print("search:", c.fill("#history-search-input", "Derek"))
    time.sleep(1.5)
    print("results:", c.js("document.querySelector('#history-search-results').children.length"))
    c.shot("04-history-search.png")
    c.fill("#history-search-input", "")
    time.sleep(0.5)

    # composer with text typed
    c.fill("#message-input", "Did Marcus ever find out who it was from?")
    time.sleep(0.4)
    shot_clip(c, "05-composer.png", "#message-form", pad=25, scale=1.5)
    c.fill("#message-input", "")

    # voice call active (retry once if the first attempt errors)
    live = ("listening", "thinking", "speaking", "muted")
    state = None
    for attempt in range(2):
        c.click("#voice-call-button")
        for _ in range(12):
            time.sleep(1)
            state = c.js("window.voiceCallController && window.voiceCallController.state")
            if state in live:
                break
        if state in live:
            time.sleep(1.5)
            c.shot("06-voice-call.png")
            c.click("#voice-call-button")
            time.sleep(1.5)
            break
        print("call attempt", attempt, "state:", state, "- retrying")
        time.sleep(2)

    # settings page
    c.navigate(BASE + "/settings", settle=5)
    print("settings title:", c.js("document.title"))
    c.shot("07-settings.png")

    # proactive ("Reaching out") card - must activate its settings tab first
    print("tab:", c.js(
        "(() => { const tabs = [...document.querySelectorAll('.settings-tab')];"
        " const t = tabs.find(b => b.textContent.trim() === 'Reaching out');"
        " if (!t) return 'missing'; t.click(); return 'ok'; })()"))
    time.sleep(0.8)
    shot_clip(c, "08-settings-proactive.png", "#proactive-settings-form .settings-card", pad=20, scale=1.5)

    # mobile portrait
    c.navigate(BASE + "/", settle=5)
    c.set_mobile()
    time.sleep(1.5)
    c.shot("09-mobile-chat.png")

    # mobile landscape
    c.set_mobile(844, 390)
    time.sleep(1.5)
    c.shot("10-mobile-landscape.png")
finally:
    c.close()
print("done")
