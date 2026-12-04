"""
J2-01 · Rôle administrateur (CDC §4) : migration du schéma, gestion des comptes,
suppression des données sur demande (ENF-02, ENF-13), supervision du stockage.
"""

import os
import sqlite3

from src.web.back import main

from .conftest import MDP_DEMO, PDF, ADMIN_EMAIL


def _id(client, admin, email):
    return next(u["id"] for u in client.get("/admin/utilisateurs", headers=admin).json()
                if u["email"] == email)


# ─── Migration ─────────────────────────────────────────────────────────────────
ANCIEN_SCHEMA = """
CREATE TABLE Utilisateur (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nom TEXT NOT NULL,
    email TEXT UNIQUE NOT NULL,
    mot_de_passe_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('teacher','student')),
    date_creation TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
INSERT INTO Utilisateur(nom,email,mot_de_passe_hash,role) VALUES('Prof','prof@t.ai','h','teacher');
INSERT INTO Utilisateur(nom,email,mot_de_passe_hash,role) VALUES('Élève','eleve@t.ai','h','student');
"""


def _schema_utilisateur(db):
    con = sqlite3.connect(db)
    try:
        return con.execute("SELECT sql FROM sqlite_master WHERE name='Utilisateur'").fetchone()[0]
    finally:
        con.close()


def test_migration_base_existante(monkeypatch, tmp_path):
    db = str(tmp_path / "ancienne.db")
    con = sqlite3.connect(db)
    con.executescript(ANCIEN_SCHEMA)
    con.close()
    monkeypatch.setattr(main, "DB", db)
    main.init_db()
    main.init_db()                                   # idempotente
    assert "'admin'" in _schema_utilisateur(db)
    con = sqlite3.connect(db)
    lignes = con.execute("SELECT id, email, role FROM Utilisateur ORDER BY id").fetchall()
    con.close()
    # Comptes conservés avec leurs id (référencés par les autres tables), admin ajouté
    assert lignes[:2] == [(1, "prof@t.ai", "teacher"), (2, "eleve@t.ai", "student")]
    assert (ADMIN_EMAIL, "admin") in [ligne[1:] for ligne in lignes]


def test_migration_base_vide(monkeypatch, tmp_path):
    db = str(tmp_path / "vide.db")
    monkeypatch.setattr(main, "DB", db)
    main.init_db()
    assert "'admin'" in _schema_utilisateur(db)


def test_pas_d_admin_sans_variables(monkeypatch, tmp_path, caplog):
    monkeypatch.setattr(main, "DB", str(tmp_path / "sans_admin.db"))
    monkeypatch.delenv("ADMIN_EMAIL")
    main.init_db()
    con = sqlite3.connect(main.DB)
    assert con.execute("SELECT COUNT(*) FROM Utilisateur WHERE role='admin'").fetchone()[0] == 0
    con.close()
    assert "ADMIN_EMAIL" in caplog.text


# ─── Gestion des comptes ───────────────────────────────────────────────────────
def test_liste_sans_hash(client, admin):
    comptes = client.get("/admin/utilisateurs", headers=admin).json()
    assert {u["role"] for u in comptes} == {"admin", "teacher", "student"}
    assert all("mot_de_passe_hash" not in u for u in comptes)


def test_creer_compte_puis_se_connecter(client, admin):
    r = client.post("/admin/utilisateurs", headers=admin,
                    json={"nom": "Nouveau Prof", "email": "nouveau@t.ai", "role": "teacher",
                          "mot_de_passe": "initial-123"})
    assert r.status_code == 201, r.text
    assert client.post("/auth/login", data={"username": "nouveau@t.ai",
                                            "password": "initial-123"}).status_code == 200
    # doublon, rôle inconnu, mot de passe trop court
    base = {"nom": "N", "email": "nouveau@t.ai", "role": "teacher", "mot_de_passe": "initial-123"}
    assert client.post("/admin/utilisateurs", headers=admin, json=base).status_code == 409
    assert client.post("/admin/utilisateurs", headers=admin,
                       json={**base, "email": "a@t.ai", "role": "root"}).status_code == 400
    assert client.post("/admin/utilisateurs", headers=admin,
                       json={**base, "email": "b@t.ai", "mot_de_passe": "court"}).status_code == 400


