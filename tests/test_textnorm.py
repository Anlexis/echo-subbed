from echo_subbed.textnorm import (
    despace_cjk,
    edit_counts,
    error_rate,
    percentile,
    term_recall,
    to_traditional,
    tokens,
)


def test_tokens_split_cjk_chars_and_latin_words():
    assert tokens("我們用 Gradient Descent，對吧？", "zh") == ["我", "们", "用", "gradient", "descent", "对", "吧"]


def test_tokens_fold_width_and_keep_kana():
    assert tokens("ＧＰＵを３台。", "ja") == ["gpu", "を", "3", "台"]


def test_simplified_and_traditional_score_as_equal():
    assert edit_counts("這個軟體", "这个软体", "zh") == (0, 4)


def test_error_rate_counts_english_as_words():
    # one wrong word out of 4 tokens, not 8 wrong letters
    assert error_rate([("我用 transformer 了", "我用 transfer 了")], "zh") == 0.25


def test_error_rate_is_micro_averaged():
    pairs = [("一二三四", "一二三四"), ("五六", "五")]
    assert error_rate(pairs, "zh") == 1 / 6


def test_term_recall():
    pairs = [("用 batch size 跟 GPU", "用 batch size 跟 CPU")]
    assert term_recall(pairs) == 2 / 3
    assert term_recall([("沒有英文", "沒有英文")]) is None


def test_to_traditional_modes():
    assert to_traditional("这个软件") == "這個軟件"
    assert to_traditional("这个软件", phrases=True) == "這個軟體"


def test_despace_cjk_keeps_spaces_between_english_words():
    assert despace_cjk("我 們 用 gradient descent 來 做") == "我們用gradient descent來做"


def test_percentile_nearest_rank():
    values = [10, 20, 30, 40]
    assert percentile(values, 50) == 20
    assert percentile(values, 95) == 40
    assert percentile([], 50) == 0.0
