"""Normaliseurs du pôle Données : la mise en forme ne doit pas survivre à prepare()."""

from src.data.normalisation import en_text_normalize, fr_text_normalize

FR = ("## Introduction\n\nBien sûr ! Voici un **texte** sur la photosynthèse : "
      "les plantes captent la lumière et produisent du glucose à partir du dioxyde de carbone "
      "et de l'eau. Ce processus a lieu dans les chloroplastes, grâce à la chlorophylle, "
      "et il libère de l'oxygène dans l'atmosphère.")


def test_fr_retire_markdown():
    t = fr_text_normalize.prepare(FR)
    assert t is not None
    assert "**" not in t and "##" not in t


def test_fr_texte_trop_court():
    assert fr_text_normalize.prepare("Trop court.") is None


def test_en_retire_markdown():
    t = en_text_normalize.prepare(
        "## Title\n\nSure! Here is a **short essay** about climate change. Rising temperatures "
        "affect ecosystems, agriculture and coastal cities, and scientists agree that human "
        "activity is the main cause of the warming observed since the industrial revolution. "
        "Governments now try to reduce emissions by investing in renewable energy and public transport.")
    assert t is not None
    assert "**" not in t and "##" not in t
