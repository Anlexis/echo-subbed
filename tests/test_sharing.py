from fastapi.testclient import TestClient

from echo_subbed.server import Hub, create_app
from echo_subbed.sharing import COOKIE, Access, is_local, new_code

REMOTE = ("192.168.1.50", 50000)


class Engine:
    def __init__(self):
        self.modes = []

    def start(self):
        pass

    def set_mode(self, mode, channel="mic"):
        self.modes.append(mode)


def test_code_and_local_hosts():
    assert len(new_code()) == 6 and new_code().isdigit()
    assert is_local("127.0.0.1") and is_local("::1") and not is_local("192.168.1.50") and not is_local(None)


def test_without_share_only_this_mac_gets_in():
    app = create_app(Hub(), Engine())
    with TestClient(app, client=REMOTE) as remote:
        assert remote.get("/").status_code == 403
        assert remote.get("/api/share").status_code == 403
        assert remote.post("/join", json={"code": "000000"}).status_code == 403
    with TestClient(app) as local:
        assert "Echo-subbed" in local.get("/").text
        assert local.get("/api/share").json()["on"] is False


def test_viewer_joins_with_the_code_and_can_only_watch():
    hub, engine = Hub(), Engine()
    access = Access("123456")
    app = create_app(hub, engine, access, "http://192.168.1.2:8765")
    with TestClient(app, client=REMOTE) as remote:
        assert "access code" in remote.get("/").text.lower()  # the join page, not the subtitles
        assert remote.post("/join", json={"code": "999999"}).status_code == 403
        assert remote.post("/join", json={"code": " 123456 "}).status_code == 200
        assert "Settings" in remote.get("/").text  # the real page now
        assert remote.get("/api/settings").status_code == 403  # still no settings
        assert remote.put("/api/terms", json={"terms": []}).status_code == 403
        with remote.websocket_connect("/ws") as ws:
            assert ws.receive_json() == {"type": "role", "viewer": True}
            assert ws.receive_json()["type"] == "status"
            assert ws.receive_json()["type"] == "history"
            assert hub.viewers == 1
            ws.send_json({"type": "mode", "mode": "ja"})  # ignored
            ws.send_json({"type": "voice", "on": True})
    assert engine.modes == [] and hub.viewers == 0
    with TestClient(app) as local:
        info = local.get("/api/share").json()
        assert info == {"on": True, "url": "http://192.168.1.2:8765", "code": "123456", "viewers": 0}


def test_websocket_refuses_a_browser_without_the_cookie():
    app = create_app(Hub(), Engine(), Access("123456"))
    with TestClient(app, client=REMOTE) as remote:
        try:
            with remote.websocket_connect("/ws") as ws:
                ws.receive_json()
            assert False, "should have been refused"
        except Exception as exc:
            assert "4403" in repr(exc) or "disconnect" in repr(exc).lower()
        remote.cookies.set(COOKIE, "forged")
        assert "access code" in remote.get("/").text.lower()


def test_wrong_codes_lock_out_for_a_minute():
    now = [0.0]
    access = Access("123456", clock=lambda: now[0])
    for _ in range(8):
        assert access.join("10.0.0.9", "000000") is None
    assert access.join("10.0.0.9", "123456") is None  # locked, even with the right code
    assert access.join("10.0.0.7", "123456")  # other people are not affected
    now[0] = 61.0
    assert access.join("10.0.0.9", "123456")
