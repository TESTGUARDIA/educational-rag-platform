"""GEN-06 : thèmes du cours (BERTopic) et répartition des questions par thème."""
import importlib.util
import json

import numpy as np
import pytest

from src.api import nlp, rag, themes
from src.api.rag import Section

# Trois thèmes bien séparés, 4 paragraphes chacun, répartis sur 4 sections
DERIVEE = ["La dérivée d'une fonction en un point mesure la pente de la tangente à sa courbe représentative.",
           "Les dérivées usuelles : la dérivée de la fonction carré est deux fois la variable, celle d'une constante est nulle.",
           "Une fonction dont la dérivée est positive sur un intervalle est croissante sur cet intervalle, c'est le sens de variation.",
           "La tangente à la courbe au point d'abscisse a a pour coefficient directeur le nombre dérivé en a."]
INTEGRALE = ["L'intégrale d'une fonction continue et positive est l'aire sous sa courbe entre deux bornes.",
             "Une primitive d'une fonction est une fonction dont la dérivée est cette fonction : on calcule l'intégrale avec elle.",
             "La linéarité de l'intégrale permet de calculer l'intégrale d'une somme comme la somme des intégrales.",
             "L'intégration par parties transforme l'intégrale d'un produit en une intégrale plus simple à calculer."]
SUITE = ["Une suite géométrique est définie par son premier terme et sa raison : chaque terme est le précédent multiplié par la raison.",
         "Une suite arithmétique ajoute la même raison à chaque terme, son terme général est affine en n.",
         "Une suite croissante et majorée converge : c'est le théorème de convergence monotone des suites.",
         "La limite d'une suite géométrique de raison strictement comprise entre -1 et 1 est nulle."]
MOTS_CLES = {"dériv": 0, "tangente": 0, "intégr": 1, "primitive": 1, "suite": 2, "raison": 2}


def faux_plongeur(textes):
    """Vecteurs « sémantiques » de test : une direction par thème, selon les mots du paragraphe."""
    rng = np.random.default_rng(0)
    vecteurs = []
    for t in textes:
        v = np.zeros(3)
        for mot, axe in MOTS_CLES.items():
            v[axe] += t.lower().count(mot)
        v = v + rng.normal(0, 0.05, 3)
        vecteurs.append(v / np.linalg.norm(v))
    return np.array(vecteurs)


def cours():
    """4 sections : dérivée seule, dérivée + intégrale, intégrale seule, suites."""
    return [Section("# Dérivation\n\n" + "\n\n".join(DERIVEE[:3])),
            Section("\n\n".join(DERIVEE[3:] + INTEGRALE[:1])),
            Section("# Intégration\n\n" + "\n\n".join(INTEGRALE[1:])),
            Section("# Suites\n\n" + "\n\n".join(SUITE))]


# ── Paragraphes ──────────────────────────────────────────────────────────────

def test_paragraphes_titre_colle_et_suite_ignoree():
    paras = themes.paragraphes([Section("# Titre\n\n" + DERIVEE[0] + "\n\n# Titre (suite)\n\n" + DERIVEE[1])])
    assert len(paras) == 2
    assert paras[0].texte.startswith("# Titre\n") and paras[0].section == 0
    assert "(suite)" not in paras[1].texte


def test_annexes_et_references_ecartees():
    texte = "\n\n".join([
        "## Dérivation", DERIVEE[0],
        "## Notes et références", "Dupont, Analyse, vol. 2, p. 31, ISBN 978-2-01.",
        "### Ouvrages", "Martin, Cours d'analyse réelle et complexe pour la licence, Dunod, 2004, 512 pages au total.",
        "## Intégration", INTEGRALE[0],
        "Lang, Real analysis, Springer, doi:10.1007/978, et al. 1999.",    # référence isolée
    ])
    paras = themes.paragraphes([Section(texte)])
    assert [p.texte.split("\n")[-1] for p in paras] == [DERIVEE[0], INTEGRALE[0]]