def test_changer_role_effet_immediat(client, admin, eleve):
    uid = client.get("/me", headers=eleve).json()["id"]
    assert client.get("/stats", headers=eleve).status_code == 403
    r = client.patch(f"/admin/utilisateurs/{uid}/role", headers=admin, json={"role": "teacher"})
    assert r.status_code == 200
    assert client.get("/stats", headers=eleve).status_code == 200    # même jeton, rôle relu en base


def test_impossible_de_retirer_le_dernier_admin(client, admin):
    uid = client.get("/me", headers=admin).json()["id"]
    assert client.patch(f"/admin/utilisateurs/{uid}/role", headers=admin,
                        json={"role": "teacher"}).status_code == 409
    assert client.delete(f"/admin/utilisateurs/{uid}/donnees", headers=admin).status_code == 409
    # avec un second admin, c'est possible
    client.post("/admin/utilisateurs", headers=admin,
                json={"nom": "Admin 2", "email": "admin2@t.ai", "role": "admin", "mot_de_passe": "admin-2-mdp"})
    assert client.patch(f"/admin/utilisateurs/{uid}/role", headers=admin,
                        json={"role": "teacher"}).status_code == 200


# ─── Suppression des données sur demande (ENF-02, ENF-13) ──────────────────────
def test_suppression_donnees_etudiant(client, admin, eleve, faux_modeles):
    uid = client.get("/me", headers=eleve).json()["id"]
    qs = client.get("/devoirs/1/questions", headers=eleve).json()
    client.post("/soumissions", headers=eleve,
                json={"devoir_id": 1, "reponses": [{"question_id": q["id"], "texte": "ma réponse"} for q in qs]})
    r = client.delete(f"/admin/utilisateurs/{uid}/donnees", headers=admin)
    assert r.status_code == 200, r.text
    s = r.json()["supprime"]
    # copie de démo (notée, avec correction et rapport) + la nouvelle copie à 4 réponses
    assert s["soumissions"] == 2 and s["reponses"] == len(qs) and s["rapports_ia"] == 2
    assert s["corrections"] == 1
    con = sqlite3.connect(main.DB)
    try:
        for table, cle in (("Soumission", "etudiant_id"), ("Utilisateur", "id")):
            assert con.execute(f"SELECT COUNT(*) FROM {table} WHERE {cle}=?", (uid,)).fetchone()[0] == 0
        assert con.execute("SELECT COUNT(*) FROM ReponseEtudiant WHERE soumission_id NOT IN "
                           "(SELECT id FROM Soumission)").fetchone()[0] == 0
    finally:
        con.close()


def test_suppression_donnees_enseignant(client, admin, prof):
    r = client.post("/documents", headers=prof, files={"files": ("cours.pdf", PDF, "application/pdf")})
    assert r.status_code == 200
    con = sqlite3.connect(main.DB)
    chemin = con.execute("SELECT chemin_stockage FROM Document").fetchone()[0]
    con.close()                     # sous Windows, une connexion ouverte verrouille le fichier
    assert os.path.exists(chemin)
    uid = _id(client, admin, "marie.dupont@testguard.ai")
    s = client.delete(f"/admin/utilisateurs/{uid}/donnees", headers=admin).json()["supprime"]
    assert s["documents"] == 1 and s["fichiers"] == 1 and s["devoirs_detaches"] == 1
    assert not os.path.exists(chemin)
    # le devoir et les copies des étudiants restent
    assert client.get("/admin/stockage", headers=admin).json()["soumissions"] == 4
    assert client.post("/auth/login", data={"username": "marie.dupont@testguard.ai",
                                            "password": MDP_DEMO}).status_code == 401


def test_supprimer_utilisateur_inexistant(client, admin):
    assert client.delete("/admin/utilisateurs/9999/donnees", headers=admin).status_code == 404


# ─── Supervision du stockage ───────────────────────────────────────────────────
def test_stockage(client, admin, prof):
    client.post("/documents", headers=prof, files={"files": ("cours.pdf", PDF, "application/pdf")})
    s = client.get("/admin/stockage", headers=admin).json()
    assert s["documents"] == 1 and s["soumissions"] == 4
    assert s["uploads_octets"] >= len(PDF)
    assert s["utilisateurs"] == {"admin": 1, "teacher": 1, "student": 4}
