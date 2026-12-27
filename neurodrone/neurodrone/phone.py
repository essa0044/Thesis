"""What a test program says, on a phone: big letters, read aloud. For somebody who carries camera and Jetson and cannot read a laptop.

    screen = phone.attach()      # everything that is printed from now on still goes to the terminal, and to http://<Jetson>:8091

Phone and Jetson are in the same Wi-Fi (or the Jetson is in the phone's hotspot). Only text goes out, nothing can be ordered from the phone. Only for tests
that are carried by hand: before a real flight the Wi-Fi goes off."""
import json
import re
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Optional

SAID = re.compile(r"^(>>+ |BLOCKED|RESULT|ARRIVED|NOT FOUND|STOPPED|NO GO|COVER|take your HAND|\[\w[\w ]*\] \d+ s, )")


def important(line: str) -> Optional[str]:
    """The text to be read aloud, or None: status lines, tables."""
    t = line.replace("\a", "").strip()
    return re.sub(r"^>>+ ", "", t) if SAID.match(t) else None


class PhoneScreen:
    def __init__(self, port: int):
        self.n, self.said, self.small, self._lock = 0, "", "", threading.Lock()
        screen = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                body, kind = {"/": (PAGE, "text/html; charset=utf-8"), "/now": (screen.now(), "application/json")}.get(self.path, (None, None))
                if body is None:
                    return self.send_error(404)
                b = body.encode()
                self.send_response(200)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                try:
                    self.wfile.write(b)
                except OSError:
                    pass  # the phone has gone

        class Server(ThreadingHTTPServer):
            daemon_threads, allow_reuse_address = True, sys.platform != "win32"
        self.server = Server(("0.0.0.0", port), H)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def line(self, text: str) -> None:
        t = important(text)
        with self._lock:
            if t is not None:
                self.n, self.said = self.n + 1, t
            elif text.strip():
                self.small = text.strip()[:160]

    def now(self) -> str:
        with self._lock:
            return json.dumps(dict(n=self.n, say=self.said, small=self.small))

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


class _Tee:
    """Stands in for sys.stdout: writes there, and gives every complete line to the phone."""

    def __init__(self, out, screen: PhoneScreen):
        self._out, self._screen, self._rest, self._lock = out, screen, "", threading.Lock()

    def write(self, text: str) -> int:
        n = self._out.write(text)
        with self._lock:
            *lines, self._rest = (self._rest + text).split("\n")
        for x in lines:
            self._screen.line(x)
        return n

    def __getattr__(self, name):
        return getattr(self._out, name)


def addresses():
    """The Jetson's own addresses without those of Docker and of the USB cable."""
    try:
        got = subprocess.run(["hostname", "-I"], capture_output=True, text=True, timeout=2).stdout.split()
    except (OSError, subprocess.TimeoutExpired):
        got = []
    return [x for x in got if ":" not in x and not x.startswith(("172.17.", "192.168.55."))]


def attach(port: int = 8091) -> Optional[PhoneScreen]:
    try:
        s = PhoneScreen(port)
    except OSError as e:
        print(f"no phone display: port {port} is in use ({e.strerror}); the test goes on without it", flush=True)
        return None
    print("PHONE: open " + " or ".join(f"http://{x}:{s.port}" for x in addresses() or ["<the Jetson's address>"]) + " in the phone's browser and press START", flush=True)
    sys.stdout = _Tee(sys.stdout, s)
    return s


PAGE = """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>NeuroDrone</title>
<style>
html,body{margin:0;height:100%;font-family:system-ui,sans-serif;color:#fff;background:#1c2733;transition:background .15s}
body{display:flex;flex-direction:column;justify-content:center;text-align:center}
#big{font-size:clamp(34px,12vw,110px);font-weight:700;line-height:1.12;padding:0 5vw;overflow-wrap:break-word}
#why{font-size:clamp(16px,4.5vw,30px);opacity:.85;padding:3vh 6vw 0}
#small{position:fixed;bottom:0;left:0;right:0;font-size:14px;opacity:.6;padding:10px;overflow-wrap:anywhere}
button{font-size:34px;font-weight:700;padding:28px 46px;margin:auto;border:0;border-radius:18px;background:#fff;color:#1c2733}
.stop{background:#b3141c}.go{background:#136f3a}.turn{background:#8a5a00}.end{background:#0b4fa8}
</style><body><button id="start">START</button><div id="big" hidden></div><div id="why"></div><div id="small"></div>
<script>
const $ = id => document.getElementById(id), END = /^(ARRIVED|RESULT|NOT FOUND|STOPPED|NO GO)/;
let last = 0, words = "", at = 0, ok = 0, lost = false, shown = "";
function kind(t){ return /^(STOP|BLOCKED|NO CONNECTION)\\b/.test(t) ? "stop" : END.test(t) ? "end" : /^turn/.test(t) ? "turn" : /^walk/.test(t) ? "go" : ""; }
function say(t){
  const w = t.replace(/[-+\\d.,]+/g, "").trim(), now = Date.now();
  if (w === words && now - at < 4000) return;            // the same order again: not more often than every 4 s
  words = w; at = now;
  const u = new SpeechSynthesisUtterance(t.replace(/(\\d) m\\b/g, "$1 metres")); u.lang = "en-US"; u.rate = 1.1;
  speechSynthesis.cancel(); speechSynthesis.speak(u);    // the newest order wins
}
function show(t){
  const m = t.match(/^([^(;]*)[(;]?(.*?)\\)?$/), big = END.test(t) ? t.split(/[:;]/)[0] : m[1].trim();
  $("big").textContent = big || t; $("why").textContent = END.test(t) ? t.slice(big.length).replace(/^[:; ]+/, "") : m[2];
  document.body.className = kind(t);
  if (kind(t) === "stop" && navigator.vibrate) navigator.vibrate(300);
  shown = t; say(big || t);
}
async function look(){
  try {
    const c = new AbortController(), to = setTimeout(() => c.abort(), 1000);
    const x = await (await fetch("/now", {cache: "no-store", signal: c.signal})).json(); clearTimeout(to);
    ok = Date.now();
    if (x.n !== last || lost) { last = x.n; lost = false; if (x.say) show(x.say); }
    $("small").textContent = x.small;
  } catch (e) {
    if (Date.now() - ok > 1500 && !lost && !END.test(shown)) { lost = true; show("NO CONNECTION, stand still"); }
  }
  setTimeout(look, 150);
}
$("start").onclick = () => { $("start").remove(); $("big").hidden = false; ok = Date.now(); $("big").textContent = "ready"; say("ready"); look(); };
</script></body></html>
"""