@pytest.mark.skipif(nlp._modele_spacy("fr") is None, reason="modèle spaCy français absent")
def test_lemmes_des_mots_de_trois_lettres_au_moins():
    # Sans modèle, pas de lemmes (« fonctions » reste au pluriel) : le repli est testé dans test_ing04_05
    # spaCy lemmatise la variable « g » en « gramme » : c'est le mot écrit qui compte
    mots = themes.mots_du_theme("Soient f, g : [a, b] deux fonctions continues, plus the integral.", "fr")
    assert "gramme" not in mots and "plus" not in mots and "the" not in mots
    assert "fonction" in mots


def test_au_moins_un_theme_pour_dix_paragraphes():
    """Silhouette faible (paragraphes d'un même cours) : le plancher l'emporte."""
    rng = np.random.default_rng(1)
    vecteurs = rng.normal(size=(250, 20))             # aucun groupe net
    assert themes.nombre_de_themes(vecteurs, 8) == 5  # round(sqrt(250 / 10))
    assert themes.nombre_de_themes(vecteurs, 3) == 3  # jamais plus que k_max


def test_cours_trop_court_pas_de_themes():
    assert themes.detecter_themes([Section(DERIVEE[0])], "fr", 5, plongeur=faux_plongeur) is None


def test_sans_modele_de_phrases_pas_de_themes():
    # (le conftest remplace le modèle par « indisponible »)
    assert themes.detecter_themes(cours(), "fr", 5) is None


# ── Détection (BERTopic) ─────────────────────────────────────────────────────

avec_bertopic = pytest.mark.skipif(importlib.util.find_spec("bertopic") is None,
                                   reason="BERTopic non installé")


@avec_bertopic
def test_trois_themes_detectes_et_decrits():
    ths, paras = themes.detecter_themes(cours(), "fr", 5, plongeur=faux_plongeur)
    assert len(ths) == 3
    mots = [" ".join(th.mots) for th in ths]
    assert any("dérivée" in m for m in mots)          # lemmes : « dérivées » compte avec « dérivée »
    assert any("intégrale" in m for m in mots)
    assert any("suite" in m for m in mots)
    assert abs(sum(th.poids for th in ths) - 1) < 0.01
    # chaque thème sait où il se trouve dans le cours
    suites = next(th for th in ths if "suite" in " ".join(th.mots))
    assert suites.sections == {3: 1.0}
    assert {p.theme for p in paras} == {0, 1, 2}


@avec_bertopic
def test_pas_plus_de_themes_que_de_questions():
    ths, _ = themes.detecter_themes(cours(), "fr", 2, plongeur=faux_plongeur)
    assert len(ths) <= 2


# ── Répartition ──────────────────────────────────────────────────────────────

def _theme(i, poids, sections):
    return themes.Theme(i, [f"mot{i}"], poids, sections)


def test_chaque_theme_recoit_une_question():
    ths = [_theme(0, 0.6, {0: 0.5, 1: 0.5}), _theme(1, 0.3, {1: 0.2, 2: 0.8}), _theme(2, 0.1, {3: 1.0})]
    counts, consignes = rag.repartir_par_themes(ths, 4, 5)
    assert sum(counts) == 5
    assert counts[3] >= 1 and counts[2] >= 1             # le plus petit thème a sa question
    assert "mot2" in consignes[3] and "mot1" in consignes[2]
    # le gros thème a les questions restantes, sur ses deux sections
    assert counts[0] >= 1 and counts[1] >= 1


def test_repartition_exacte_quel_que_soit_le_total():
    ths = [_theme(0, 0.5, {0: 1.0}), _theme(1, 0.3, {1: 1.0}), _theme(2, 0.2, {2: 0.6, 3: 0.4})]
    for total in range(3, 21):
        counts, _ = rag.repartir_par_themes(ths, 4, total)
        assert sum(counts) == total
        assert all(counts[s] >= 1 for s in (0, 1, 2))


def test_consigne_des_themes_dans_le_prompt():
    prompt = rag._build_prompt("c.pdf", 2, "texte", "fr", ["dérivée, tangente", "intégrale, aire"])
    assert "pose au moins une question sur chacun" in prompt
    assert "- dérivée, tangente\n- intégrale, aire" in prompt
    assert prompt.index("Thèmes du cours") < prompt.index("Texte :")
    assert "Thèmes du cours" not in rag._build_prompt("c.pdf", 2, "texte", "fr")


