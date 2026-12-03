"""
Mesure du rappel de l'anonymisation (preuve pour ENF-02) sur des copies annotées à la main.

    python scripts/mesurer_anonymisation.py <dossier>  [--seuil 0.95]

Le dossier (HORS DÉPÔT pour de vraies copies) contient, pour chaque copie :
    copie01.txt   le texte brut
    copie01.json  {"langue": "fr",
                   "noms_connus": ["Prénom Nom", ...],            (facultatif)
                   "donnees_personnelles": [{"type": "NOM", "valeur": "Prénom Nom"},
                                            {"type": "EMAIL", "valeur": "..."}, ...]}

Une donnée est « trouvée » si sa valeur n'apparaît plus dans le texte anonymisé
(comparaison sans casse). Rappel = trouvées / annotées, par type et au total.
Les valeurs ne sont jamais affichées : seulement des nombres et des noms de fichiers.
Exemple inventé : tests/donnees/anonymisation_exemple/
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.data.anonymisation import TYPES, anonymiser  # noqa: E402


def mesurer(dossier: Path) -> dict:
    annotees, trouvees, manquees = Counter(), Counter(), []
    for txt in sorted(dossier.glob("*.txt")):
        annot_fichier = txt.with_suffix(".json")
        if not annot_fichier.exists():
            raise SystemExit(f"Annotation manquante : {annot_fichier.name}")
        annot = json.loads(annot_fichier.read_text(encoding="utf-8"))
        texte, _ = anonymiser(txt.read_text(encoding="utf-8"), langue=annot.get("langue", "fr"),
                              noms_connus=annot.get("noms_connus"))
        texte = texte.lower()
        for d in annot.get("donnees_personnelles", []):
            annotees[d["type"]] += 1
            if d["valeur"].lower() in texte:
                manquees.append((txt.name, d["type"]))
            else:
                trouvees[d["type"]] += 1
    par_type = {t: {"annotees": annotees[t], "trouvees": trouvees[t],
                    "rappel": trouvees[t] / annotees[t] if annotees[t] else None}
                for t in TYPES}
    total = sum(annotees.values())
    return {"par_type": par_type,
            "rappel_total": sum(trouvees.values()) / total if total else None,
            "manquees": manquees}


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("dossier", type=Path)
    p.add_argument("--seuil", type=float, default=None, help="code de sortie 1 si le rappel total est inférieur")
    args = p.parse_args()
    r = mesurer(args.dossier)

    print(f"{'Type':<14}{'annotées':>10}{'trouvées':>10}{'rappel':>9}")
    for t, v in r["par_type"].items():
        rappel = "—" if v["rappel"] is None else f"{v['rappel']:.1%}"
        print(f"{t:<14}{v['annotees']:>10}{v['trouvees']:>10}{rappel:>9}")
    total = "—" if r["rappel_total"] is None else f"{r['rappel_total']:.1%}"
    print(f"{'TOTAL':<34}{total:>9}")
    for fichier, type_ in r["manquees"]:
        print(f"  non masqué : {type_} dans {fichier}")      # jamais la valeur elle-même
    if args.seuil is not None and (r["rappel_total"] or 0) < args.seuil:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
