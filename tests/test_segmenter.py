import numpy as np

from echo_subbed.segmenter import FRAME, Segmenter

FRAME_S = FRAME / 16000


def run(seg, probs):
    """Feed one frame per probability; each frame is filled with its own index."""
    out = []
    for i, p in enumerate(probs):
        out += seg.push(np.full(FRAME, i, dtype=np.float32), p)
    return out


def frames_in(sentence):
    return sorted({int(v) for v in sentence})


def test_closes_after_half_second_pause_with_pre_roll_and_short_tail():
    seg = Segmenter()
    probs = [0.0] * 20 + [0.9] * 30 + [0.0] * 20
    (sentence,) = run(seg, probs)
    idx = frames_in(sentence)
    assert idx[0] == 20 - round(0.3 / FRAME_S)  # 0.3 s of pre-roll kept
    assert idx[-1] == 49 + round(0.15 / FRAME_S)  # most trailing silence dropped
    assert not seg.in_speech


def test_short_pause_does_not_split():
    probs = [0.9] * 20 + [0.0] * 8 + [0.9] * 20 + [0.0] * 20  # 0.26 s gap
    assert len(run(Segmenter(), probs)) == 1


def test_two_sentences():
    probs = ([0.9] * 20 + [0.0] * 20) * 2
    assert len(run(Segmenter(), probs)) == 2


def test_noise_burst_is_dropped():
    probs = [0.0] * 10 + [0.9] * 3 + [0.0] * 30  # under 0.25 s of speech
    assert run(Segmenter(), probs) == []


def test_long_speech_is_cut_at_the_quietest_recent_frame():
    seg = Segmenter()
    probs = [0.9] * 300  # 9.6 s without a pause
    probs[220] = 0.55  # a dip, still speech, inside the last 2 s before the 8 s limit
    out = run(seg, probs)
    assert len(out) == 1
    assert frames_in(out[0])[-1] == 220
    assert len(out[0]) / 16000 <= 8.0
    assert seg.in_speech  # the rest carries on as the next sentence
    (rest,) = seg.flush()
    assert frames_in(rest)[0] == 221 and frames_in(rest)[-1] == 299


def test_flush_when_idle_returns_nothing():
    assert Segmenter().flush() == []


def test_spans_report_speech_start_and_end_on_the_channel_clock():
    seg = Segmenter()
    out, spans = [], []
    for i, p in enumerate([0.0] * 20 + [0.9] * 30 + [0.0] * 20 + [0.9] * 30 + [0.0] * 20):
        got = seg.push(np.full(FRAME, i, dtype=np.float32), p)
        out += got
        spans += seg.spans
    assert len(out) == len(spans) == 2
    (s1, e1), (s2, e2) = spans
    assert (round(s1 / FRAME_S), round(e1 / FRAME_S)) == (20, 50)  # pre-roll and tail excluded
    assert (round(s2 / FRAME_S), round(e2 / FRAME_S)) == (70, 100)
    assert round((s2 - e1) / FRAME_S) == 20  # the pause between them


def test_forced_cut_continues_with_no_gap():
    seg = Segmenter()
    spans = []
    for i in range(300):
        seg.push(np.full(FRAME, i, dtype=np.float32), 0.9)
        spans += seg.spans
    (start, end), = spans
    assert start == 0.0 and seg.speech_start_s == end
    assert seg.clock_s == 300 * FRAME_S
