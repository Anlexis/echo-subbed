"""Echo-subbed.app: the same server, started by a double-click instead of a terminal.

The app has no window of its own. It puts an "Echo" item in the menu bar, serves
the subtitle page, and opens it in the browser. What the terminal version takes
as flags (meeting-app audio, sharing) is chosen from the menu and remembered.
Every command-line flag still works when the app's binary is run from a terminal.
"""

from __future__ import annotations

import logging
import os
import socket
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path

from . import paths
from . import settings as st

log = logging.getLogger("echo_subbed")
MEETING_APPS = {"Zoom": "zoom", "Microsoft Teams": "teams"}  # menu title -> --app value
MAX_LOG_BYTES = 5_000_000


def apply_saved_launch(args, saved: dict) -> None:
    """Menu choices from last time stand in for flags that were not given."""
    launch = saved.get("launch") or {}
    if args.app is None and launch.get("app"):
        args.app = str(launch["app"])
    if not args.share and launch.get("share"):
        args.share = True


def port_in_use(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.3)
        return s.connect_ex(("127.0.0.1", port)) == 0


def send_output_to_log() -> Path:
    """A double-clicked app has nowhere to print; keep it in ~/Library/Logs instead."""
    path = paths.log_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.stat().st_size > MAX_LOG_BYTES:
        path.replace(path.with_suffix(".old.log"))
    stream = open(path, "a", buffering=1, encoding="utf-8")
    sys.stdout = sys.stderr = stream
    logging.basicConfig(level=logging.INFO, stream=stream, format="%(asctime)s %(message)s",
                        datefmt="%Y-%m-%d %H:%M:%S")
    return path


def restart() -> None:
    """Start a fresh copy, then leave. Menu choices take effect this way."""
    if paths.frozen():
        bundle = Path(sys.executable).resolve().parents[2]  # Echo-subbed.app/Contents/MacOS/Echo-subbed
        subprocess.Popen(["/bin/sh", "-c", 'sleep 1; exec open -n "$0"', str(bundle)])
        os._exit(0)
    os.execv(sys.executable, [sys.executable, "-m", "echo_subbed.macapp", *sys.argv[1:]])


def main() -> None:
    from .server import build_parser, prepare, run_one_shot

    ap = build_parser()
    args = ap.parse_args()
    if run_one_shot(args):  # includes --fetch, the download helper this app runs itself as
        return

    import rumps
    import uvicorn

    paths.ensure_data_dir()
    log_path = send_output_to_log() if paths.frozen() else paths.log_file()
    if not paths.frozen():
        logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")

    url = f"http://127.0.0.1:{args.port}"
    if port_in_use(args.port):  # already running (or the terminal version is): just show the page
        webbrowser.open(url)
        return

    apply_saved_launch(args, st.load_saved())
    launch = prepare(ap, args, fetch_missing=True)
    log.info("Echo-subbed starting: %s (data in %s)", launch.url, paths.data_dir().resolve())
    server = uvicorn.Server(uvicorn.Config(launch.app, host=launch.host, port=launch.port,
                                           log_level="warning", log_config=None))
    threading.Thread(target=server.run, daemon=True, name="web").start()
    threading.Timer(1.5, webbrowser.open, [launch.url]).start()

    def choose_meeting_app(value: str | None):
        def chosen(_item) -> None:
            st.save_choice("launch", {**(st.load_saved().get("launch") or {}), "app": value})
            restart()
        return chosen

    def toggle_share(_item) -> None:
        st.save_choice("launch", {**(st.load_saved().get("launch") or {}), "share": not args.share})
        restart()

    meeting = rumps.MenuItem("Meeting audio")
    off = rumps.MenuItem("Off (microphone only)", callback=choose_meeting_app(None))
    off.state = not args.app
    meeting.add(off)
    for title, value in MEETING_APPS.items():
        item = rumps.MenuItem(title, callback=choose_meeting_app(value))
        item.state = args.app == value
        meeting.add(item)
    if args.app and args.app not in MEETING_APPS.values():  # set with --app on the command line
        custom = rumps.MenuItem(args.app, callback=choose_meeting_app(args.app))
        custom.state = True
        meeting.add(custom)

    share = rumps.MenuItem("Share on this network", callback=toggle_share)
    share.state = bool(args.share)
    menu = [rumps.MenuItem("Open subtitles", callback=lambda _: webbrowser.open(launch.url)), None, meeting, share]
    if launch.share_url:
        menu.append(rumps.MenuItem(f"    {launch.share_url}   code {launch.code}"))  # no callback: shown greyed
    menu += [
        None,
        rumps.MenuItem("Open settings folder", callback=lambda _: subprocess.run(["open", str(paths.data_dir().resolve())])),
        rumps.MenuItem("Show log", callback=lambda _: subprocess.run(["open", str(log_path)])),
        rumps.MenuItem("Restart", callback=lambda _: restart()),
        None,
    ]
    app = rumps.App("Echo-subbed", title="Echo", menu=menu, quit_button="Quit Echo-subbed")
    app.run()


if __name__ == "__main__":
    main()
