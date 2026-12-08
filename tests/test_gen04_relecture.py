"""
GEN-04 : l'enseignant relit, modifie, supprime ou régénère chaque question avant de publier.

Un devoir est créé en brouillon : invisible des étudiants, ses questions changent à
volonté. Une fois publié, il est figé (409) : des copies peuvent déjà s'y rapporter.
"""

import json
from types import SimpleNamespace

import pytest

from src.api import rag
from src.web.back import services

from .conftest import PDF
from .test_enseignant_ses_devoirs import autre_prof  # noqa: F401  (fixture)


@pytest.fixture()
def brouillon(client, prof, faux_modeles):
    """Un devoir de Marie Dupont avec 3 questions générées, pas encore publié."""
    did = client.post("/devoirs", headers=prof, json={"titre": "Dérivées"}).json()["id"]
    r = client.post(f"/devoirs/{did}/generer", headers=prof, data={"nb_questions": "3"},
                    files={"fichier": ("cours.pdf", PDF, "application/pdf")})
    assert r.status_code == 200, r.text
    return did, [q["id"] for q in r.json()["questions"]]


def _questions(client, headers, did):
    return client.get(f"/devoirs/{did}/questions", headers=headers).json()


# ── Brouillon invisible des étudiants ─────────────────────────────────────────
def test_brouillon_invisible_puis_publie(client, prof, eleve, brouillon):
    did, qids = brouillon
    assert did not in {d["id"] for d in client.get("/devoirs", headers=eleve).json()}
    assert client.get(f"/devoirs/{did}/questions", headers=eleve).status_code == 404
    r = client.post("/soumissions", headers=eleve, json={"devoir_id": did, "reponses": []})
    assert r.status_code == 404

    vus_par_le_prof = {d["id"]: d for d in client.get("/devoirs", headers=prof).json()}
    assert vus_par_le_prof[did]["publie"] == 0

    assert client.post(f"/devoirs/{did}/publier", headers=prof).json() == {"id": did, "publie": True}
    assert did in {d["id"] for d in client.get("/devoirs", headers=eleve).json()}
    assert len(_questions(client, eleve, did)) == 3
    r = client.post("/soumissions", headers=eleve, json={"devoir_id": did, "reponses": [
        {"question_id": qids[0], "texte": "Réponse"}]})
    assert r.status_code == 200, r.text


def test_devoir_sans_question_non_publiable(client, prof):
    did = client.post("/devoirs", headers=prof, json={"titre": "Vide"}).json()["id"]
    assert client.post(f"/devoirs/{did}/publier", headers=prof).status_code == 400


def test_devoir_de_demonstration_reste_visible(client, eleve):
    """Les devoirs d'avant GEN-04 (migration) restent publiés."""
    assert 1 in {d["id"] for d in client.get("/devoirs", headers=eleve).json()}


# ── Modifier ──────────────────────────────────────────────────────────────────
def test_modifier_une_question(client, prof, brouillon):
    did, qids = brouillon
    r = client.patch(f"/devoirs/{did}/questions/{qids[1]}", headers=prof, json={
        "enonce": "  Définir la dérivée de f en a.  ", "reponse_attendue": "La limite du taux d'accroissement.",
        "points_attribues": 2, "bloom": "memoriser", "difficulte": "facile"})
    assert r.status_code == 200, r.text
    q = r.json()
    assert (q["enonce"], q["reponse_attendue"], q["points_attribues"], q["bloom"], q["difficulte"]) == (
        "Définir la dérivée de f en a.", "La limite du taux d'accroissement.", 2, "memoriser", "facile")
    assert q["source"] == "Citation 2 du cours"          # inchangée
    # Seuls les champs envoyés changent
    r = client.patch(f"/devoirs/{did}/questions/{qids[1]}", headers=prof, json={"difficulte": "difficile"})
    assert r.json()["enonce"] == "Définir la dérivée de f en a." and r.json()["difficulte"] == "difficile"


