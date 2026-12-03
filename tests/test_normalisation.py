"""Normaliseurs du pôle Données : la mise en forme ne doit pas survivre à prepare()."""

import pytest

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


# ─── Tests proposés en relecture de la PR #29 ──────────────────────────────────
# Ils figent le comportement actuel : prepare() doit rester identique à celui qui a
# construit les jeux 6, 8 et 9. Si l'un échoue, c'est que le normaliseur a changé.
BASE_FR = " ".join(["La suite converge vers sa limite dans le cours de maths."] * 4)
BASE_EN = " ".join(["The sequence converges to its limit in the lecture."] * 4)


def test_fr_typographie_unifiee():
    t = fr_text_normalize.prepare("Il écrit « bonjour » ; puis — enfin ! " + BASE_FR)
    assert t.startswith('Il écrit "bonjour"; puis - enfin!')
    assert "«" not in t and "—" not in t and " ;" not in t and " !" not in t


def test_fr_cadre_d_assistant_retire():
    t = fr_text_normalize.prepare("Bien sûr ! Voici une réponse claire. " + BASE_FR
                                  + " N'hésitez pas à me poser d'autres questions.")
    assert t == BASE_FR


def test_fr_url_et_references_retirees():
    t = fr_text_normalize.prepare("Voir https://exemple.fr/page et [1] la suite. " + BASE_FR)
    assert "http" not in t and "[1]" not in t


@pytest.mark.parametrize("texte", ["On pose $x^2$ et on dérive. ", "```python\nx = 1\n``` "])
def test_fr_latex_et_code_rejetes(texte):
    """Limite connue : une copie de maths avec du LaTeX n'est pas analysable (voir issue DET-06)."""
    assert fr_text_normalize.prepare(texte + BASE_FR) is None


def test_en_cadre_d_assistant_retire():
    t = en_text_normalize.prepare("Sure! Here is an essay about limits. " + BASE_EN + " I hope this helps!")
    assert t == BASE_EN


def test_en_latex_rejete():
    assert en_text_normalize.prepare("We set $x^2$ and differentiate. " + BASE_EN) is None
