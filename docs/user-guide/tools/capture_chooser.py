"""Capture the companion chooser (main menu) states for the guide."""
import sys, time
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from cdp import Chrome, shot_clip

BASE = "https://127.0.0.1:8765"

c = Chrome()
try:
    c.set_viewport(1440, 1100)
    c.navigate(BASE + "/", settle=5)
    print("cards:", c.js("document.querySelectorAll('.chooser-card').length"))

    # 1. chooser main menu
    c.shot("11-chooser-menu.png")

    # 2. manage mode (export/delete buttons appear on cards)
    print("manage:", c.click("#chooser-manage"))
    time.sleep(1)
    c.shot("12-chooser-manage.png")

    # 3. export dialog
    print("export:", c.js(
        "(() => { const b = document.querySelector('.chooser-card-export');"
        " if (!b) return 'missing'; b.click(); return 'ok'; })()"))
    time.sleep(1)
    c.shot("13-chooser-export.png")
    c.js("document.querySelector('#bundle-export-cancel').click()")
    time.sleep(0.6)

    # 4. import dialog
    print("import:", c.click("#chooser-import"))
    time.sleep(1)
    c.shot("14-chooser-import.png")
    c.js("document.querySelector('#bundle-import-cancel') && document.querySelector('#bundle-import-cancel').click()")
    time.sleep(0.6)

    # 5. trash panel
    print("trash:", c.click("#chooser-trash-toggle"))
    time.sleep(0.8)
    c.shot("15-chooser-trash.png")
finally:
    c.close()
print("done")
