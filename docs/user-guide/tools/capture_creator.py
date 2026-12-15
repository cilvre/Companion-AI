"""Capture the companion Creator flow for the guide."""
import sys, time
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from cdp import Chrome

BASE = "https://127.0.0.1:8765"

c = Chrome()
try:
    c.set_viewport(1440, 1000)
    c.navigate(BASE + "/", settle=4)
    # start a creator draft the same way the "Meet someone new" card does
    started = c.js("""(async () => {
        const r = await fetch('/api/creator/start', {method: 'POST'});
        const p = await r.json();
        return r.ok ? 'ok' : ('err:' + (p.error || r.status));
    })()""")
    print("start:", started)
    c.navigate(BASE + "/creator", settle=6)
    print("walkthrough:", c.js("(() => { const t = document.querySelector('#creator-walkthrough-title'); return t ? t.textContent.trim() : 'NONE'; })()"))

    # 1. creator walkthrough intro
    c.shot("16-creator-intro.png")

    # 2. first question (dismiss walkthrough)
    print("begin:", c.js(
        "(() => { const b = document.querySelector('#creator-walkthrough-begin');"
        " if (!b) return 'missing'; b.click(); return 'ok'; })()"))
    time.sleep(2.5)
    print("stage:", c.js("(() => { const t = document.querySelector('#creator-stage-title'); return t ? t.textContent.trim() : 'NONE'; })()"))
    print("first q:", c.js("(() => { const t = document.querySelector('#creator-questions'); return t ? t.textContent.replace(/\\s+/g,' ').trim().slice(0,80) : 'none'; })()"))
    c.shot("17-creator-question.png")
finally:
    c.close()
print("done")
