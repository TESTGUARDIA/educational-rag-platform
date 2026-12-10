"""Contrôles de la génération (src/api/rag.py) : citations (GEN-02), doublons et JSON (GEN-01)."""

import json
from types import SimpleNamespace

import pytest

from src.api import rag
from src.api.rag import _sans_doublons, schema_questions, verifier_source

COURS = ("La dérivée d'une fonction f en a est la limite du taux d'accroissement "
         "quand h tend vers 0. Une fonction dérivable en a est continue en a. "
         "La réciproque est fausse : la valeur absolue est continue en 0 mais pas déri-\n"
         "vable en 0. Le théorème de Rolle s’applique aux fonctions continues sur [a, b].")


# ── GEN-02 : la source est une citation du cours ──────────────────────────────
@pytest.mark.parametrize("source", [
    "Une fonction dérivable en a est continue en a.",
    "une fonction DÉRIVABLE en a est continue en a",            # casse, ponctuation
    "la valeur absolue est continue en 0 mais pas dérivable en 0",   # césure du PDF
    "Le théorème de Rolle s'applique aux fonctions continues",     # apostrophe droite
])
def test_citation_exacte(source):
    assert verifier_source(source, COURS) == "exacte"


def test_citation_approchee_tolere_un_artefact():
    # Un mot de la citation diffère (formule mal extraite) : 9 mots sur 10 se suivent
    source = "La dérivée d'une fonction f en a est la limite du taux"
    assert verifier_source(source.replace("taux", "rapport"), COURS) == "approchee"


@pytest.mark.parametrize("source", [
    "Toute fonction continue est dérivable.",                   # inventée
    "Si f est dérivable alors elle est forcément continue partout",  # paraphrase
    "continue en a",                                            # trop courte pour prouver
    "",
])
def test_source_refusee(source):
    assert verifier_source(source, COURS) is None


def test_citation_avec_latex():
    texte = "On a la formule x2 + 1 > 0 pour tout réel x, ce qui conclut."
    assert verifier_source(r"On a la formule $x^2 + 1 > 0$ pour tout réel $x$", texte) == "exacte"


# ── GEN-01 : pas de doublon, schéma imposé ────────────────────────────────────
def test_doublons_ecartes():
    qs = [{"question": "Qu'est-ce que la dérivée d'une fonction ?"},
          {"question": "Qu’est-ce que la dérivée d’une fonction ?"},
          {"question": "Qu'est ce que la dérivée d'une fonction?"},
          {"question": "Énoncer le théorème de Rolle."}]
    gardees, ecartees = _sans_doublons(qs)
    assert [q["question"] for q in gardees] == [qs[0]["question"], qs[3]["question"]]
    assert ecartees == 2


def test_schema_borne_et_champs_obligatoires():
    s = schema_questions(3)["properties"]["questions"]
    assert s["maxItems"] == 3
    assert set(s["items"]["required"]) == {"question", "raisonnement", "reponse", "source", "bloom", "difficulte"}
    # Champs texte bornés : un modèle qui boucle ne peut plus tronquer le JSON
    assert all(s["items"]["properties"][c]["maxLength"] > 0 for c in ("question", "raisonnement", "reponse", "source"))


# ── Circuit complet avec un modèle simulé ──────────────────────────────────────
def _brancher(monkeypatch, reponses, texte=COURS):
    """PDF simulé d'une page, modèle simulé renvoyant `reponses` dans l'ordre."""
    pages = [SimpleNamespace(page_content=texte, metadata={})]
    monkeypatch.setattr(rag, "_texte_du_pdf", lambda contenu: "\n\n".join(p.page_content for p in pages))
    appels = []

    class FauxLLM:
        def __init__(self, **kw):
            appels.append(kw)

        def invoke(self, messages):
            r = reponses.pop(0)
            if isinstance(r, Exception):
                raise r
            return SimpleNamespace(content=r)

    monkeypatch.setattr(rag, "ChatOllama", FauxLLM)
    return appels


def _q(question, source, reponse="R"):
    return {"question": question, "raisonnement": "", "reponse": reponse, "source": source}


