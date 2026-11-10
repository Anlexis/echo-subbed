import numpy as np

from echo_subbed.channels import Router
from echo_subbed.segmenter import FRAME

F = np.zeros(FRAME, dtype=np.float32)


def feed(router, timeline):
    """timeline: list of {channel: prob} per frame tick. Returns [(channel, sentence)]."""
    out = []
    for tick in timeline:
        for ch, p in tick.items():
            out += [(ch, s) for s in router.push(ch, F, p)]
    return out


def test_channels_are_segmented_independently():
    r = Router(["mic", "app"])
    timeline = [{"mic": 0.9, "app": 0.0}] * 20 + [{"mic": 0.0, "app": 0.9}] * 20 + [{"mic": 0.0, "app": 0.0}] * 20
    out = feed(r, timeline)
    assert [ch for ch, _ in out] == ["mic", "app"]
    assert not r.speaking


def test_echo_gate_drops_mic_sentence_that_overlaps_the_app():
    r = Router(["mic", "app"], echo_gate=("mic", "app"))
    both = [{"app": 0.9, "mic": 0.9}] * 30 + [{"app": 0.0, "mic": 0.0}] * 20
    out = feed(r, both)
    assert [ch for ch, _ in out] == ["app"]
    assert r.dropped == 1


def test_echo_gate_keeps_mic_speech_when_the_app_is_quiet_or_barely_overlaps():
    r = Router(["mic", "app"], echo_gate=("mic", "app"))
    alone = [{"app": 0.0, "mic": 0.9}] * 30 + [{"app": 0.0, "mic": 0.0}] * 20
    assert [ch for ch, _ in feed(r, alone)] == ["mic"]
    brief = [{"app": 0.9, "mic": 0.9}] * 5 + [{"app": 0.0, "mic": 0.9}] * 40 + [{"app": 0.0, "mic": 0.0}] * 20
    assert "mic" in [ch for ch, _ in feed(r, brief)]
    assert r.dropped == 0


def test_overlap_does_not_leak_into_the_next_mic_sentence():
    r = Router(["mic", "app"], echo_gate=("mic", "app"))
    echo = [{"app": 0.9, "mic": 0.9}] * 30 + [{"app": 0.0, "mic": 0.0}] * 20
    mine = [{"app": 0.0, "mic": 0.9}] * 30 + [{"app": 0.0, "mic": 0.0}] * 20
    assert [ch for ch, _ in feed(r, echo + mine)] == ["app", "mic"]


def test_gate_is_ignored_when_a_channel_is_missing_and_flush_reports_channels():
    r = Router(["mic"], echo_gate=("mic", "app"))
    assert r.echo_gate is None
    feed(r, [{"mic": 0.9}] * 20)
    assert [ch for ch, _, _ in r.flush()] == ["mic"]
