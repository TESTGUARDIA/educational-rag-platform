"""
GEN-05 : accord entre les niveaux donnés par le modèle et ceux d'un enseignant.

Critère du CDC v2 : accord ≥ 70 % avec l'annotation d'un enseignant sur 50 questions.

1. Générer des questions avec scripts/mesurer_generation.py (elles sont gardées dans
   sortie_banc/mesures_generation/*.json).
2. Exporter un échantillon à annoter. L'enseignant ne voit pas les niveaux du modèle :

       python scripts/accord_gen05.py exporter sortie_banc/mesures_generation/*.json --n 50

   → sortie_banc/accord_gen05/annotation_enseignant.csv  (à envoyer à l'enseignant)
   → sortie_banc/accord_gen05/etiquettes_modele.json     (à garder, ne pas envoyer)

3. L'enseignant remplit les colonnes bloom_enseignant et difficulte_enseignant
   (Excel ou LibreOffice ; un mot ou un numéro : 1 = mémoriser … 6 = créer,
   1 = facile … 3 = difficile).
4. Comparer :

       python scripts/accord_gen05.py comparer

Sortie : accord brut et kappa de Cohen pour Bloom et pour la difficulté, accord à
un niveau près, matrice de confusion, et la liste des désaccords.
"""

import argparse
import csv
import json
import random
import sys
from collections import Counter
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))

from src.api.rag import BLOOM, DIFFICULTES, _normaliser  # noqa: E402

DOSSIER = RACINE / "sortie_banc" / "accord_gen05"
CSV_ENSEIGNANT = "annotation_enseignant.csv"
ETIQUETTES = "etiquettes_modele.json"
CIBLE = 0.70

CONSIGNE = (
    "Bloom : memoriser (restituer une définition, un fait) ; comprendre (expliquer, reformuler) ; "
    "appliquer (utiliser une méthode sur un cas) ; analyser (décomposer, comparer) ; "
    "evaluer (juger, justifier, critiquer) ; creer (concevoir, proposer). "
    "Difficulté : facile ; moyen ; difficile, pour un étudiant qui a suivi le cours."
)


def niveau_enseignant(valeur: str, echelle: list[str]) -> str | None:
    """« Évaluer », « evaluation » ou « 5 » → « evaluer » ; None si vide ou inconnu."""
    v = (valeur or "").strip()
    if v.isdigit() and 1 <= int(v) <= len(echelle):
        return echelle[int(v) - 1]
    return _normaliser(v, echelle)


def kappa(paires: list[tuple[str, str]]) -> float:
    """Kappa de Cohen : accord corrigé du hasard (1 = parfait, 0 = pas mieux que le hasard)."""
    n = len(paires)
    if not n:
        return float("nan")
    observe = sum(a == b for a, b in paires) / n
    ca, cb = Counter(a for a, _ in paires), Counter(b for _, b in paires)
    attendu = sum(ca[k] * cb[k] for k in ca) / (n * n)
    return 1.0 if attendu == 1 else (observe - attendu) / (1 - attendu)


def mesurer(paires: list[tuple[str, str]], echelle: list[str]) -> dict:
    n = len(paires)
    rang = {v: i for i, v in enumerate(echelle)}
    return {
        "n": n,
        "accord": sum(a == b for a, b in paires) / n if n else float("nan"),
        "accord_a_un_niveau_pres": sum(abs(rang[a] - rang[b]) <= 1 for a, b in paires) / n if n else float("nan"),
        "kappa": kappa(paires),
        "confusion": {m: {e: sum(1 for a, b in paires if a == m and b == e) for e in echelle} for m in echelle},
    }