def test_rapport_et_filtrage(monkeypatch):
    sortie = {"questions": [
        _q("Lien entre dérivabilité et continuité ?", "Une fonction dérivable en a est continue en a."),
        _q("Lien entre dérivabilité et continuité ?", "Une fonction dérivable en a est continue en a."),
        _q("Que dit le théorème de Pythagore ?", "Dans un triangle rectangle le carré de l'hypoténuse"),
        _q("La réciproque est-elle vraie ?", "La réciproque est fausse : la valeur absolue", reponse=""),
    ]}
    appels = _brancher(monkeypatch, [json.dumps(sortie)])
    questions, rapport = rag.generer_questions_pdf(b"%PDF", "cours.pdf", nb_questions=3)

    assert [q["question"] for q in questions] == ["Lien entre dérivabilité et continuité ?"]
    assert questions[0]["source_verifiee"] == "exacte"
    assert rapport["json_valide_premier_coup"] == 1
    assert rapport["questions_recues"] == 4
    assert rapport["ecartees_source_introuvable"] == 1
    assert rapport["ecartees_sans_reponse"] == 1
    assert rapport["ecartees_doublon"] == 1
    assert rapport["obtenues"] == 1
    # Une question de plus que demandé, schéma imposé, basse température
    assert appels[0]["format"]["properties"]["questions"]["maxItems"] == 4
    assert appels[0]["temperature"] == rag.OLLAMA_TEMPERATURE


def test_json_invalide_relance_une_fois(monkeypatch):
    bonne = json.dumps({"questions": [_q("Lien ?", "Une fonction dérivable en a est continue en a.")]})
    appels = _brancher(monkeypatch, ["pas du json", bonne])
    questions, rapport = rag.generer_questions_pdf(b"%PDF", "cours.pdf", nb_questions=1)
    assert len(questions) == 1
    assert rapport["json_valide_premier_coup"] == 0
    assert rapport["json_invalide_apres_relance"] == 0
    # La relance est plus chaude : à basse température, un modèle qui a bouclé reboucle
    assert [a["temperature"] for a in appels] == [rag.OLLAMA_TEMPERATURE, rag.TEMPERATURE_RELANCE]
    assert rag.TEMPERATURE_RELANCE > rag.OLLAMA_TEMPERATURE


def test_json_invalide_deux_fois(monkeypatch):
    _brancher(monkeypatch, ["pas du json", "{toujours pas"])
    questions, rapport = rag.generer_questions_pdf(b"%PDF", "cours.pdf", nb_questions=1)
    assert questions == []
    assert rapport["json_invalide_apres_relance"] == 1


def test_erreur_du_modele_relancee_sans_tout_faire_echouer(monkeypatch):
    """Constaté en démo : Ollama « token repeat limit reached » faisait échouer toute la génération."""
    from ollama import ResponseError
    bonne = json.dumps({"questions": [_q("Lien ?", "Une fonction dérivable en a est continue en a.")]})
    boucle = ResponseError("prediction aborted, token repeat limit reached")
    _brancher(monkeypatch, [boucle, bonne])
    questions, rapport = rag.generer_questions_pdf(b"%PDF", "cours.pdf", nb_questions=1)
    assert len(questions) == 1 and rapport["erreurs_modele"] == 1

    _brancher(monkeypatch, [boucle, boucle])
    questions, rapport = rag.generer_questions_pdf(b"%PDF", "cours.pdf", nb_questions=1)
    assert questions == [] and rapport["erreurs_modele"] == 2
    assert rapport["json_invalide_apres_relance"] == 1


def test_ollama_injoignable_reste_une_erreur(monkeypatch):
    _brancher(monkeypatch, [ConnectionError("Ollama injoignable")])
    with pytest.raises(ConnectionError):
        rag.generer_questions_pdf(b"%PDF", "cours.pdf", nb_questions=1)


def test_interface_du_backend_inchangee(monkeypatch):
    bonne = json.dumps({"questions": [_q("Lien ?", "Une fonction dérivable en a est continue en a.")]})
    _brancher(monkeypatch, [bonne])
    questions = rag.ingest_and_generate_questions(b"%PDF", "cours.pdf", nb_questions=1)
    assert isinstance(questions, list) and questions[0]["question"] == "Lien ?"
