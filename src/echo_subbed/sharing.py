"""Let other people on the same network read the subtitles in their browser.

Off unless the app is started with --share. Viewers type an access code once,
then get a read-only page: they cannot change modes, voice, models or terms, and
the settings endpoints stay closed to them.
"""

from __future__ import annotations

import hashlib
import secrets
import socket
import time

LOCAL_HOSTS = {"127.0.0.1", "::1", "localhost", "testclient"}
COOKIE = "echo_subbed_viewer"
MAX_TRIES, LOCKOUT_S = 8, 60.0


def is_local(host: str | None) -> bool:
    return host in LOCAL_HOSTS


def new_code() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def lan_address() -> str | None:
    """This Mac's address on the local network (no packet is sent)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return None
    finally:
        s.close()


class Access:
    """Decides what a browser may do. code=None means sharing is off."""

    def __init__(self, code: str | None = None, clock=time.monotonic):
        self.code = code
        self._token = hashlib.sha256(f"echo-subbed:{code}:{secrets.token_hex(16)}".encode()).hexdigest() if code else None
        self._clock = clock
        self._tries: dict[str, tuple[int, float]] = {}  # host -> (wrong tries, time of the last)

    def may_view(self, host: str | None, cookies: dict) -> bool:
        if is_local(host):
            return True
        return bool(self._token) and secrets.compare_digest(cookies.get(COOKIE, ""), self._token)

    def may_control(self, host: str | None) -> bool:
        """Only the Mac running the app changes anything."""
        return is_local(host)

    def join(self, host: str, code: str) -> str | None:
        """Returns the cookie value for a correct code, None otherwise."""
        if not self.code:
            return None
        tries, last = self._tries.get(host, (0, 0.0))
        if tries >= MAX_TRIES and self._clock() - last < LOCKOUT_S:
            return None
        if secrets.compare_digest(str(code).strip(), self.code):
            self._tries.pop(host, None)
            return self._token
        self._tries[host] = ((tries if self._clock() - last < LOCKOUT_S else 0) + 1, self._clock())
        return None


JOIN_PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Echo-subbed</title>
<style>
  body { margin: 0; min-height: 100vh; display: grid; place-items: center; background: #0e1116; color: #f2f4f7;
         font-family: "Hiragino Sans", "PingFang TC", system-ui, sans-serif; }
  form { width: min(340px, 90vw); display: grid; gap: 14px; }
  h1 { font-size: 20px; margin: 0; } p { margin: 0; color: #94a0b2; font-size: 14px; line-height: 1.6; }
  input { font: inherit; font-size: 28px; letter-spacing: .3em; text-align: center; padding: 12px; border-radius: 8px;
          border: 1px solid #2a3240; background: #161b22; color: inherit; }
  button { font: inherit; font-weight: 600; padding: 12px; border-radius: 8px; border: 0; background: #ffd166; color: #1a1400; cursor: pointer; }
  :focus-visible { outline: 2px solid #ffd166; outline-offset: 2px; }
  #err { color: #f85149; min-height: 1.6em; }
</style></head>
<body><form id="f">
  <h1>Echo-subbed</h1>
  <p>Enter the access code shown on the presenter's screen.<br>発表者の画面に表示されたコードを入力してください。<br>請輸入主講者畫面上的代碼。</p>
  <label for="code" hidden>Access code</label>
  <input id="code" inputmode="numeric" autocomplete="one-time-code" maxlength="6" autofocus aria-label="Access code">
  <button>View subtitles</button>
  <p id="err" role="alert"></p>
</form>
<script>
document.getElementById("f").onsubmit = async e => {
  e.preventDefault();
  const res = await fetch("/join", { method: "POST", headers: { "Content-Type": "application/json" },
                                    body: JSON.stringify({ code: document.getElementById("code").value }) });
  if (res.ok) location.replace("/");
  else document.getElementById("err").textContent = res.status === 429 ? "Too many tries. Wait a minute." : "That code is not right.";
};
</script></body></html>
"""