# ── exporter ──────────────────────────────────────────────────────────────────
def exporter(fichiers: list[Path], n: int, graine: int, dossier: Path) -> None:
    questions = []
    for f in fichiers:
        for r in json.loads(f.read_text(encoding="utf-8")).get("rapports", []):
            for q in r.get("questions", []):
                questions.append({**q, "cours": r.get("fichier", f.stem), "modele": r.get("modele", "")})
    if not questions:
        sys.exit("Aucune question : relancer scripts/mesurer_generation.py (il garde les questions depuis GEN-05).")
    if len(questions) < n:
        print(f"Attention : {len(questions)} questions seulement, le CDC en demande {n}.")
    echantillon = random.Random(graine).sample(questions, min(n, len(questions)))

    dossier.mkdir(parents=True, exist_ok=True)
    # Point-virgule et BOM : le fichier s'ouvre tel quel dans un Excel français
    with open(dossier / CSV_ENSEIGNANT, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["id", "cours", "question", "reponse_attendue", "bloom_enseignant", "difficulte_enseignant"])
        for i, q in enumerate(echantillon, 1):
            w.writerow([i, q["cours"], q["question"], q.get("reponse", ""), "", ""])
        w.writerow([])
        w.writerow(["", "Consigne", CONSIGNE])
    etiquettes = {str(i): {k: q.get(k) for k in ("bloom", "difficulte", "bloom_origine", "bloom_verbe", "modele", "cours")}
                  for i, q in enumerate(echantillon, 1)}
    (dossier / ETIQUETTES).write_text(json.dumps(etiquettes, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{len(echantillon)} questions → {dossier / CSV_ENSEIGNANT}\n"
          f"Étiquettes du modèle (ne pas envoyer) → {dossier / ETIQUETTES}")


# ── comparer ──────────────────────────────────────────────────────────────────
def lire_annotations(chemin: Path) -> dict[str, dict]:
    texte = chemin.read_text(encoding="utf-8-sig")
    separateur = ";" if texte.split("\n", 1)[0].count(";") >= texte.split("\n", 1)[0].count(",") else ","
    lignes = csv.DictReader(texte.splitlines(), delimiter=separateur)
    return {l["id"].strip(): l for l in lignes if (l.get("id") or "").strip().isdigit()}


def comparer(dossier: Path) -> dict:
    modele = json.loads((dossier / ETIQUETTES).read_text(encoding="utf-8"))
    enseignant = lire_annotations(dossier / CSV_ENSEIGNANT)
    paires = {"bloom": [], "difficulte": [], "verbe": []}
    desaccords, ignorees = [], []
    for i, m in modele.items():
        ligne = enseignant.get(i)
        if not ligne:
            ignorees.append(i)
            continue
        for champ, echelle in (("bloom", BLOOM), ("difficulte", DIFFICULTES)):
            e = niveau_enseignant(ligne.get(f"{champ}_enseignant", ""), echelle)
            if e is None:
                ignorees.append(f"{i}:{champ}")
                continue
            paires[champ].append((m[champ], e))
            if champ == "bloom" and m.get("bloom_verbe"):     # la règle sur le verbe, pour comparaison
                paires["verbe"].append((m["bloom_verbe"], e))
            if m[champ] != e:
                desaccords.append((i, champ, m[champ], e, ligne.get("question", "")))

    resultats = {"bloom": mesurer(paires["bloom"], BLOOM), "difficulte": mesurer(paires["difficulte"], DIFFICULTES),
                 "bloom_par_verbe": mesurer(paires["verbe"], BLOOM),
                 "non_annotees": ignorees, "desaccords": desaccords}
    afficher(resultats)
    (dossier / "resultat_accord.json").write_text(json.dumps(resultats, ensure_ascii=False, indent=2),
                                                   encoding="utf-8")
    return resultats


def pct(x: float) -> str:
    return "—" if x != x else f"{100 * x:.0f} %"


def afficher(res: dict) -> None:
    print("## GEN-05 : accord modèle / enseignant\n")
    print("| Annotation | Questions | Accord | Cible | À un niveau près | Kappa de Cohen |")
    print("|---|---|---|---|---|---|")
    for champ in ("bloom", "difficulte"):
        r = res[champ]
        ok = "atteinte" if r["n"] and r["accord"] >= CIBLE else "non atteinte"
        print(f"| {champ} | {r['n']} | {pct(r['accord'])} | ≥ 70 % ({ok}) | "
              f"{pct(r['accord_a_un_niveau_pres'])} | {r['kappa']:.2f} |")
    v = res["bloom_par_verbe"]
    if v["n"]:
        print(f"\nPour comparaison, la règle sur le verbe seule : {pct(v['accord'])} d'accord sur Bloom "
              f"({v['n']} questions où un verbe est reconnu, kappa {v['kappa']:.2f}).")
    if res["non_annotees"]:
        print(f"\nNon annotées ou illisibles : {', '.join(res['non_annotees'])}")
    print("\nMatrice Bloom (lignes : modèle, colonnes : enseignant)\n")
    print("| | " + " | ".join(BLOOM) + " |\n|---" * 1 + "|---" * len(BLOOM) + "|")
    for m in BLOOM:
        print(f"| {m} | " + " | ".join(str(res['bloom']['confusion'][m][e]) for e in BLOOM) + " |")
    if res["desaccords"]:
        print("\nDésaccords :")
        for i, champ, m, e, q in res["desaccords"]:
            print(f"  #{i} {champ} : modèle {m}, enseignant {e} — {q[:90]}")


def main(argv=None):
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sous = ap.add_subparsers(dest="action", required=True)
    ex = sous.add_parser("exporter", help="échantillon à faire annoter par un enseignant")
    ex.add_argument("mesures", nargs="+", type=Path, help="JSON écrits par scripts/mesurer_generation.py")
    ex.add_argument("--n", type=int, default=50)
    ex.add_argument("--graine", type=int, default=0)
    ex.add_argument("--dossier", type=Path, default=DOSSIER)
    co = sous.add_parser("comparer", help="accord entre le modèle et l'enseignant")
    co.add_argument("--dossier", type=Path, default=DOSSIER)
    a = ap.parse_args(argv)
    if a.action == "exporter":
        exporter(a.mesures, a.n, a.graine, a.dossier)
    else:
        comparer(a.dossier)


if __name__ == "__main__":
    main()
