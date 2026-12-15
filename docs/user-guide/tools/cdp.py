"""Minimal Chrome DevTools Protocol driver for guide screenshots.

Launches headless Chrome with fake media devices, drives the app
with clicks/typing, and saves PNG screenshots.
"""
import base64, json, os, subprocess, sys, time, urllib.request
import websocket

PORT = 9223
OUT = os.path.join(os.path.dirname(__file__), "..", "shots")

class Chrome:
    def __init__(self, window=(1440, 900)):
        self.proc = subprocess.Popen([
            "google-chrome", "--headless=new", "--no-sandbox",
            "--disable-gpu", "--ignore-certificate-errors",
            "--use-fake-ui-for-media-stream",
            "--use-fake-device-for-media-stream",
            "--allow-running-insecure-content",
            f"--remote-debugging-port={PORT}",
            f"--window-size={window[0]},{window[1]}",
            "--user-data-dir=/tmp/guide-chrome-profile",
            "about:blank",
        ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.msg_id = 0
        for _ in range(60):
            try:
                tabs = json.load(urllib.request.urlopen(
                    f"http://127.0.0.1:{PORT}/json", timeout=2))
                page = next(t for t in tabs if t["type"] == "page")
                break
            except Exception:
                time.sleep(0.5)
        else:
            raise RuntimeError("chrome did not come up")
        self.ws = websocket.WebSocket()
        self.ws.connect(page["webSocketDebuggerUrl"], max_size=None)

    def close(self):
        try:
            self.ws.close()
        except Exception:
            pass
        self.proc.terminate()
        self.proc.wait(timeout=10)

    def send(self, method, params=None):
        self.msg_id += 1
        payload = {"id": self.msg_id, "method": method, "params": params or {}}
        self.ws.send(json.dumps(payload))
        while True:
            reply = json.loads(self.ws.recv())
            if reply.get("id") == self.msg_id:
                if "error" in reply:
                    raise RuntimeError(f"{method}: {reply['error']}")
                return reply.get("result", {})

    def navigate(self, url, settle=3.0):
        self.send("Page.navigate", {"url": url})
        time.sleep(settle)

    def js(self, expr):
        r = self.send("Runtime.evaluate",
                      {"expression": expr, "returnByValue": True,
                       "awaitPromise": True})
        return r.get("result", {}).get("value")

    def click(self, selector):
        return self.js(
            "(() => { const el = document.querySelector(%r);"
            " if (!el) return 'missing'; el.click(); return 'ok'; })()" % selector)

    def fill(self, selector, text):
        return self.js(
            "(() => { const el = document.querySelector(%r);"
            " if (!el) return 'missing';"
            " el.focus(); el.value = %r;"
            " el.dispatchEvent(new Event('input', {bubbles:true}));"
            " return 'ok'; })()" % (selector, text))

    def shot(self, name, full=False):
        params = {"format": "png"}
        if full:
            params["captureBeyondViewport"] = True
        r = self.send("Page.captureScreenshot", params)
        path = os.path.join(OUT, name)
        with open(path, "wb") as fh:
            fh.write(base64.b64decode(r["data"]))
        print("shot", name, flush=True)

    def set_mobile(self, w=390, h=844):
        self.send("Emulation.setDeviceMetricsOverride",
                  {"width": w, "height": h, "deviceScaleFactor": 2,
                   "mobile": True})

    def clear_mobile(self):
        self.send("Emulation.clearDeviceMetricsOverride")

    def set_viewport(self, w, h):
        """Force the viewport size (window-size flags are unreliable headless)."""
        self.send("Emulation.setDeviceMetricsOverride",
                  {"width": w, "height": h, "deviceScaleFactor": 1,
                   "mobile": False})

def shot_clip(chrome, name, selector, pad=40, scale=2):
    """Screenshot a tight region around an element, zoomed."""
    import time as _t
    box = chrome.js(
        "(() => { const el = document.querySelector(%r);"
        " if (!el) return null;"
        " el.scrollIntoView({block:'center'});"
        " return 1; })()" % selector)
    if not box:
        print("clip missing:", selector)
        return
    _t.sleep(0.5)
    box = chrome.js(
        "(() => { const el = document.querySelector(%r);"
        " const r = el.getBoundingClientRect();"
        " return {x:r.x, y:r.y, w:r.width, h:r.height}; })()" % selector)
    r = chrome.send("Page.captureScreenshot", {
        "format": "png",
        "captureBeyondViewport": True,
        "clip": {"x": max(0, box["x"] - pad), "y": max(0, box["y"] - pad),
                 "width": box["w"] + 2 * pad, "height": box["h"] + 2 * pad,
                 "scale": scale},
    })
    import base64 as _b, os as _o
    path = _o.path.join(_o.path.dirname(__file__), "..", "shots", name)
    open(path, "wb").write(_b.b64decode(r["data"]))
    print("shot", name, "(clip)")
