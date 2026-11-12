"""The pieces behind Echo-subbed.app that need no Mac: where files live, the
first-start download, and remembered menu choices."""

import sys
from argparse import Namespace
from pathlib import Path

import pytest

from echo_subbed import paths
from echo_subbed import settings as st
from echo_subbed.macapp import apply_saved_launch


def test_from_the_repository_files_stay_in_the_current_folder(monkeypatch):
    monkeypatch.delenv("ECHO_SUBBED_HOME", raising=False)
    assert paths.data_dir() / "settings.json" == Path("settings.json")
    assert paths.fetch_command("org/model")[1:] == ["download", "org/model"]


def test_the_app_keeps_its_files_in_the_library_and_downloads_with_itself(monkeypatch):
    monkeypatch.delenv("ECHO_SUBBED_HOME", raising=False)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert paths.data_dir() == Path.home() / "Library" / "Application Support" / "Echo-subbed"
    assert paths.fetch_command("org/model") == [sys.executable, "--fetch", "org/model"]


def test_first_start_gets_a_starter_terms_list_and_never_overwrites_it(tmp_path, monkeypatch):
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    (bundle / "glossary.yaml").write_text("terms: [{term: Starter}]\n", encoding="utf-8")
    monkeypatch.setattr(sys, "_MEIPASS", str(bundle), raising=False)
    monkeypatch.setenv("ECHO_SUBBED_HOME", str(tmp_path / "home"))
    home = paths.ensure_data_dir()
    assert "Starter" in (home / "glossary.yaml").read_text(encoding="utf-8")
    (home / "glossary.yaml").write_text("terms: [{term: Mine}]\n", encoding="utf-8")
    paths.ensure_data_dir()
    assert "Mine" in (home / "glossary.yaml").read_text(encoding="utf-8")


class FakeDownloads:
    """Each model takes two polls, then is 'on disk'."""

    def __init__(self, on_disk: set, fail: str | None = None):
        self.on_disk, self.fail, self.started, self.polls = on_disk, fail, [], {}

    def start(self, repo):
        self.started.append(repo)

    def state(self, repo, size_gb):
        if repo == self.fail:
            return {"error": "no route to host"}
        self.polls[repo] = self.polls.get(repo, 0) + 1
        if self.polls[repo] > 2:
            self.on_disk.add(repo)
            return None
        return {"percent": 50}

    def cancel(self, repo):
        self.started.append(("cancel", repo))


def test_first_start_downloads_only_what_is_missing(monkeypatch):
    on_disk = {"have/it"}
    monkeypatch.setattr(st, "is_downloaded", lambda repo: repo in on_disk)
    monkeypatch.setattr(st, "downloaded_bytes", lambda repo: 0)
    d, reports = FakeDownloads(on_disk), []
    st.fetch_missing(["have/it", st.DEFAULTS["mt"], st.VAD_REPO], d, lambda done, total: reports.append(total),
                     sleep=lambda s: None)
    assert d.started == [st.DEFAULTS["mt"], st.VAD_REPO]
    assert reports and reports[0] == pytest.approx(1.01)  # Hy-MT2 1.0 GB + the small VAD


def test_a_failed_download_says_what_to_do(monkeypatch):
    monkeypatch.setattr(st, "is_downloaded", lambda repo: False)
    with pytest.raises(RuntimeError, match="internet"):
        st.fetch_missing(["org/model"], FakeDownloads(set(), fail="org/model"), sleep=lambda s: None)


def test_quitting_mid_download_stops_it(monkeypatch):
    monkeypatch.setattr(st, "is_downloaded", lambda repo: False)
    monkeypatch.setattr(st, "downloaded_bytes", lambda repo: 0)
    d = FakeDownloads(set())
    st.fetch_missing(["org/a", "org/b"], d, sleep=lambda s: None, stopped=lambda: True)
    assert d.started == ["org/a", ("cancel", "org/a")]


def test_menu_choices_are_remembered_but_flags_win():
    args = Namespace(app=None, share=False)
    apply_saved_launch(args, {"launch": {"app": "zoom", "share": True}})
    assert (args.app, args.share) == ("zoom", True)
    args = Namespace(app="teams", share=False)
    apply_saved_launch(args, {"launch": {"app": "zoom"}})
    assert args.app == "teams"
    args = Namespace(app=None, share=False)
    apply_saved_launch(args, {})
    assert (args.app, args.share) == (None, False)
