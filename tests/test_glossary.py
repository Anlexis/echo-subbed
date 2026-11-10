from echo_subbed.glossary import Glossary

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
    assert "台積電" in zh and "finetune" in zh and "勾配降下法" not in zh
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
