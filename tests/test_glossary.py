import os

from echo_subbed.glossary import Glossary, GlossaryFile, Term
from echo_subbed.textnorm import jp_to_traditional

YAML = """
terms:
  - term: gradient descent
    ja: 勾配降下法
  - term: fine-tune
    ja: ファインチューニング
    aliases: [finetune]
  - term: TSMC
    zh: 台積電
  - Transformer
"""


def load(tmp_path):
    path = tmp_path / "glossary.yaml"
    path.write_text(YAML, encoding="utf-8")
    return Glossary.load(path)


def test_defaults_fall_back_to_the_term(tmp_path):
    g = load(tmp_path)
    assert [t.term for t in g.terms] == ["gradient descent", "fine-tune", "TSMC", "Transformer"]
    assert g.terms[3].zh == g.terms[3].ja == "Transformer"
    assert g.terms[2].form("zh") == "台積電" and g.terms[2].form("ja") == "TSMC"


def test_hotwords_per_language_without_duplicates(tmp_path):
    g = load(tmp_path)
    zh = g.hotwords("zh")
    assert "台積電" in zh and "fine-tune" in zh and "勾配降下法" not in zh
    assert "finetune" not in zh  # sounds-like variants are the wrong spellings
    assert "勾配降下法" in g.hotwords("ja")
    assert len(zh) == len(set(zh))


def test_matches_only_terms_in_the_sentence(tmp_path):
    g = load(tmp_path)
    assert g.matches("我們先做 Gradient Descent 再 finetune", "zh", "ja") == [
        ("gradient descent", "勾配降下法"),
        ("finetune", "ファインチューニング"),
    ]
    assert g.matches("勾配降下法を使います", "ja", "zh") == [("勾配降下法", "gradient descent")]
    assert g.matches("台積電的 Transformer", "zh", "ja") == [("台積電", "TSMC"), ("Transformer", "Transformer")]
    assert g.matches("今天天氣很好", "zh", "ja") == []


def test_empty_file(tmp_path):
    path = tmp_path / "g.yaml"
    path.write_text("", encoding="utf-8")
    assert Glossary.load(path).terms == []


def test_english_terms_match_whole_words_only(tmp_path):
    path = tmp_path / "g.yaml"
    path.write_text("terms:\n  - term: reinforcement learning\n    aliases: [RL]\n    ja: 強化学習\n", encoding="utf-8")
    g = Glossary.load(path)
    assert g.matches("這個world很early", "zh", "ja") == []
    assert g.matches("好但是rl就是另外一個問題", "zh", "ja") == [("RL", "強化学習")]


NAMES = """
terms:
  - term: Agentic Star
    sounds_like: [エージェンティックスター, エージェンティックスパー, agentic start]
  - zh: 齊藤
    ja: 斉藤
    sounds_like: [斎藤, 齋藤, さいとう]
  - zh: 林志明
    ja: 林さん
    sounds_like: [リンさん]
"""


def names(tmp_path):
    path = tmp_path / "names.yaml"
    path.write_text(NAMES, encoding="utf-8")
    return Glossary.load(path)


def test_entries_without_an_english_term_and_sounds_like(tmp_path):
    g = names(tmp_path)
    saito = g.terms[1]
    assert (saito.term, saito.zh, saito.ja) == ("齊藤", "齊藤", "斉藤")
    assert saito.aliases == ("斎藤", "齋藤", "さいとう")
    assert g.hotwords("ja") == ["Agentic Star", "斉藤", "林さん"]
    assert g.hotwords("zh") == ["Agentic Star", "齊藤", "林志明"]


def test_correct_rewrites_variants_to_the_listed_spelling(tmp_path):
    g = names(tmp_path)
    # Japanese: whichever さいとう the recogniser wrote becomes the listed one.
    assert g.correct("明日、斎藤さんがエージェンティックスパーの話をします。", "ja") == "明日、斉藤さんがAgentic Starの話をします。"
    assert g.correct("斉藤さん", "ja") == "斉藤さん"
    # Chinese: the Japanese spellings and the wrong homophone both become 齊藤.
    assert g.correct("齋藤先生和斉藤先生", "zh") == "齊藤先生和齊藤先生"
    # A variant typed in Simplified still matches the Traditional text the pipeline produces.
    simplified = Glossary([Term("齊藤", "齊藤", "斉藤", ("斋藤",))])
    assert simplified.correct("齋藤先生", "zh") == "齊藤先生"
    assert g.correct("我們用 agentic star 做", "zh") == "我們用 Agentic Star 做"  # capitalisation
    assert g.correct("リンさんと林さん", "zh") == "林志明と林志明"
    assert g.correct("沒有相關詞", "zh") == "沒有相關詞"


