"""
ING-05 : mesure de la détection de langue (src/api/nlp.py:detecter_langue).

Critère du CDC v2 : langue correctement détectée sur ≥ 98 % d'un échantillon de 500 textes fr/en.

    python scripts/mesurer_langue.py echantillon --fr cours_test/maths/*.pdf --en anglais/*.txt
    python scripts/mesurer_langue.py mesurer

`echantillon` découpe des documents de langue connue (PDF ou .txt) en extraits de 1 à 4
phrases, puis tire 250 extraits par langue : les extraits courts sont les plus difficiles.
`mesurer` donne le taux de bonnes réponses, par langue et par longueur, et liste les erreurs.
Fichiers dans sortie_banc/langue/ (hors Git : extraits de cours).
"""

import argparse
import json
import random
import re
import sys
from collections import Counter
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))

from src.api.extraction import extraire_texte  # noqa: E402
from src.api.nlp import detecter_langue  # noqa: E402

SORTIE = RACINE / "sortie_banc" / "langue"
CIBLE = 0.98
LONGUEURS = [(0, 80), (80, 200), (200, 500), (500, 10_000)]
_PHRASE = re.compile(r"(?<=[.!?])\s+")


def _texte(chemin: Path) -> str:
    if chemin.suffix.lower() == ".pdf":
        return extraire_texte(chemin.read_bytes())
    return chemin.read_text(encoding="utf-8")


# Parties d'un document qui ne sont pas dans sa langue : bibliographies (titres d'articles
# souvent en anglais dans un cours français), liens. Un extrait sans au moins MOTS_MIN vrais
# mots (formules, numéros, DOI seuls) n'est ni du français ni de l'anglais : il est écarté.
_FIN_DU_TEXTE = re.compile(r"^#*\s*(notes?( et références)?|références|bibliographie|liens externes|voir aussi"
                           r"|references|bibliography|external links|see also|further reading|sources)\s*$", re.I)
_VRAI_MOT = re.compile(r"\b[^\W\d_]{3,}\b")
_LIEN = re.compile(r"https?://\S+|www\.\S+|\b10\.\d{4,}/\S+")
MOTS_MIN = 5


def _phrases(texte: str) -> list[str]:
    blocs = []
    for bloc in re.split(r"\n\s*\n", texte):
        if _FIN_DU_TEXTE.match(bloc.strip()):
            break                                          # la suite est bibliographie / liens
        if not bloc.lstrip().startswith("#"):
            blocs.append(bloc)
    return [p.strip() for b in blocs for p in _PHRASE.split(b.replace("\n", " ")) if len(p.strip()) >= 25]


def extraits(texte: str, alea: random.Random, ecartes: Counter | None = None) -> list[str]:
    """Extraits de 1 à 4 phrases, hors titres, bibliographie, et textes sans vrais mots."""
    phrases = _phrases(texte)
    resultat, i = [], 0
    while i < len(phrases):
        n = alea.randint(1, 4)
        extrait = " ".join(phrases[i:i + n])
        i += n
        if len(_VRAI_MOT.findall(_LIEN.sub(" ", extrait))) < MOTS_MIN:
            if ecartes is not None:
                ecartes["sans langue (formules, numéros, liens)"] += 1
            continue
        resultat.append(extrait)
    return resultat


def echantillon(sources: dict[str, list[Path]], n: int, sortie: Path) -> Path:
    alea = random.Random(0)
    lignes, ecartes = [], Counter()
    for langue, chemins in sources.items():
        candidats = [(c.name, e) for c in chemins for e in extraits(_texte(c), alea, ecartes)]
        if len(candidats) < n // 2:
            print(f"Attention : {len(candidats)} extraits en {langue} seulement")
        lignes += [{"langue": langue, "document": doc, "texte": e}
                   for doc, e in alea.sample(candidats, min(n // 2, len(candidats)))]
    sortie.mkdir(parents=True, exist_ok=True)
    chemin = sortie / "echantillon.jsonl"
    chemin.write_text("".join(json.dumps(l, ensure_ascii=False) + "\n" for l in lignes), encoding="utf-8")
    print(f"{len(lignes)} extraits → {chemin}")
    for motif, n in ecartes.items():
        print(f"Écartés avant tirage : {n} extraits {motif}")
    return chemin


def mesurer(chemin: Path) -> dict:
    lignes = [json.loads(l) for l in chemin.read_text(encoding="utf-8").splitlines() if l.strip()]
    for l in lignes:
        l["detectee"] = detecter_langue(l["texte"])
    ok = [l for l in lignes if l["detectee"] == l["langue"]]
    taux = len(ok) / len(lignes) if lignes else 0.0

    print(f"## ING-05 : détection de langue sur {len(lignes)} textes\n")
    print(f"| | Textes | Bien détectés | Taux |\n|---|---|---|---|")
    print(f"| **Total** | {len(lignes)} | {len(ok)} | **{100 * taux:.1f} %** (cible ≥ 98 % : "
          f"{'atteinte' if taux >= CIBLE else 'non atteinte'}) |")
    for langue in sorted({l["langue"] for l in lignes}):
        g = [l for l in lignes if l["langue"] == langue]
        b = sum(l["detectee"] == langue for l in g)
        print(f"| {langue} | {len(g)} | {b} | {100 * b / len(g):.1f} % |")
    for bas, haut in LONGUEURS:
        g = [l for l in lignes if bas <= len(l["texte"]) < haut]
        if g:
            b = sum(l["detectee"] == l["langue"] for l in g)
            print(f"| {bas}–{haut if haut < 10_000 else '…'} caractères | {len(g)} | {b} | {100 * b / len(g):.1f} % |")
    erreurs = [l for l in lignes if l["detectee"] != l["langue"]]
    print(f"\nRépartition des réponses : {dict(Counter(str(l['detectee']) for l in lignes))}")
    if erreurs:
        print("\nErreurs :")
        for l in erreurs:
            print(f"  [{l['langue']} → {l['detectee']}] {l['texte'][:110]}")
    return {"textes": len(lignes), "bien_detectes": len(ok), "taux": taux, "erreurs": erreurs}


def main(argv=None):
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sous = ap.add_subparsers(dest="action", required=True)
    e = sous.add_parser("echantillon", help="extraits étiquetés depuis des documents de langue connue")
    e.add_argument("--fr", nargs="+", type=Path, required=True)
    e.add_argument("--en", nargs="+", type=Path, required=True)
    e.add_argument("--n", type=int, default=500)
    e.add_argument("--sortie", type=Path, default=SORTIE)
    m = sous.add_parser("mesurer", help="taux de bonne détection")
    m.add_argument("echantillon", type=Path, nargs="?", default=SORTIE / "echantillon.jsonl")
    a = ap.parse_args(argv)
    if a.action == "echantillon":
        echantillon({"fr": a.fr, "en": a.en}, a.n, a.sortie)
    else:
        sys.exit(0 if mesurer(a.echantillon)["taux"] >= CIBLE else 1)


if __name__ == "__main__":
    main()
