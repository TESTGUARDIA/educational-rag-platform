"""
Génération en arrière-plan : POST /devoirs/{did}/generer avec arriere_plan=true répond
tout de suite (202) ; l'enseignant suit l'état sur GET /generations/{gid}.

Le TestClient exécute les tâches de fond juste après la réponse : à la requête
suivante, la génération est déjà terminée (ou en erreur).
"""

import sqlite3
from contextlib import closing

from src.web.back import main, services

from .conftest import PDF


def _creer_devoir(client, prof):
    r = client.post("/devoirs", json={"titre": "Devoir test"}, headers=prof)
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _lancer(client, prof, did, nb=3, **donnees):
    return client.post(f"/devoirs/{did}/generer", headers=prof,
                       files={"fichier": ("cours.pdf", PDF, "application/pdf")},
                       data={"nb_questions": str(nb), "arriere_plan": "true", **donnees})


def test_reponse_immediate_puis_questions(client, prof, eleve, faux_modeles):
    did = _creer_devoir(client, prof)
    r = _lancer(client, prof, did, nb=3)
    assert r.status_code == 202, r.text
    corps = r.json()
    assert corps["statut"] == "en_attente" and corps["devoir_id"] == did
    assert "questions" not in corps

    g = client.get(f"/generations/{corps['generation_id']}", headers=prof).json()
    assert g["statut"] == "terminée"
    assert g["nb_demandees"] == 3 and g["nb_generees"] == 3
    assert g["message"] is None and g["date_debut"] and g["date_fin"]
    assert [q["numero_ordre"] for q in g["questions"]] == [1, 2, 3]
    assert g["questions"][0]["source"] == "Citation 1 du cours"
    assert faux_modeles["generer"] == [("cours.pdf", 3)]

    # Les questions sont celles du devoir, visibles par l'élève comme en mode synchrone
    assert len(client.get(f"/devoirs/{did}/questions", headers=eleve).json()) == 3


def test_document_deja_depose_et_numerotation(client, prof, faux_modeles):
    r = client.post("/documents", headers=prof,
                    files=[("files", ("chap1.pdf", PDF, "application/pdf"))])
    doc_id = r.json()["sauvegardes"][0]["id"]
    did = _creer_devoir(client, prof)

    _lancer(client, prof, did, nb=2)
    r = client.post(f"/devoirs/{did}/generer", headers=prof,
                    data={"document_id": str(doc_id), "nb_questions": "2", "arriere_plan": "true"})
    assert r.status_code == 202, r.text
    assert r.json()["document_id"] == doc_id
    g = client.get(f"/generations/{r.json()['generation_id']}", headers=prof).json()
    assert [q["numero_ordre"] for q in g["questions"]] == [1, 2, 3, 4]
    assert faux_modeles["generer"][-1] == ("chap1.pdf", 2)


def test_entrees_invalides_refusees_avant_le_lancement(client, prof, faux_modeles):
    did = _creer_devoir(client, prof)
    r = client.post(f"/devoirs/{did}/generer", headers=prof,
                    files={"fichier": ("x.pdf", b"pas un pdf", "application/pdf")},
                    data={"arriere_plan": "true"})
    assert r.status_code == 400
    assert _lancer(client, prof, did, nb=21).status_code == 400      # GEN-01 : ≤ 20
    assert faux_modeles["generer"] == []
    assert client.get(f"/devoirs/{did}/generations", headers=prof).json() == []


def test_service_injoignable_message_clair(client, prof, monkeypatch):
    """Mode dégradé : Ollama arrêté -> l'API reste debout et l'enseignant sait quoi faire."""
    def panne(*a):
        raise ConnectionError("Ollama injoignable")
    monkeypatch.setattr(services, "generer_questions", panne)

    did = _creer_devoir(client, prof)
    r = _lancer(client, prof, did)
    assert r.status_code == 202
    g = client.get(f"/generations/{r.json()['generation_id']}", headers=prof).json()
    assert g["statut"] == "erreur" and g["nb_generees"] == 0
    assert "injoignable" in g["message"] and "réessayez" in g["message"]
    assert "questions" not in g
    assert client.get(f"/devoirs/{did}/questions", headers=prof).json() == []

    # L'API répond toujours normalement
    assert client.get("/devoirs", headers=prof).status_code == 200


