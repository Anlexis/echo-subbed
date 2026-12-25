from echo_subbed.speech import Speaker, per_language, say_command


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


def make(devices, clock=None, **kw):
    calls = []
    clock = clock or Clock()

    def run(cmd, check=False):
        calls.append(cmd)
        clock.t += 2.0  # every sentence takes 2 s to say

    return Speaker(devices, run=run, clock=clock, **kw), calls, clock


def test_say_command():
    assert say_command("こんにちは", "Kyoko", "AirPods") == ["say", "-v", "Kyoko", "-a", "AirPods", "こんにちは"]
    assert say_command("你好", "Meijia", "default", rate=200) == ["say", "-v", "Meijia", "-r", "200", "你好"]
    assert say_command("-5 度", "Meijia", None)[-1] == " -5 度"  # not parsed as an option


def test_only_languages_with_a_device_are_spoken():
    sp, calls, _ = make({"ja": "AirPods", "zh": None})
    assert sp.available and sp.devices == {"ja": "AirPods"}
    assert sp.say("こんにちは", "ja") is True
    assert sp.say("你好", "zh") is False
    assert sp.say("   ", "ja") is False
    assert not make({"ja": None, "zh": None})[0].available


def test_voice_off_queues_nothing():
    sp, _, _ = make({"ja": "AirPods"})
    sp.enabled = False
    assert sp.say("こんにちは", "ja") is False


def test_backlog_drops_the_oldest_waiting_sentence():
    sp, _, _ = make({"ja": "AirPods"}, max_pending=2)
    for text in ("一", "二", "三"):
        sp.say(text, "ja")
    assert sp.skipped == 1
    assert [sp._queue.get_nowait()[0] for _ in range(2)] == ["二", "三"]


def test_speaking_intervals_drive_half_duplex():
    sp, calls, clock = make({"zh": "BlackHole 2ch"}, tail_s=0.3)
    assert not sp.active_at(100.0)
    sp.speak_now("你好", "zh")  # speaks from t=100 to t=102
    assert calls == [["say", "-v", "Meijia", "-a", "BlackHole 2ch", "你好"]]
    assert sp.active_at(100.0) and sp.active_at(101.9)
    assert sp.active_at(102.2)  # still inside the 0.3 s tail
    assert not sp.active_at(102.5) and not sp.active_at(99.9)


def test_per_language_options():
    langs = ("zh", "ja")
    assert per_language(None, langs) == {}
    assert per_language(["AirPods"], langs) == {"zh": "AirPods", "ja": "AirPods"}
    assert per_language(["ja=AirPods"], langs) == {"ja": "AirPods"}
    assert per_language(["zh=BlackHole 2ch", "AirPods"], langs) == {"zh": "BlackHole 2ch", "ja": "AirPods"}
    assert per_language(["ko=AirPods"], langs) == {"zh": "ko=AirPods", "ja": "ko=AirPods"}  # unknown code: a device name
    # In a Simplified Chinese meeting, zh= still means "the Chinese side".
    assert per_language(["zh=BlackHole 2ch"], ("zhs", "ja")) == {"zhs": "BlackHole 2ch"}


def test_an_output_switched_off_while_a_sentence_waits_does_not_stop_the_speaker():
    import time

    calls = []
    sp = Speaker({"ja": "AirPods", "zh": "BlackHole 2ch"}, run=lambda cmd, check=False: calls.append(cmd))
    sp.say("こんにちは", "ja")
    sp.devices = {"zh": "BlackHole 2ch"}  # the meeting's languages changed before it was spoken
    sp.start()
    sp._queue.put(("你好", "zh"))
    deadline = time.monotonic() + 2
    while not calls and time.monotonic() < deadline:
        time.sleep(0.01)
    assert calls == [["say", "-v", "Meijia", "-a", "BlackHole 2ch", "你好"]]  # skipped the first, still alive