@pytest.mark.parametrize("corps", [
    {"enonce": ""}, {"enonce": "   "}, {"bloom": "retenir"}, {"difficulte": "extreme"},
    {"points_attribues": 0}, {"points_attribues": 50},
])
def test_modification_invalide_refusee(client, prof, brouillon, corps):
    did, qids = brouillon
    r = client.patch(f"/devoirs/{did}/questions/{qids[0]}", headers=prof, json=corps)
    assert r.status_code == 422
    assert _questions(client, prof, did)[0]["enonce"] == "Question 1 ?"


# ── Supprimer ─────────────────────────────────────────────────────────────────
def test_supprimer_renumerote(client, prof, brouillon):
    did, qids = brouillon
    assert client.delete(f"/devoirs/{did}/questions/{qids[0]}", headers=prof).status_code == 200
    qs = _questions(client, prof, did)
    assert [(q["id"], q["numero_ordre"]) for q in qs] == [(qids[1], 1), (qids[2], 2)]


# ── Régénérer ─────────────────────────────────────────────────────────────────
def test_regenerer_remplace_sur_place(client, prof, brouillon, monkeypatch):
    did, qids = brouillon
    appels = []

    def regenerer(pdf, nom, source, a_eviter):
        appels.append((nom, source, sorted(a_eviter)))
        return {"question": "Nouvelle question ?", "reponse": "Nouvelle réponse",
                "source": "Nouvelle citation du cours", "bloom": "analyser", "difficulte": "difficile"}

    monkeypatch.setattr(services, "regenerer_question", regenerer)
    r = client.post(f"/devoirs/{did}/questions/{qids[1]}/regenerer", headers=prof)
    assert r.status_code == 200, r.text
    q = r.json()
    assert (q["id"], q["numero_ordre"], q["enonce"], q["reponse_attendue"], q["bloom"]) == (
        qids[1], 2, "Nouvelle question ?", "Nouvelle réponse", "analyser")
    # Même cours, même partie (ancienne source), sans reprendre les questions du test
    assert appels == [("cours.pdf", "Citation 2 du cours", ["Question 1 ?", "Question 2 ?", "Question 3 ?"])]


def test_regeneration_sans_resultat(client, prof, brouillon, monkeypatch):
    did, qids = brouillon
    monkeypatch.setattr(services, "regenerer_question", lambda *a: None)
    assert client.post(f"/devoirs/{did}/questions/{qids[0]}/regenerer", headers=prof).status_code == 502
    assert _questions(client, prof, did)[0]["enonce"] == "Question 1 ?"


# ── Figé après publication ────────────────────────────────────────────────────
def test_devoir_publie_fige(client, prof, brouillon, monkeypatch):
    did, qids = brouillon
    client.post(f"/devoirs/{did}/publier", headers=prof)
    monkeypatch.setattr(services, "regenerer_question", lambda *a: pytest.fail("ne doit pas être appelé"))
    assert client.patch(f"/devoirs/{did}/questions/{qids[0]}", headers=prof,
                        json={"enonce": "Autre"}).status_code == 409
    assert client.delete(f"/devoirs/{did}/questions/{qids[0]}", headers=prof).status_code == 409
    assert client.post(f"/devoirs/{did}/questions/{qids[0]}/regenerer", headers=prof).status_code == 409
    assert client.post(f"/devoirs/{did}/generer", headers=prof, data={"nb_questions": "1"},
                       files={"fichier": ("cours.pdf", PDF, "application/pdf")}).status_code == 409
    assert client.post(f"/devoirs/{did}/publier", headers=prof).status_code == 409
    assert _questions(client, prof, did)[0]["enonce"] == "Question 1 ?"


# ── Droits ────────────────────────────────────────────────────────────────────
def _actions(did, qid):
    return [("PATCH", f"/devoirs/{did}/questions/{qid}", {"json": {"enonce": "X"}}),
            ("DELETE", f"/devoirs/{did}/questions/{qid}", {}),
            ("POST", f"/devoirs/{did}/questions/{qid}/regenerer", {}),
            ("POST", f"/devoirs/{did}/publier", {})]


