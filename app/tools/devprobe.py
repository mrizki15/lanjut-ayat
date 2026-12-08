"""Drive Chrome on the emulator over adb-forwarded CDP and measure the 360dp layout."""
import json, sys, urllib.request
from websockets.sync.client import connect

PORT = 9223


def targets():
    with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json") as r:
        return json.load(r)


def page():
    for t in targets():
        if t.get("type") == "page" and "sambung" in t.get("url", ""):
            return t
    for t in targets():
        if t.get("type") == "page":
            return t
    raise SystemExit("no page target")


class CDP:
    def __init__(self, url):
        self.ws = connect(url, max_size=64 * 1024 * 1024)
        self.n = 0

    def call(self, method, **params):
        self.n += 1
        self.ws.send(json.dumps({"id": self.n, "method": method, "params": params}))
        while True:
            msg = json.loads(self.ws.recv())
            if msg.get("id") == self.n:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error']}")
                return msg.get("result", {})

    def js(self, expr):
        r = self.call("Runtime.evaluate", expression=expr, returnByValue=True, awaitPromise=True)
        if r.get("exceptionDetails"):
            raise RuntimeError(r["exceptionDetails"].get("text"))
        return r["result"].get("value")


MEASURE = """(() => {
  const box = e => e.getBoundingClientRect();
  const clipped = e => { const t = e.querySelector('.text'); const tb = box(t), bb = box(e);
    return !(tb.top >= bb.top - .5 && tb.bottom <= bb.bottom + .5 && tb.left >= bb.left - .5 && tb.right <= bb.right + .5); };
  const opts = [...document.querySelectorAll('.option')];
  return {
    innerH: innerHeight, innerW: innerWidth, scrollH: document.documentElement.scrollHeight,
    scrolls: document.documentElement.scrollHeight > innerHeight + 1,
    qText: document.getElementById('fragment').textContent,
    options: opts.map(o => ({text: o.querySelector('.text').textContent, h: Math.round(box(o).height), clipped: clipped(o)})),
    footBottom: Math.round(box(document.querySelector('.foot')).bottom),
    creditVisible: box(document.querySelector('.credit')).bottom <= innerHeight + .5
  };
})()"""

FEEDBACK = """(() => {
  const box = e => e.getBoundingClientRect();
  const fb = document.getElementById('feedback');
  return {
    innerH: innerHeight, scrollH: document.documentElement.scrollHeight,
    scrolls: document.documentElement.scrollHeight > innerHeight + 1,
    fbH: Math.round(box(fb).height), fbBottom: Math.round(box(fb).bottom),
    footTop: Math.round(box(document.querySelector('.foot')).top),
    footBottom: Math.round(box(document.querySelector('.foot')).bottom),
    reportVisible: box(document.getElementById('report')).bottom <= innerHeight + .5,
    lines: [...fb.querySelectorAll('.answer-line .ar')].map(e => e.textContent.length),
    verdict: fb.querySelector('.verdict').textContent
  };
})()"""

if __name__ == "__main__":
    t = page()
    c = CDP(t["webSocketDebuggerUrl"])
    print("url", t["url"])
    print("QUESTION", json.dumps(c.js(MEASURE), ensure_ascii=False))
    c.js("""(() => { const b = [...document.querySelectorAll('.option')].find(o => o.querySelector('.text').textContent.trim().startsWith('\\u0641\\u0650\\u064a\\u0647\\u064e\\u0627'));
               (b || document.querySelector('.option')).click(); return !!b; })()""")
    print("FEEDBACK", json.dumps(c.js(FEEDBACK), ensure_ascii=False))
