"""
Construction du corpus français de détection (DET-02) à partir de sources HORS DÉPÔT.

    python -m src.data.corpus_fr.construire --source D:/corpus/sources --sortie data/corpus_fr \
        [--noms noms_classe.txt] [--min-mots 50] [--max-mots 1000] [--jaccard 0.8] [--graine 42]

Cible : ≥ 10 000 textes équilibrés humain / IA (DET-02), dont ≥ 300 copies réelles antérieures
au 30/11/2022. Objectif validé par le client (Slim Hammadi) le 17/11/2026, en remplacement
des 1 000 copies du CDC v2 §8.

Sources : fichiers .jsonl (un objet par ligne) ou .csv, avec les champs
    texte    (obligatoire)
    label    (obligatoire) « humain » ou « ia »
    date     AAAA-MM-JJ, obligatoire pour les textes humains
    source   nom de la source (sinon : nom du fichier)
    sujet    groupe pour le découpage (sinon : source)
    type     « copie » pour une copie d'élève réelle (compte pour l'objectif de 300)
    licence  licence de la source

Étapes, dans l'ordre, chacune comptée dans build_log.txt et la fiche descriptive :
    1. anonymisation (src/data/anonymisation.py), avant tout autre traitement. Le script
       refuse de tourner sans le modèle spaCy français : sans NER, des noms d'élèves
       partiraient dans le corpus (ENF-02)
    2. langue française (projet_ia/detection/langue.py)
    3. longueur entre --min-mots et --max-mots (CDC §8 : 50 à 1 000 mots), sur le texte brut
    3a. préparation (src/data/corpus_fr/preparation.py) : marqueurs [NOM], [EMAIL]… retirés,
        puis prepare() du pôle Données (fr_text_normalize.py), la même qu'à l'entraînement
        des jeux 6 et 9 et qu'à l'inférence. Rejette le texte (code, LaTeX, < 30 mots) ou le
        coupe à 500 mots
    3b. filtres de qualité du CDC §8 : ratio de mots uniques ≥ 0,25, une même phrase au plus
        3 fois, aucun mot au-delà de 40 % du texte
    4. textes humains : date antérieure au 30/11/2022 (sortie de ChatGPT) ; dates acceptées :
       AAAA-MM-JJ, JJ/MM/AAAA, JJ-MM-AAAA ; une date absente et une date illisible sont
       comptées à part
    5. doublons exacts et quasi-doublons (Jaccard ≥ --jaccard sur des 3-grammes de mots)
    6. équilibrage humain / IA (sous-échantillonnage de la classe majoritaire) ; erreur si
       une classe est vide
    7. découpage train / validation / test par groupe (sujet) : un sujet n'est jamais
       des deux côtés, et les groupes sont répartis label par label pour que chaque partie
       reste équilibrée. Erreur si une partie est vide ou déséquilibrée (--tolerance)

Sortie : train.jsonl, validation.jsonl, test.jsonl, stats.json, build_log.txt,
fiche_descriptive.md. Le dossier de sortie doit être hors du dépôt ou ignoré par Git.
Aucun texte n'est écrit dans les journaux : uniquement des nombres.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import random
import re
import statistics
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

RACINE = Path(__file__).resolve().parents[3]
if str(RACINE) not in sys.path:
    sys.path.insert(0, str(RACINE))

from src.data.anonymisation import TYPES, anonymiser, detecter_langue, ner_disponible  # noqa: E402
from src.data.corpus_fr.preparation import preparer  # noqa: E402

DATE_LIMITE = dt.date(2022, 11, 30)
LABELS = ("humain", "ia")
PARTS = {"train": 0.8, "validation": 0.1, "test": 0.1}          # CDC §8 : 80 / 10 / 10 par groupe
TOLERANCE_EQUILIBRE = 0.10     # part d'une classe dans chaque partie : 50 % ± 10 points
OBJECTIF_TEXTES = 10_000
OBJECTIF_COPIES = 300          # validé par le client le 17/11/2026 (remplace les 1 000 du CDC v2 §8)
# Filtres de qualité imposés par le CDC §8 (les mêmes que pour les datasets 1 et 3)
RATIO_MOTS_UNIQUES_MIN, REPETITION_PHRASE_MAX, DOMINANCE_MOT_MAX = 0.25, 3, 0.40


class ErreurCorpus(Exception):
    """Le corpus ne peut pas être construit tel quel (rien n'est écrit)."""


class Journal:
    """build_log.txt horodaté, au format des datasets 1 à 3."""

    def __init__(self):
        self.lignes = []

    def __call__(self, message: str):
        ligne = f"[{dt.datetime.now():%H:%M:%S}] {message}"
        self.lignes.append(ligne)
        print(ligne)


# ─── Lecture ───────────────────────────────────────────────────────────────────
def lire_sources(dossier: Path) -> list[dict]:
    textes = []
    for f in sorted(dossier.rglob("*")):
        if f.suffix == ".jsonl":
            with f.open(encoding="utf-8") as h:
                lignes = [json.loads(l) for l in h if l.strip()]
        elif f.suffix == ".csv":
            with f.open(encoding="utf-8", newline="") as h:
                lignes = list(csv.DictReader(h))
        else:
            continue
        for l in lignes:
            if not l.get("source"):                 # absent, vide ou null : nom du fichier
                l["source"] = f.stem
            l["source"] = str(l["source"])
            l["_fichier"] = f.name
            textes.append(l)
    return textes


# ─── Filtres ───────────────────────────────────────────────────────────────────
def _mots(texte: str) -> list[str]:
    return re.findall(r"\w+", texte.lower())


def qualite_ok(texte: str) -> bool:
    """Filtres de qualité du CDC §8 (textes répétitifs ou dégénérés)."""
    mots = _mots(texte)
    if not mots:
        return False
    phrases = Counter(p.strip().lower() for p in re.split(r"[.!?\n]+", texte) if p.strip())
    return (len(set(mots)) / len(mots) >= RATIO_MOTS_UNIQUES_MIN
            and max(phrases.values(), default=0) <= REPETITION_PHRASE_MAX
            and Counter(mots).most_common(1)[0][1] / len(mots) < DOMINANCE_MOT_MAX)


def _date(valeur) -> dt.date | None:
    """AAAA-MM-JJ (éventuellement suivi d'une heure), JJ/MM/AAAA ou JJ-MM-AAAA ; sinon None."""
    if valeur is None:
        return None
    v = str(valeur).strip()
    try:
        return dt.date.fromisoformat(v[:10])
    except ValueError:
        pass
    for fmt in ("%d/%m/%Y", "%d-%m-%Y"):
        try:
            return dt.datetime.strptime(v[:10], fmt).date()
        except ValueError:
            pass
    return None


def _date_absente(t: dict) -> bool:
    return t.get("date") is None or not str(t["date"]).strip()


def _groupe(t: dict) -> str:
    return str(t.get("sujet") or t["source"])


def _shingles(texte: str, n: int = 3) -> set[str]:
    m = _mots(texte)
    return {" ".join(m[i:i + n]) for i in range(max(1, len(m) - n + 1))}


def _jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def dedoublonner(textes: list[dict], seuil: float, n_perm: int = 32, bandes: int = 8) -> tuple[list[dict], int, int]:
    """
    Doublons exacts (empreinte du texte normalisé), puis quasi-doublons par MinHash + LSH :
    seules les paires candidates sont comparées par Jaccard exact (O(n) au lieu de O(n²)).
    Retourne (gardés, nb doublons exacts, nb quasi-doublons).
    """
    vus, uniques = set(), []
    for t in textes:
        cle = hashlib.sha1(" ".join(_mots(t["texte"])).encode()).hexdigest()
        if cle not in vus:
            vus.add(cle)
            uniques.append(t)
    exacts = len(textes) - len(uniques)

    lignes = n_perm // bandes
    # Permutations universelles h -> (a·h + b) mod P : chaque 3-gramme n'est haché qu'une fois
    P = (1 << 61) - 1
    alea = random.Random(0)
    perms = [(alea.randrange(1, P), alea.randrange(P)) for _ in range(n_perm)]
    seaux, gardes, quasi = defaultdict(list), [], 0
    for t in uniques:
        sh = _shingles(t["texte"])
        hs = [int.from_bytes(hashlib.blake2b(s.encode(), digest_size=8).digest(), "big") for s in sh]
        signature = [min((a * h + b) % P for h in hs) for a, b in perms]
        candidats = {j for b in range(bandes)
                     for j in seaux[(b, tuple(signature[b * lignes:(b + 1) * lignes]))]}
        if any(_jaccard(sh, gardes[j][1]) >= seuil for j in candidats):
            quasi += 1
            continue
        for b in range(bandes):
            seaux[(b, tuple(signature[b * lignes:(b + 1) * lignes]))].append(len(gardes))
        gardes.append((t, sh))
    return [t for t, _ in gardes], exacts, quasi


def equilibrer(textes: list[dict], rng: random.Random) -> list[dict]:
    par_label = {l: [t for t in textes if t["label"] == l] for l in LABELS}
    vides = [l for l, v in par_label.items() if not v]
    if vides:
        raise ErreurCorpus(f"Classe vide après filtrage : {', '.join(vides)}. Corpus non écrit.")
    n = min(len(v) for v in par_label.values())
    return [t for l in LABELS for t in rng.sample(par_label[l], n)]


def decouper_par_groupe(textes: list[dict], rng: random.Random) -> dict[str, list[dict]]:
    """
    Affecte des groupes entiers (sujet) aux parties, label par label : chaque groupe va dans la
    partie la plus en retard sur sa cible POUR LES LABELS QU'IL CONTIENT. Les copies et les
    textes d'IA n'ont souvent pas les mêmes sujets : un découpage sur le total seul pouvait
    donner une validation 100 % humaine et un test 100 % IA (relecture de la PR #24).
    """
    groupes = defaultdict(list)
    for t in textes:
        groupes[_groupe(t)].append(t)
    noms = sorted(groupes)
    rng.shuffle(noms)
    noms.sort(key=lambda g: len(groupes[g]), reverse=True)      # les gros groupes d'abord
    totaux = Counter(t["label"] for t in textes)
    parts = {p: [] for p in PARTS}
    compte = {p: Counter() for p in PARTS}

    def retard(p: str, composition: Counter) -> float:
        n = sum(composition.values())
        return sum(k / n * (compte[p][l] / totaux[l] - PARTS[p]) for l, k in composition.items())

    for g in noms:
        composition = Counter(t["label"] for t in groupes[g])
        p = min(PARTS, key=lambda p: retard(p, composition))
        parts[p].extend(groupes[g])
        compte[p].update(composition)
    return parts


def verifier_equilibre(parts: dict[str, list[dict]], tolerance: float = TOLERANCE_EQUILIBRE) -> None:
    """Erreur si une partie est vide, ou si la part d'une classe s'y écarte de 50 % de plus que `tolerance`."""
    problemes = []
    for p, v in parts.items():
        if not v:
            problemes.append(f"{p} vide (trop peu de sujets distincts)")
            continue
        c = Counter(t["label"] for t in v)
        part_humain = c["humain"] / len(v)
        if abs(part_humain - 0.5) > tolerance:
            problemes.append(f"{p} : {c['humain']} humains / {c['ia']} IA")
    if problemes:
        raise ErreurCorpus("Découpage déséquilibré, corpus non écrit : " + " ; ".join(problemes)
                           + ". Ajouter des sujets, ou relâcher --tolerance en le justifiant dans la fiche.")


# ─── Pipeline ──────────────────────────────────────────────────────────────────
def construire(source: Path, sortie: Path, noms_connus: list[str] | None = None, min_mots: int = 50,
               max_mots: int = 1000, jaccard: float = 0.8, graine: int = 42, journal: Journal | None = None,
               tolerance: float = TOLERANCE_EQUILIBRE) -> dict:
    if not ner_disponible("fr"):
        raise ErreurCorpus("Modèle spaCy français indisponible : sans NER, des noms d'élèves partiraient "
                           "dans le corpus (ENF-02). Installer fr_core_news_md (voir Dockerfile.api).")
    journal = journal or Journal()
    rng = random.Random(graine)
    rejets, anonymisation = Counter(), Counter()
    journal("=" * 60)
    journal("CORPUS FRANÇAIS (DET-02) — CONSTRUCTION")
    journal(f"Paramètres : min_mots={min_mots} max_mots={max_mots} jaccard={jaccard} graine={graine} "
            f"tolerance={tolerance}")

    textes = lire_sources(source)
    journal(f"Lecture : {len(textes)} textes dans {len({t['_fichier'] for t in textes})} fichier(s)")

    valides = []
    for t in textes:
        if not str(t.get("texte", "")).strip() or t.get("label") not in LABELS:
            rejets["champ_manquant_ou_label_invalide"] += 1
            continue
        t["texte"], rapport = anonymiser(str(t["texte"]), langue="fr", noms_connus=noms_connus)
        anonymisation.update(rapport)
        valides.append(t)
    journal(f"1. Anonymisation : {dict(anonymisation)} ; rejetés (champ manquant) : "
            f"{rejets['champ_manquant_ou_label_invalide']}")

    etapes = [
        ("2. Langue française", "langue_non_francaise",
         lambda t: detecter_langue(t["texte"], defaut=None) == "fr"),
        ("3. Longueur", "longueur_hors_bornes",
         lambda t: min_mots <= len(_mots(t["texte"])) <= max_mots),
        ("3a. Préparation (marqueurs retirés, prepare() du pôle Données)", "preparation_impossible",
         _preparer_en_place),
        ("3b. Qualité (mots uniques, répétitions, mot dominant)", "qualite_insuffisante",
         lambda t: qualite_ok(t["texte"])),
        ("4a. Date des textes humains présente", "date_manquante",
         lambda t: t["label"] != "humain" or not _date_absente(t)),
        ("4a. Date des textes humains lisible (AAAA-MM-JJ, JJ/MM/AAAA)", "date_illisible",
         lambda t: t["label"] != "humain" or _date(t.get("date")) is not None),
        (f"4b. Date des textes humains < {DATE_LIMITE}", "date_posterieure",
         lambda t: t["label"] != "humain" or _date(t.get("date")) < DATE_LIMITE),
    ]
    for titre, cle, garder in etapes:
        avant = len(valides)
        valides = [t for t in valides if garder(t)]
        rejets[cle] = avant - len(valides)
        journal(f"{titre} : {len(valides)} gardés, {rejets[cle]} rejetés")

    valides, rejets["doublon_exact"], rejets["quasi_doublon"] = dedoublonner(valides, jaccard)
    journal(f"5. Doublons : {rejets['doublon_exact']} exacts, {rejets['quasi_doublon']} quasi-doublons "
            f"(Jaccard ≥ {jaccard}) ; {len(valides)} gardés")

    avant = Counter(t["label"] for t in valides)
    valides = equilibrer(valides, rng)
    rejets["equilibrage"] = sum(avant.values()) - len(valides)
    journal(f"6. Équilibrage : {dict(avant)} -> {len(valides) // 2} par classe "
            f"({rejets['equilibrage']} retirés)")

    parts = decouper_par_groupe(valides, rng)
    journal("7. Découpage par groupe : " + ", ".join(
        f"{p}={len(v)} textes / {len({_groupe(t) for t in v})} groupes "
        f"({sum(t['label'] == 'humain' for t in v)} humains / {sum(t['label'] == 'ia' for t in v)} IA)"
        for p, v in parts.items()))
    verifier_equilibre(parts, tolerance)

    sortie.mkdir(parents=True, exist_ok=True)
    for p, v in parts.items():
        with (sortie / f"{p}.jsonl").open("w", encoding="utf-8") as h:
            for t in v:
                h.write(json.dumps({k: t.get(k) for k in ("texte", "label", "source", "sujet", "date", "type", "licence")},
                                   ensure_ascii=False) + "\n")

    stats = _statistiques(textes, valides, parts, rejets, anonymisation,
                          dict(min_mots=min_mots, max_mots=max_mots, jaccard=jaccard, graine=graine))
    (sortie / "stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")
    (sortie / "fiche_descriptive.md").write_text(fiche_descriptive(stats), encoding="utf-8")
    journal(f"Total final : {len(valides)} textes (objectif {OBJECTIF_TEXTES}) ; "
            f"copies réelles : {stats['copies_reelles']} (objectif {OBJECTIF_COPIES})")
    journal("=" * 60)
    (sortie / "build_log.txt").write_text("\n".join(journal.lignes) + "\n", encoding="utf-8")
    return stats


def _preparer_en_place(t: dict) -> bool:
    """Étape 3a : remplace le texte par sa version préparée ; False si prepare() le rejette."""
    prepare = preparer(t["texte"])
    if prepare is None:
        return False
    t["texte"] = prepare
    return True


def _statistiques(lus, finaux, parts, rejets, anonymisation, parametres) -> dict:
    par_source = defaultdict(lambda: {"humain": 0, "ia": 0, "licence": None})
    for t in finaux:
        s = par_source[t["source"]]
        s[t["label"]] += 1
        s["licence"] = s["licence"] or t.get("licence")
    longueurs = [len(_mots(t["texte"])) for t in finaux] or [0]
    dates = sorted(d for t in finaux if t["label"] == "humain" and (d := _date(t.get("date"))))
    return {
        "date_construction": dt.date.today().isoformat(),
        "parametres": parametres,
        "lus": len(lus),
        "final": len(finaux),
        "par_classe": dict(Counter(t["label"] for t in finaux)),
        "par_source": dict(par_source),
        "par_partie": {p: {"textes": len(v), "groupes": len({_groupe(t) for t in v}),
                           **Counter(t["label"] for t in v)} for p, v in parts.items()},
        "longueur_mots": {"min": min(longueurs), "mediane": statistics.median(longueurs), "max": max(longueurs)},
        "dates_humain": {"min": dates[0].isoformat() if dates else None,
                         "max": dates[-1].isoformat() if dates else None},
        "copies_reelles": sum(1 for t in finaux if t.get("type") == "copie"),
        "rejets": dict(rejets),
        "anonymisation": {k: anonymisation.get(k, 0) for k in TYPES},
    }


def fiche_descriptive(s: dict) -> str:
    l = ["# Fiche descriptive — corpus français de détection (DET-02)", "",
         f"Construit le {s['date_construction']} par `src/data/corpus_fr/construire.py`.", "",
         "## Volume", "",
         "| | Nombre | Objectif |", "|---|---|---|",
         f"| Textes retenus | {s['final']} | ≥ {OBJECTIF_TEXTES} |",
         f"| dont humains / IA | {s['par_classe'].get('humain', 0)} / {s['par_classe'].get('ia', 0)} | équilibré |",
         f"| Copies réelles (antérieures au {DATE_LIMITE:%d/%m/%Y}) | {s['copies_reelles']} | ≥ {OBJECTIF_COPIES} (validé par le client le 17/11/2026) |",
         "", "## Sources", "", "| Source | Humain | IA | Licence |", "|---|---|---|---|"]
    l += [f"| {nom} | {v['humain']} | {v['ia']} | {v['licence'] or 'à renseigner'} |"
          for nom, v in sorted(s["par_source"].items())]
    lg, d = s["longueur_mots"], s["dates_humain"]
    l += ["", "## Longueurs et dates", "",
          f"- Longueur (mots) : min {lg['min']}, médiane {lg['mediane']}, max {lg['max']}",
          f"- Dates des textes humains : du {d['min'] or '—'} au {d['max'] or '—'}",
          "", "## Filtres appliqués", "", f"Lus : {s['lus']} textes.", "",
          "| Filtre | Textes rejetés |", "|---|---|"]
    l += [f"| {k} | {v} |" for k, v in s["rejets"].items()]
    l += ["", "## Découpage par groupe (sujet)", "", "| Partie | Textes | Groupes | Humain | IA |", "|---|---|---|---|---|"]
    l += [f"| {p} | {v['textes']} | {v['groupes']} | {v.get('humain', 0)} | {v.get('ia', 0)} |"
          for p, v in s["par_partie"].items()]
    a = s["anonymisation"]
    l += ["", "## Anonymisation (ENF-02)", "",
          "Remplacements effectués avant tout autre traitement : "
          + ", ".join(f"{k} {v}" for k, v in a.items()) + ".", "",
          "## Paramètres", "", "```json", json.dumps(s["parametres"], ensure_ascii=False), "```", ""]
    return "\n".join(l)


# ─── Sécurité : jamais de sortie suivie par Git ───────────────────────────────
FICHIERS_SORTIE = ("train.jsonl", "validation.jsonl", "test.jsonl", "stats.json", "build_log.txt",
                   "fiche_descriptive.md")


def verifier_hors_git(dossier: Path, fichiers=FICHIERS_SORTIE):
    """
    Refuse un dossier à l'intérieur du dépôt si l'un des fichiers qu'il contiendra n'est pas
    ignoré par Git (sources ou corpus : aucune donnée dans le dépôt).
    """
    dossier = dossier.resolve()
    try:
        dossier.relative_to(RACINE)
    except ValueError:
        return                                            # hors du dépôt
    suivis = [f for f in fichiers
              if subprocess.run(["git", "check-ignore", "-q", str(dossier / f)], cwd=RACINE).returncode != 0]
    if suivis:
        raise SystemExit(f"Refus : {dossier} est dans le dépôt et {', '.join(suivis)} n'y serait pas "
                         "ignoré par Git. Choisir un dossier hors du dépôt, ou data/ (ignoré).")


verifier_sortie = verifier_hors_git


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--source", type=Path, required=True, help="dossier des sources (hors dépôt)")
    p.add_argument("--sortie", type=Path, required=True, help="dossier de sortie (hors dépôt ou ignoré)")
    p.add_argument("--noms", type=Path, help="fichier texte : un nom connu par ligne (liste des classes)")
    p.add_argument("--min-mots", type=int, default=50)
    p.add_argument("--max-mots", type=int, default=1000)
    p.add_argument("--jaccard", type=float, default=0.8)
    p.add_argument("--graine", type=int, default=42)
    p.add_argument("--tolerance", type=float, default=TOLERANCE_EQUILIBRE,
                   help="écart maximal à 50 %% de la part d'une classe dans chaque partie")
    a = p.parse_args()
    verifier_hors_git(a.sortie)
    verifier_hors_git(a.source, fichiers=("sources.jsonl", "sources.csv"))
    noms = [n.strip() for n in a.noms.read_text(encoding="utf-8").splitlines() if n.strip()] if a.noms else None
    try:
        construire(a.source, a.sortie, noms, a.min_mots, a.max_mots, a.jaccard, a.graine, tolerance=a.tolerance)
    except ErreurCorpus as e:
        print(f"ERREUR : {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