def test_reserve_a_l_enseignant_du_devoir(client, eleve, autre_prof, brouillon, monkeypatch):  # noqa: F811
    did, qids = brouillon
    monkeypatch.setattr(services, "regenerer_question", lambda *a: pytest.fail("ne doit pas être appelé"))
    for methode, chemin, kw in _actions(did, qids[0]):
        assert client.request(methode, chemin, headers=eleve, **kw).status_code == 403, chemin
        assert client.request(methode, chemin, headers=autre_prof, **kw).status_code == 404, chemin


def test_question_d_un_autre_devoir(client, prof, brouillon):
    did, _ = brouillon
    autre = client.post("/devoirs", headers=prof, json={"titre": "Autre"}).json()["id"]
    q_demo = client.get("/devoirs/1/questions", headers=prof).json()[0]["id"]   # devoir 1, publié
    for methode, chemin, kw in _actions(autre, q_demo)[:3]:
        assert client.request(methode, chemin, headers=prof, **kw).status_code == 404, chemin
    assert did != autre


# ── Moteur : regenerer_question (src/api/rag.py) ──────────────────────────────
SECTIONS = ["## Dérivée\n\nLa dérivée de f en a est la limite du taux d'accroissement quand h tend vers 0.",
            "## Continuité\n\nUne fonction dérivable en a est continue en a ; la réciproque est fausse."]


def _modele(monkeypatch, sorties):
    monkeypatch.setattr(rag, "_sections_du_pdf", lambda contenu: [rag.Section(t) for t in SECTIONS])
    prompts = []

    class FauxLLM:
        def __init__(self, **kw):
            self.kw = kw

        def invoke(self, messages):
            prompts.append((messages[0].content, self.kw["temperature"]))
            return SimpleNamespace(content=json.dumps({"questions": sorties.pop(0)}))

    monkeypatch.setattr(rag, "ChatOllama", FauxLLM)
    return prompts


def _q(question, source):
    return {"question": question, "raisonnement": "", "reponse": "R", "source": source,
            "bloom": "comprendre", "difficulte": "moyen"}


def test_moteur_meme_partie_du_cours_et_sans_doublon(monkeypatch):
    prompts = _modele(monkeypatch, [[
        _q("Quel lien entre dérivabilité et continuité ?", "Une fonction dérivable en a est continue en a"),
        _q("La réciproque est-elle vraie ?", "réciproque est fausse"),        # source trop courte
        _q("Une fonction dérivable est-elle continue ?", "Une fonction dérivable en a est continue en a"),
    ]])
    q, rapport = rag.regenerer_question(b"%PDF", "cours.pdf",
                                        source="Une fonction dérivable en a est continue en a",
                                        a_eviter=["Quel lien entre dérivabilité et continuité ?"])
    assert q["question"] == "Une fonction dérivable est-elle continue ?"
    assert rapport["ecartees_doublon"] == 1 and rapport["ecartees_source_introuvable"] == 1
    texte, temperature = prompts[0]
    assert "Une fonction dérivable en a est continue" in texte.split("Texte :")[1]   # même section
    assert "- Quel lien entre dérivabilité et continuité ?" in texte                 # à ne pas reprendre
    assert temperature == rag.TEMPERATURE_REGENERATION > rag.OLLAMA_TEMPERATURE


def test_moteur_deux_essais_puis_abandon(monkeypatch):
    doublon = [_q("Quel lien entre dérivabilité et continuité ?", "Une fonction dérivable en a est continue en a")]
    _modele(monkeypatch, [list(doublon), list(doublon)])
    q, rapport = rag.regenerer_question(b"%PDF", "cours.pdf", source=None,
                                        a_eviter=["Quel lien entre dérivabilité et continuité ?"])
    assert q is None and rapport["sections_interrogees"] == 2 and rapport["obtenues"] == 0