# ── Bout en bout, modèle de génération simulé ────────────────────────────────

def _reponse_pour(prompt):
    """Faux modèle : une question citant la 1re phrase du passage."""
    passage = prompt.split("Texte :\n", 1)[1]
    phrase = next(l for l in passage.split("\n") if l and not l.startswith("#"))
    return json.dumps({"questions": [{"question": f"Que dit le cours : {phrase[:40]} ?", "raisonnement": "",
                                      "reponse": "r", "source": phrase, "bloom": "memoriser",
                                      "difficulte": "facile"}]})


@avec_bertopic
def test_generation_couvre_tous_les_themes(monkeypatch):
    monkeypatch.setattr(rag, "_sections_du_pdf", lambda b: cours())
    monkeypatch.setattr(themes, "plonger", faux_plongeur)

    class FauxLLM:
        def invoke(self, messages):
            return type("R", (), {"content": _reponse_pour(messages[0].content)})()
    monkeypatch.setattr(rag, "_llm", lambda demande, temperature=0.2: FauxLLM())

    questions, rapport = rag.generer_questions_pdf(b"%PDF", "cours.pdf", 3)
    assert rapport["themes_couverts"] == "3/3"
    assert all(t["questions"] >= 1 for t in rapport["themes"])
    assert len({q["theme"] for q in questions}) == 3


@avec_bertopic
def test_theme_reste_sans_question_est_relance(monkeypatch):
    """Si les questions d'un thème sont écartées, le thème est redemandé une fois."""
    monkeypatch.setattr(rag, "_sections_du_pdf", lambda b: cours())
    monkeypatch.setattr(themes, "plonger", faux_plongeur)
    appels = {"suites": 0}

    class FauxLLM:
        def invoke(self, messages):
            prompt = messages[0].content
            if "# Suites" in prompt:
                appels["suites"] += 1
                if appels["suites"] == 1:      # 1er passage : source inventée, écartée
                    return type("R", (), {"content": json.dumps({"questions": [{
                        "question": "Question inventée ?", "raisonnement": "", "reponse": "r",
                        "source": "phrase absente du cours mais assez longue", "bloom": "memoriser",
                        "difficulte": "facile"}]})})()
            return type("R", (), {"content": _reponse_pour(prompt)})()
    monkeypatch.setattr(rag, "_llm", lambda demande, temperature=0.2: FauxLLM())

    questions, rapport = rag.generer_questions_pdf(b"%PDF", "cours.pdf", 3)
    assert rapport["relances_theme"] == 1
    assert rapport["themes_couverts"] == "3/3"
    assert len(questions) == 3


@avec_bertopic
def test_relance_essaie_la_deuxieme_section_du_theme(monkeypatch):
    """Le thème « intégrale » échoue dans sa section principale : la relance passe à la
    section suivante où il est présent, et l'appel compte dans les appels (GEN-01)."""
    monkeypatch.setattr(rag, "_sections_du_pdf", lambda b: cours())
    monkeypatch.setattr(themes, "plonger", faux_plongeur)

    class FauxLLM:
        def invoke(self, messages):
            prompt = messages[0].content
            passage = prompt.split("Texte :\n", 1)[1]
            if "# Intégration" in passage:          # section principale du thème : rien de citable
                source = "phrase absente du cours mais assez longue"
            else:                                   # sinon : la ligne qui parle du thème demandé
                theme = "intégrale" if "- intégrale" in prompt else ""
                lignes = [l for l in passage.split("\n") if l and not l.startswith("#")]
                source = next((l for l in lignes if theme and theme in l.lower()), lignes[0])
            return type("R", (), {"content": json.dumps({"questions": [{
                "question": f"Que dit : {source[:30]} ?", "raisonnement": "", "reponse": "r",
                "source": source, "bloom": "memoriser", "difficulte": "facile"}]})})()
    monkeypatch.setattr(rag, "_llm", lambda demande, temperature=0.2: FauxLLM())

    questions, rapport = rag.generer_questions_pdf(b"%PDF", "cours.pdf", 3)
    assert rapport["relances_theme"] == 2
    assert rapport["themes_couverts"] == "3/3"
    assert rapport["json_valide_premier_coup"] <= rapport["sections_interrogees"]