def test_aucune_question_exploitable(client, prof, monkeypatch):
    monkeypatch.setattr(services, "generer_questions", lambda *a: [])
    did = _creer_devoir(client, prof)
    gid = _lancer(client, prof, did).json()["generation_id"]
    g = client.get(f"/generations/{gid}", headers=prof).json()
    assert g["statut"] == "erreur" and "aucune question" in g["message"]


def test_autre_erreur_du_modele(client, prof, monkeypatch):
    def panne(*a):
        raise ValueError("JSON invalide")
    monkeypatch.setattr(services, "generer_questions", panne)
    did = _creer_devoir(client, prof)
    gid = _lancer(client, prof, did).json()["generation_id"]
    g = client.get(f"/generations/{gid}", headers=prof).json()
    assert g["statut"] == "erreur" and g["message"] == "Génération impossible : ValueError : JSON invalide"


def test_historique_du_devoir(client, prof, faux_modeles):
    did = _creer_devoir(client, prof)
    g1 = _lancer(client, prof, did, nb=1).json()["generation_id"]
    g2 = _lancer(client, prof, did, nb=2).json()["generation_id"]
    liste = client.get(f"/devoirs/{did}/generations", headers=prof).json()
    assert [g["id"] for g in liste] == [g2, g1]
    assert [g["statut"] for g in liste] == ["terminée", "terminée"]


def _autre_prof(client, admin):
    compte = {"nom": "Paul Martin", "email": "paul.martin@testguard.ai",
              "role": "teacher", "mot_de_passe": "mdp-autre-prof"}
    assert client.post("/admin/utilisateurs", headers=admin, json=compte).status_code == 201
    r = client.post("/auth/login", data={"username": compte["email"], "password": compte["mot_de_passe"]})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_reserve_a_l_enseignant_du_devoir(client, prof, eleve, admin, faux_modeles):
    did = _creer_devoir(client, prof)
    gid = _lancer(client, prof, did).json()["generation_id"]

    assert client.get(f"/generations/{gid}", headers=eleve).status_code == 403
    assert client.get(f"/devoirs/{did}/generations", headers=eleve).status_code == 403

    # Un autre enseignant ne voit ni la génération ni l'historique du devoir
    paul = _autre_prof(client, admin)
    assert client.get(f"/generations/{gid}", headers=paul).status_code == 404
    assert client.get(f"/devoirs/{did}/generations", headers=paul).status_code == 404
    assert _lancer(client, paul, did).status_code == 404

    assert client.get("/generations/9999", headers=prof).status_code == 404


def test_redemarrage_marque_les_generations_interrompues(client, prof, faux_modeles):
    did = _creer_devoir(client, prof)
    with closing(sqlite3.connect(main.DB)) as con:
        for statut in ("en_attente", "en_cours", "terminée"):
            con.execute("INSERT INTO Generation(devoir_id, nb_demandees, statut) VALUES(?,?,?)",
                        (did, 3, statut))
        con.commit()

    main.init_db()      # ce que fait le démarrage de l'API

    liste = client.get(f"/devoirs/{did}/generations", headers=prof).json()
    statuts = sorted((g["statut"], g["message"] or "") for g in liste)
    assert [s for s, _ in statuts] == ["erreur", "erreur", "terminée"]
    assert all("redémarrage" in m for s, m in statuts if s == "erreur")


def test_mode_synchrone_inchange(client, prof, faux_modeles):
    """Sans arriere_plan, la route garde son comportement (front React, scripts, tests J1)."""
    did = _creer_devoir(client, prof)
    r = client.post(f"/devoirs/{did}/generer", headers=prof,
                    files={"fichier": ("cours.pdf", PDF, "application/pdf")},
                    data={"nb_questions": "2"})
    assert r.status_code == 200 and r.json()["nb_generees"] == 2
    assert client.get(f"/devoirs/{did}/generations", headers=prof).json() == []
