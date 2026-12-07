"""
Charge les données figées du scénario 1 (un examen, 30 copies) dans la base de la plateforme.

    docker compose exec api python scripts/demo/charger_scenario1.py
    docker compose exec api python scripts/demo/charger_scenario1.py --enseignant marie.dupont@testguard.ai

Ce que fait le script :
  1. crée le devoir et ses 5 questions pour l'enseignant indiqué (par défaut le compte de
     démonstration créé par DEMO_SEED=1). C'est la seule étape écrite directement en base :
     l'API ne permet pas encore de saisir des questions à la main (GEN-04, J4) ;
  2. crée 30 comptes étudiants (scenario1.etudiantNN@testguard.ai, mots de passe aléatoires
     non affichés : ces comptes ne servent qu'au dépôt) ;
  3. dépose chaque copie par l'API (POST /soumissions), exactement comme un étudiant :
     la détection IA du pôle Évaluation est donc lancée par le vrai code, sur chaque copie.

Le résultat attendu est dans scenario1/verite_terrain.json : seule la copie 30 contient
des réponses écrites par une IA (questions 4 et 5).

Le script refuse de tourner deux fois sur la même base (devoir déjà présent).
"""

import argparse
import json
import secrets
import sqlite3
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RACINE))

from fastapi.testclient import TestClient  # noqa: E402

from src.web.back import main  # noqa: E402

DONNEES = Path(__file__).resolve().parent / "scenario1" / "donnees.json"


def main_cli() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--enseignant", default="marie.dupont@testguard.ai",
                   help="e-mail de l'enseignant propriétaire du devoir")
    args = p.parse_args()
    d = json.loads(DONNEES.read_text(encoding="utf-8"))

    with TestClient(main.app) as client:          # démarre l'API : init_db, préchargement
        db = sqlite3.connect(main.DB)
        db.row_factory = sqlite3.Row
        prof = db.execute("SELECT id FROM Utilisateur WHERE email=? AND role='teacher'",
                          (args.enseignant,)).fetchone()
        if not prof:
            print(f"[ERR] aucun enseignant {args.enseignant} : lancer la plateforme avec "
                  "DEMO_SEED=1 et DEMO_PASSWORD, ou passer --enseignant", file=sys.stderr)
            return 1
        if db.execute("SELECT 1 FROM Devoir WHERE titre=? AND cree_par_id=?",
                      (d["titre"], prof["id"])).fetchone():
            print(f"[ERR] le devoir « {d['titre']} » existe déjà : scénario déjà chargé", file=sys.stderr)
            return 1

        # 1. Devoir et questions
        cur = db.execute("INSERT INTO Devoir(titre, description, cree_par_id) VALUES(?,?,?)",
                         (d["titre"], "Scénario 1 de la recette : données figées (voir scripts/demo).",
                          prof["id"]))
        devoir_id = cur.lastrowid
        qid = {}
        for q in d["questions"]:
            cur = db.execute("INSERT INTO Question(devoir_id, numero_ordre, enonce, reponse_attendue, "
                             "points_attribues) VALUES(?,?,?,?,?)",
                             (devoir_id, q["numero"], q["enonce"], q["reponse_attendue"], q["points"]))
            qid[q["numero"]] = cur.lastrowid
        db.commit()
        print(f"[ok]  devoir {devoir_id} : {len(qid)} questions")

        # 2 et 3. Comptes étudiants puis dépôt des copies par l'API
        for c in d["copies"]:
            mdp = secrets.token_urlsafe(16)
            if db.execute("SELECT 1 FROM Utilisateur WHERE email=?", (c["email"],)).fetchone():
                db.execute("UPDATE Utilisateur SET mot_de_passe_hash=? WHERE email=?",
                           (main.pwd.hash(mdp), c["email"]))
            else:
                db.execute("INSERT INTO Utilisateur(nom, email, mot_de_passe_hash, role) VALUES(?,?,?,?)",
                           (c["etudiant"], c["email"], main.pwd.hash(mdp), "student"))
            db.commit()
            r = client.post("/auth/login", data={"username": c["email"], "password": mdp})
            r.raise_for_status()
            jeton = r.json()["access_token"]
            r = client.post("/soumissions", headers={"Authorization": f"Bearer {jeton}"},
                            json={"devoir_id": devoir_id,
                                  "reponses": [{"question_id": qid[x["question"]], "texte": x["texte"]}
                                               for x in c["reponses"]]})
            r.raise_for_status()
            rapport = db.execute("SELECT statut_analyse, score_ia_global FROM RapportDetectionIA "
                                 "WHERE soumission_id=?", (r.json()["id"],)).fetchone()
            score = "—" if rapport["score_ia_global"] is None else f"{rapport['score_ia_global']:.3f}"
            print(f"[ok]  copie {c['copie']:02d} déposée · détection : {rapport['statut_analyse']} · score {score}")
        db.close()
    print("Terminé. Se connecter en enseignant, ouvrir Copies et filtrer sur le devoir du scénario 1.")
    return 0


if __name__ == "__main__":
    sys.exit(main_cli())
