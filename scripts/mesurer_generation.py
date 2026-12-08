"""
Mesure GEN-01, GEN-02 et GEN-05 sur des cours PDF avec le modèle configuré (OLLAMA_MODEL).

    python scripts/mesurer_generation.py                         # tous les PDF de cours_test/
    python scripts/mesurer_generation.py cours.pdf autre.pdf --nb 5
    OLLAMA_MODEL=qwen3:8b python scripts/mesurer_generation.py --nb 10

Critères du CDC v2 :
  GEN-01 : ≥ 95 % de sorties JSON valides du premier coup ; 0 doublon dans un même test
  GEN-02 : la source de chaque question est une citation exacte du cours
  GEN-05 : niveau de Bloom et difficulté sur chaque question (l'accord avec un
           enseignant se mesure ensuite avec scripts/accord_gen05.py)

Le rapport détaillé, questions comprises, est écrit dans sortie_banc/mesures_generation/
(ignoré par Git).
"""

import argparse
import datetime
import json
import logging
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))

from collections import Counter  # noqa: E402

from src.api import rag  # noqa: E402


def pourcentage(a: int, b: int) -> str:
    return f"{100 * a / b:.0f} %" if b else "—"


def main(argv=None):
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pdf", nargs="*", help="cours PDF (défaut : tous ceux de cours_test/)")
    ap.add_argument("--nb", type=int, default=5, help="questions par cours (défaut 5)")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(message)s")

    pdfs = [Path(p) for p in a.pdf] or sorted((RACINE / "cours_test").rglob("*.pdf"))
    if not pdfs:
        sys.exit("Aucun PDF : donner des chemins, ou lancer scripts/telecharger_cours_test.py")

    rapports = []
    for pdf in pdfs:
        print(f"→ {pdf.name} ({a.nb} questions, modèle {rag.OLLAMA_MODEL})…", flush=True)
        try:
            questions, r = rag.generer_questions_pdf(pdf.read_bytes(), pdf.name, a.nb)
        except Exception as e:                     # Ollama absent, PDF illisible…
            print(f"   échec : {type(e).__name__} : {e}")
            continue
        r["questions"] = questions
        rapports.append(r)
        print(f"   {r['obtenues']}/{r['demandees']} questions en {r['duree_s']} s ; "
              f"écartées : source {r['ecartees_source_introuvable']}, doublon {r['ecartees_doublon']}, "
              f"sans réponse {r['ecartees_sans_reponse']}")
    if not rapports:
        sys.exit("Aucune mesure.")

    somme = {k: sum(r[k] for r in rapports) for k in rapports[0] if isinstance(rapports[0][k], (int, float))}
    print(f"\n## Bilan : {len(rapports)} cours, modèle {rag.OLLAMA_MODEL}\n")
    print("| Critère | Mesure | Cible |\n|---|---|---|")
    print(f"| GEN-01 JSON valide du premier coup | {pourcentage(somme['json_valide_premier_coup'], somme['sections_interrogees'])} "
          f"({somme['json_valide_premier_coup']}/{somme['sections_interrogees']} appels) | ≥ 95 % |")
    print(f"| GEN-01 doublons dans les tests livrés | 0 (écartés : {somme['ecartees_doublon']}) | 0 |")
    print(f"| GEN-02 sources exactes parmi les questions livrées | {pourcentage(somme['sources_exactes'], somme['obtenues'])} "
          f"({somme['sources_approchees']} approchées) | 100 % |")
    print(f"| Questions livrées / demandées | {somme['obtenues']}/{somme['demandees']} | — |")
    print(f"| Écartées : source introuvable | {pourcentage(somme['ecartees_source_introuvable'], somme['questions_recues'])} "
          f"des questions reçues | — |")
    bloom = Counter(q["bloom"] for r in rapports for q in r["questions"])
    difficulte = Counter(q["difficulte"] for r in rapports for q in r["questions"])
    print("| GEN-05 niveaux de Bloom | " + ", ".join(f"{n} {bloom[n]}" for n in rag.BLOOM if bloom[n])
          + " | varié |")
    print("| GEN-05 difficultés | " + ", ".join(f"{n} {difficulte[n]}" for n in rag.DIFFICULTES if difficulte[n])
          + " | varié |")
    avec_themes = [r for r in rapports if r.get("themes")]
    if avec_themes:
        couverts = sum(t["questions"] > 0 for r in avec_themes for t in r["themes"])
        detectes = sum(len(r["themes"]) for r in avec_themes)
        print(f"| GEN-06 thèmes ayant au moins une question | {couverts}/{detectes} "
              f"({len(avec_themes)} cours, {sum(r.get('relances_theme', 0) for r in avec_themes)} relances) | 100 % |")
    else:
        print("| GEN-06 thèmes | non analysés (BERTopic ou modèle de phrases indisponible) | — |")
    print(f"| Durée moyenne par cours | {somme['duree_s'] / len(rapports):.0f} s | — |")

    sortie = RACINE / "sortie_banc" / "mesures_generation"
    sortie.mkdir(parents=True, exist_ok=True)
    fichier = sortie / f"{datetime.datetime.now():%Y-%m-%d_%H%M}_{rag.OLLAMA_MODEL.replace(':', '-')}.json"
    fichier.write_text(json.dumps({"nb": a.nb, "rapports": rapports, "total": somme},
                                  ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nDétail : {fichier}")


if __name__ == "__main__":
    main()
