"""
GEN-07 : télécharge le corpus de cours du dataset dans corpus/<domaine>/ (ignoré par Git).

    CORPUS_CONTACT=prenom.nom@univ.fr python scripts/telecharger_corpus_gen07.py
    python scripts/telecharger_corpus_gen07.py --verifier       # contrôle la liste, sans réseau

La liste, avec la source, la langue, le niveau et la licence de chaque cours, est dans
scripts/corpus_gen07.json. Les PDF ne sont pas commités : le dépôt est public et les
licences (CC BY-NC-SA pour Exo7, CC BY-SA pour Wikipédia) imposent des conditions de
redistribution. Un fichier déjà présent n'est pas retéléchargé : le script peut être
interrompu et relancé.

Wikipédia limite fortement les clients anonymes (erreur 429) et demande un moyen de
contact dans l'en-tête User-Agent : renseigner CORPUS_CONTACT (adresse ou page du
projet). Le script attend entre deux téléchargements et respecte Retry-After.

Les cours du banc de mesure (cours_test/) sont exclus : GEN-08 compare le modèle ajusté
au modèle de base sur des cours absents de l'entraînement.
"""

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from collections import Counter
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
DOSSIER = RACINE / "corpus"
MANIFESTE = Path(__file__).resolve().parent / "corpus_gen07.json"

CHAMPS = ("fichier", "url", "titre", "domaine", "langue", "niveau", "source", "licence")
DOMAINES = {"maths", "physique_chimie", "svt", "histoire", "geographie", "ses",
            "philosophie", "informatique"}
LANGUES = {"fr", "en"}

# Cours du banc de mesure (scripts/cours_test.json) : jamais dans le dataset
EXCLUS = {
    "https://exo7.emath.fr/cours/ch_int.pdf",
    "https://exo7.emath.fr/cours/ch_suites.pdf",
    "https://exo7.emath.fr/cours/ch_derivee.pdf",
    "https://exo7.emath.fr/cours/ch_equadiff.pdf",
    "https://fr.wikipedia.org/api/rest_v1/page/pdf/Photosynth%C3%A8se",
    "https://fr.wikipedia.org/api/rest_v1/page/pdf/R%C3%A9volution_fran%C3%A7aise",
    "https://fr.wikipedia.org/api/rest_v1/page/pdf/Lois_du_mouvement_de_Newton",
}

ESSAIS = 4                 # tentatives par fichier en cas de 429 / 503
ATTENTE_DEFAUT = 60        # secondes, si le serveur ne donne pas Retry-After


def charger(chemin: Path = MANIFESTE) -> list[dict]:
    return json.loads(chemin.read_text(encoding="utf-8"))


def verifier(entrees: list[dict]) -> list[str]:
    """Erreurs de la liste (vide si elle est correcte)."""
    erreurs = []
    vus_fichiers, vus_urls = set(), set()
    for i, e in enumerate(entrees):
        ou = f"entrée {i} ({e.get('fichier', '?')})"
        manquants = [c for c in CHAMPS if not str(e.get(c) or "").strip()]
        if manquants:
            erreurs.append(f"{ou} : champ(s) manquant(s) {', '.join(manquants)}")
            continue
        if e["domaine"] not in DOMAINES:
            erreurs.append(f"{ou} : domaine inconnu « {e['domaine']} »")
        if e["langue"] not in LANGUES:
            erreurs.append(f"{ou} : langue inconnue « {e['langue']} »")
        if not e["fichier"].startswith(e["domaine"] + "/") or not e["fichier"].endswith(".pdf"):
            erreurs.append(f"{ou} : le fichier doit être <domaine>/<nom>.pdf")
        if e["url"] in EXCLUS:
            erreurs.append(f"{ou} : cours du banc de mesure, exclu du dataset")
        if e["fichier"] in vus_fichiers:
            erreurs.append(f"{ou} : fichier en double")
        if e["url"] in vus_urls:
            erreurs.append(f"{ou} : URL en double")
        vus_fichiers.add(e["fichier"])
        vus_urls.add(e["url"])
    return erreurs