def test_correct_matches_english_as_whole_words_and_ignores_single_characters():
    g = Glossary([Term("reinforcement learning", "reinforcement learning", "強化学習", ("RL",)),
                  Term("林", "林", "林", ("リ",))])
    assert g.correct("this world is early", "zh") == "this world is early"
    assert g.correct("RLは難しい", "ja") == "強化学習は難しい"
    assert g.correct("リンゴ", "ja") == "リンゴ"  # one-character variant ignored
    assert Glossary().correct("anything", "ja") == "anything"


def test_longer_variants_win():
    g = Glossary([Term("齊藤", "齊藤", "斉藤", ("斎藤",)), Term("齋藤一郎", "齋藤一郎", "斎藤一郎")])
    assert g.correct("斎藤一郎さんと斎藤さん", "ja") == "斎藤一郎さんと斉藤さん"


def test_jp_to_traditional_only_touches_japanese_only_characters():
    assert jp_to_traditional("渡辺先生和斎藤先生、沢田、浜田、桜井、広瀬") == "渡邊先生和齋藤先生、澤田、濱田、櫻井、廣瀨"
    assert jp_to_traditional("台灣的人才欠缺，因為群體關係") == "台灣的人才欠缺，因為群體關係"


def test_glossary_file_reloads_on_save_and_survives_a_bad_file(tmp_path):
    path = tmp_path / "g.yaml"
    gf = GlossaryFile(path)
    assert gf.current().terms == []  # no file yet
    path.write_text("terms:\n  - term: GPU\n", encoding="utf-8")
    assert [t.term for t in gf.current().terms] == ["GPU"]
    path.write_text("terms:\n  - term: GPU\n  - term: BERT\n", encoding="utf-8")
    os.utime(path, (1, 2_000_000_000))  # make sure the change is seen
    assert [t.term for t in gf.current().terms] == ["GPU", "BERT"]
    path.write_text("terms: [unclosed", encoding="utf-8")
    os.utime(path, (1, 2_000_000_100))
    assert [t.term for t in gf.current().terms] == ["GPU", "BERT"] and gf.error


def test_near_miss_katakana_readings_are_corrected(tmp_path):
    g = names(tmp_path)
    assert g.correct("エージェンティックスタアの打ち合わせ", "ja") == "Agentic Starの打ち合わせ"  # not in the list, one off
    assert g.correct("エージェンティック・スターです", "ja") == "Agentic Starです"
    assert g.correct("エージェントとスターバックスに行く", "ja") == "エージェントとスターバックスに行く"  # different words
    assert g.correct("コンピューターとソフトウェア", "ja") == "コンピューターとソフトウェア"


def test_simplified_chinese_spelling_is_derived_unless_given():
    from echo_subbed.glossary import Term

    saito = Term("齊藤", zh="齊藤", ja="斉藤", aliases=("斎藤", "齋藤"))
    assert saito.form("zhs") == "齐藤"  # derived from the Traditional spelling
    assert Term("後藤", zh="後藤", ja="後藤", forms={"zhs": "后藤"}).form("zhs") == "后藤"  # spelled out
    assert Term("GPU", zh="GPU", ja="GPU").form("zhs") == "GPU"
    g = Glossary([saito])
    # In a Simplified meeting every variant, in either script, becomes the Simplified spelling.
    assert g.correct("斋藤先生和齋藤先生", "zhs") == "齐藤先生和齐藤先生"
    assert g.correct("斉藤先生", "zhs") == "齐藤先生"  # the Japanese form the translator copied over
    assert g.correct("齐藤さん", "ja") == "斉藤さん"  # and a Simplified name in Japanese text is fixed too
    assert g.correct("齋藤先生", "zh") == "齊藤先生"  # Traditional meetings are unchanged
    assert g.hotwords(pair=("zhs", "ja")) == ["齐藤", "斉藤"]
    assert g.matches("斉藤さんが来ます", "ja", "zhs") == [("斉藤", "齐藤")]