def entetes() -> dict:
    contact = os.environ.get("CORPUS_CONTACT", "").strip()
    agent = "corpus-gen07/1.0 (usage pedagogique"
    agent += f"; {contact})" if contact else ")"
    return {"User-Agent": agent}


def _attente(err: urllib.error.HTTPError) -> float:
    try:
        return float(err.headers.get("Retry-After") or ATTENTE_DEFAUT)
    except ValueError:
        return ATTENTE_DEFAUT


def telecharger(entree: dict, dossier: Path = DOSSIER, ouvrir=urllib.request.urlopen,
                dormir=time.sleep) -> str:
    """Télécharge un cours. Retourne « present », « ok » ou « erreur »."""
    cible = dossier / entree["fichier"]
    if cible.exists() and cible.stat().st_size > 0:
        return "present"
    for essai in range(1, ESSAIS + 1):
        try:
            req = urllib.request.Request(entree["url"], headers=entetes())
            with ouvrir(req, timeout=180) as rep:
                contenu = rep.read()
            break
        except urllib.error.HTTPError as e:
            if e.code in (429, 503) and essai < ESSAIS:
                attente = _attente(e)
                print(f"[...]  {entree['fichier']} : {e.code}, nouvel essai dans {attente:.0f} s")
                dormir(attente)
                continue
            print(f"[ERR]  {entree['fichier']} : {e}", file=sys.stderr)
            return "erreur"
        except Exception as e:
            print(f"[ERR]  {entree['fichier']} : {e}", file=sys.stderr)
            return "erreur"
    if not contenu.startswith(b"%PDF"):
        print(f"[ERR]  {entree['fichier']} : la réponse n'est pas un PDF", file=sys.stderr)
        return "erreur"
    cible.parent.mkdir(parents=True, exist_ok=True)
    cible.write_bytes(contenu)
    print(f"[ok]   {entree['fichier']} ({len(contenu) // 1024} Ko, {entree['licence']})")
    return "ok"


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--verifier", action="store_true", help="contrôle la liste sans rien télécharger")
    p.add_argument("--pause", type=float, default=5.0, help="secondes entre deux téléchargements")
    p.add_argument("--domaine", help="ne télécharger que ce domaine")
    args = p.parse_args()

    entrees = charger()
    erreurs = verifier(entrees)
    for err in erreurs:
        print(f"[liste] {err}", file=sys.stderr)
    repartition = Counter((e["domaine"], e["langue"]) for e in entrees)
    print(f"{len(entrees)} cours : " + ", ".join(f"{d}/{l} {n}" for (d, l), n in sorted(repartition.items())))
    if erreurs or args.verifier:
        return 1 if erreurs else 0

    if not os.environ.get("CORPUS_CONTACT"):
        print("Conseil : renseignez CORPUS_CONTACT (adresse ou page du projet), sinon Wikipédia "
              "risque de refuser les téléchargements (429).", file=sys.stderr)
    choisies = [e for e in entrees if not args.domaine or e["domaine"] == args.domaine]
    bilan = Counter()
    for e in choisies:
        etat = telecharger(e)
        bilan[etat] += 1
        if etat != "present":
            time.sleep(args.pause)
    DOSSIER.mkdir(exist_ok=True)
    (DOSSIER / "LISEZMOI.txt").write_text(
        "Corpus GEN-07 téléchargé par scripts/telecharger_corpus_gen07.py.\n"
        "NE PAS COMMITER. Sources et licences : scripts/corpus_gen07.json\n", encoding="utf-8")
    print(f"\n{bilan['ok']} téléchargés, {bilan['present']} déjà présents, "
          f"{bilan['erreur']} en erreur, dans {DOSSIER}")
    return 0 if not bilan["erreur"] else 1


if __name__ == "__main__":
    sys.exit(main())
