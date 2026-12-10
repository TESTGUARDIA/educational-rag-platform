"""
GEN-07 : dataset de fine-tuning d'au moins 10 000 paires question-réponse, annotées par
domaine, difficulté et type, générées par un modèle enseignant exécuté localement (Ollama).

Critère du CDC v2 : dataset livré avec fiche descriptive ; taux de rejet documenté.

    python scripts/telecharger_corpus_gen07.py            # corpus/ (scripts/corpus_gen07.json)
    python scripts/dataset_gen07.py construire corpus/ --par-section 4 --sections-max 40
    python scripts/dataset_gen07.py fiche

Le corpus est rangé par domaine : corpus/<domaine>/<cours>.pdf. Le modèle enseignant est
OLLAMA_MODEL (un modèle plus gros que celui à ajuster, sur le serveur GPU). Chaque cours
passe par le circuit de l'application (src/api/rag.py) : schéma JSON imposé, source citée
vérifiée, doublons écartés, niveau de Bloom et difficulté (GEN-05). Un cours déjà traité
n'est pas refait : la construction peut être interrompue et relancée.

Sortie, dans sortie_banc/dataset_gen07/ (hors Git : elle contient des extraits de cours) :
  paires.jsonl          une paire par ligne, avec ses annotations et son origine
  sections.jsonl        texte des sections interrogées
  rapports.jsonl        rapport de génération de chaque cours (questions écartées et pourquoi)
  sft_train.jsonl, sft_val.jsonl, sft_test.jsonl
                        exemples d'entraînement pour GEN-08 (consigne + texte de la section →
                        JSON des questions retenues), découpés par cours pour éviter les fuites
  relecture.csv         5 % des paires tirées au hasard, à relire avec la grille du banc
                        (src/generation/banc/GRILLE.md) : colonne utilisable = oui / modif / non
  FICHE.md              fiche descriptive : volumes, répartitions, taux de rejet
"""

import argparse
import csv
import datetime
import hashlib
import json
import random
import re
import sys
import time
from collections import Counter
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))

from src.api import rag  # noqa: E402

SORTIE = RACINE / "sortie_banc" / "dataset_gen07"
CIBLE = 10_000
PART_RELECTURE = 0.05
DECOUPAGE = {"train": 0.8, "val": 0.1, "test": 0.1}
CHAMPS_SFT = ("question", "raisonnement", "reponse", "source", "bloom", "difficulte")

# Type de question, d'après la consigne (règles fixes : annotation reproductible).
# Ordre de priorité : la première règle qui s'applique l'emporte.
TYPES = [
    ("calcul", r"\bcalcul|\bd[ée]termin|\br[ée]soudre|\br[ée]solv|\bd[ée]river|\bint[ée]grer|\bsimplifi|\bd[ée]velopp|\bfactoris"),
    ("justification", r"\bjustifi|\bd[ée]montr|\bmontrer que|\bprouv|\best-(il|elle|ce) (vrai|correct|exact)"),
    ("comparaison", r"\bcompar|\bdiff[ée]ren|\bdistingu|\b(lien|relation) entre|\bpoints? communs?"),
    ("explication", r"\bexpliqu|\bpourquoi|\bcomment\b|\bd[ée]cri|\binterpr[ée]t|\bquel(le)?s? (r[ôo]le|cons[ée]quence|cause|effet)"),
    ("definition", r"\bd[ée]fini|qu'est-ce qu|\bque signifie|\bque d[ée]signe|\bqu'appelle-t-on|\bnommer"),
    ("enonce", r"\b[ée]non|\bque dit|\bquel(le)?s? (est|sont) (le|la|les|l')? ?(th[ée]or[èe]me|propri[ée]t[ée]|formule|condition|r[èe]gle|loi|hypoth[èe]se)|\bciter|\brappeler"),
]
AUTRE = "autre"


def type_de_question(question: str) -> str:
    q = (question or "").lower()
    for nom, motif in TYPES:
        if re.search(motif, q):
            return nom
    return AUTRE


def _lire_jsonl(chemin: Path) -> list[dict]:
    if not chemin.exists():
        return []
    return [json.loads(l) for l in chemin.read_text(encoding="utf-8").splitlines() if l.strip()]


def _ajouter_jsonl(chemin: Path, lignes: list[dict]) -> None:
    with open(chemin, "a", encoding="utf-8") as f:
        for l in lignes:
            f.write(json.dumps(l, ensure_ascii=False) + "\n")


def _cle(question: str) -> str:
    """Clé de doublon sur tout le dataset (mots normalisés)."""
    return " ".join(rag._mots(question))


def _id_cours(domaine: str, nom: str) -> str:
    return hashlib.sha1(f"{domaine}/{nom}".encode()).hexdigest()[:10]


def partie(id_cours: str) -> str:
    """train / val / test, fixé par le cours : toutes les paires d'un cours vont du même côté."""
    x = int(id_cours, 16) % 1000 / 1000
    return "train" if x < DECOUPAGE["train"] else "val" if x < DECOUPAGE["train"] + DECOUPAGE["val"] else "test"


# ── construire ────────────────────────────────────────────────────────────────
def construire(corpus: Path, sortie: Path, par_section: int, sections_max: int | None = None) -> None:
    """sections_max : plafond de sections interrogées par cours (les longs articles sont
    échantillonnés régulièrement), pour équilibrer les domaines et tenir le budget GPU."""
    pdfs = sorted(p for p in corpus.rglob("*.pdf") if p.parent != corpus)
    if not pdfs:
        sys.exit(f"Aucun PDF rangé par domaine dans {corpus} (attendu : {corpus}/<domaine>/<cours>.pdf)")
    sortie.mkdir(parents=True, exist_ok=True)
    faits = {r["id_cours"] for r in _lire_jsonl(sortie / "rapports.jsonl")}
    cles = {_cle(p["question"]) for p in _lire_jsonl(sortie / "paires.jsonl")}
    total = len(cles)

    for i, pdf in enumerate(pdfs, 1):
        domaine = pdf.relative_to(corpus).parts[0]
        id_cours = _id_cours(domaine, pdf.relative_to(corpus).as_posix())
        if id_cours in faits:
            continue
        print(f"[{i}/{len(pdfs)}] {domaine} / {pdf.name}", flush=True)
        try:
            contenu = pdf.read_bytes()
            sections = [s.page_content for s in rag._sections_du_pdf(contenu)]
            retenues = min(len(sections), sections_max) if sections_max else len(sections)
            questions, rapport = rag.generer_questions_pdf(contenu, pdf.name, par_section * max(retenues, 1),
                                                           sections_max=sections_max)
        except Exception as e:                       # PDF illisible, Ollama absent… : on passe au suivant
            print(f"   échec : {type(e).__name__} : {e}")
            continue

        paires, utilisees, doublons = [], set(), 0
        for q in questions:
            cle = _cle(q["question"])
            if cle in cles:                         # déjà posée par un autre cours
                doublons += 1
                continue
            cles.add(cle)
            section = next((k for k, t in enumerate(sections) if rag.verifier_source(q["source"], t)), None)
            utilisees.add(section)
            paires.append({
                "id": f"{id_cours}-{len(paires) + 1:04d}", "id_cours": id_cours, "domaine": domaine,
                "cours": pdf.name, "section": section, "partie": partie(id_cours),
                "type": type_de_question(q["question"]),
                **{k: q.get(k) for k in ("question", "raisonnement", "reponse", "source", "source_verifiee",
                                          "bloom", "bloom_origine", "bloom_verbe", "difficulte")},
            })
        rapport.pop("exemples_ecartes", None)
        rapport.update(id_cours=id_cours, domaine=domaine, doublons_inter_cours=doublons,
                       retenues=len(paires), date=datetime.datetime.now().isoformat(timespec="seconds"))
        _ajouter_jsonl(sortie / "sections.jsonl", [
            {"id_cours": id_cours, "section": k, "texte": sections[k]} for k in sorted(s for s in utilisees if s is not None)])
        _ajouter_jsonl(sortie / "paires.jsonl", paires)
        _ajouter_jsonl(sortie / "rapports.jsonl", [rapport])     # en dernier : le cours est fait
        total += len(paires)
        print(f"   {len(paires)} paires retenues ({rapport['questions_recues']} reçues) — total {total}/{CIBLE}",
              flush=True)
    fiche(sortie)


# ── fiche, exemples d'entraînement, échantillon de relecture ──────────────────
def exemples_sft(paires: list[dict], sections: list[dict]) -> dict[str, list[dict]]:
    """Un exemple par section : la consigne de l'application et le JSON des questions retenues."""
    textes = {(s["id_cours"], s["section"]): s["texte"] for s in sections}
    groupes: dict[tuple, list[dict]] = {}
    for p in paires:
        if (p["id_cours"], p["section"]) in textes:
            groupes.setdefault((p["id_cours"], p["section"]), []).append(p)
    sft = {k: [] for k in DECOUPAGE}
    for (id_cours, k), qs in sorted(groupes.items(), key=lambda g: (g[0][0], g[0][1])):
        reponse = {"questions": [{c: q.get(c) or "" for c in CHAMPS_SFT} for q in qs]}
        sft[qs[0]["partie"]].append({"messages": [
            {"role": "user", "content": rag._build_prompt(qs[0]["cours"], len(qs), textes[(id_cours, k)])},
            {"role": "assistant", "content": json.dumps(reponse, ensure_ascii=False)},
        ]})
    return sft


def _relecture(sortie: Path, paires: list[dict]) -> Path:
    """5 % des paires au hasard, une fois pour toutes (le fichier rempli n'est jamais écrasé)."""
    chemin = sortie / "relecture.csv"
    if chemin.exists() or not paires:
        return chemin
    n = max(1, round(PART_RELECTURE * len(paires)))
    with open(chemin, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["id", "domaine", "question", "reponse", "source", "utilisable", "commentaire"])
        for p in random.Random(0).sample(paires, n):
            w.writerow([p["id"], p["domaine"], p["question"], p["reponse"], p["source"], "", ""])
    return chemin


def _relue(chemin: Path) -> Counter:
    if not chemin.exists():
        return Counter()
    lignes = csv.DictReader(chemin.read_text(encoding="utf-8-sig").splitlines(), delimiter=";")
    return Counter((l.get("utilisable") or "").strip().lower() for l in lignes
                   if (l.get("utilisable") or "").strip())


def _pct(a: int, b: int) -> str:
    return f"{100 * a / b:.1f} %" if b else "—"


def _tableau(titre: str, compte: Counter, ordre: list[str] | None = None) -> str:
    n = sum(compte.values())
    cles = [k for k in (ordre or []) if compte[k]] + sorted(k for k in compte if k not in (ordre or []))
    return (f"| {titre} | Paires | Part |\n|---|---|---|\n"
            + "\n".join(f"| {k} | {compte[k]} | {_pct(compte[k], n)} |" for k in cles) + "\n")


def fiche(sortie: Path) -> dict:
    paires = _lire_jsonl(sortie / "paires.jsonl")
    rapports = _lire_jsonl(sortie / "rapports.jsonl")
    sft = exemples_sft(paires, _lire_jsonl(sortie / "sections.jsonl"))
    for nom, exemples in sft.items():
        with open(sortie / f"sft_{nom}.jsonl", "w", encoding="utf-8") as f:
            f.writelines(json.dumps(e, ensure_ascii=False) + "\n" for e in exemples)
    relecture = _relecture(sortie, paires)
    relue = _relue(relecture)

    s = lambda k: sum(r.get(k, 0) for r in rapports)            # noqa: E731
    recues = s("questions_recues")
    rejets = {
        "source introuvable dans le cours (GEN-02)": s("ecartees_source_introuvable"),
        "sans réponse": s("ecartees_sans_reponse"),
        "doublon dans le cours": s("ecartees_doublon"),
        "doublon d'un autre cours": s("doublons_inter_cours"),
    }
    rejetees = sum(rejets.values())
    excedent = recues - rejetees - len(paires)        # une question de plus demandée par section
    modeles = sorted({r.get("modele", "?") for r in rapports})
    mesures = {"paires": len(paires), "cours": len(rapports), "recues": recues, "rejetees": rejetees,
               "taux_rejet": rejetees / recues if recues else None,
               "sections_perdues": s("json_invalide_apres_relance"), "appels": s("sections_interrogees"),
               "relues": sum(relue.values()), "relue_non": relue["non"]}

    md = [f"# Fiche descriptive — dataset GEN-07\n",
          f"Généré le {datetime.date.today():%d/%m/%Y} par `scripts/dataset_gen07.py`.\n",
          "## Contenu\n",
          f"- **{len(paires)} paires** question-réponse (cible du CDC : {CIBLE})"
          + ("" if len(paires) >= CIBLE else f", **il en manque {CIBLE - len(paires)}**") + ".",
          f"- {len(rapports)} cours, {len({p['domaine'] for p in paires})} domaines.",
          f"- Modèle enseignant (Ollama, exécuté localement) : {', '.join(f'`{m}`' for m in modeles) or '—'}.",
          "- Chaque paire : question, raisonnement, réponse, source (citation vérifiée du cours), "
          "domaine (dossier du corpus), difficulté et niveau de Bloom (GEN-05, donnés par le modèle, "
          "repli sur le verbe), type (règles fixes sur la consigne, `TYPES` dans le script), cours et "
          "section d'origine.",
          f"- Découpage par cours (aucun cours à cheval) : {len(sft['train'])} exemples d'entraînement, "
          f"{len(sft['val'])} de validation, {len(sft['test'])} de test (un exemple = une section et "
          "ses questions retenues).\n",
          "## Taux de rejet\n",
          "Contrôles automatiques de l'application, sur les questions reçues du modèle enseignant :\n",
          "| Motif | Questions | Part des reçues |\n|---|---|---|",
          *[f"| {m} | {n} | {_pct(n, recues)} |" for m, n in rejets.items()],
          f"| **Total rejeté** | **{rejetees}** | **{_pct(rejetees, recues)}** |",
          f"| Non retenues (une question de plus demandée par section) | {excedent} | {_pct(excedent, recues)} |",
          f"| Retenues | {len(paires)} | {_pct(len(paires), recues)} |\n",
          f"Appels au modèle : {mesures['appels']} sections ; JSON invalide après relance : "
          f"{mesures['sections_perdues']} ({_pct(mesures['sections_perdues'], mesures['appels'])}).\n",
          "Relecture humaine de 5 % des paires (`relecture.csv`, grille du banc) : "
          + (f"{mesures['relues']} relues ; oui {relue['oui']}, modif {relue['modif']}, non {relue['non']} ; "
             f"**taux de rejet à la relecture : {_pct(relue['non'], mesures['relues'])}**."
             if mesures["relues"] else "**à faire** (colonne `utilisable` : oui / modif / non).") + "\n",
          "## Répartition\n",
          _tableau("Domaine", Counter(p["domaine"] for p in paires)),
          _tableau("Difficulté", Counter(p["difficulte"] for p in paires), rag.DIFFICULTES),
          _tableau("Type", Counter(p["type"] for p in paires), [t for t, _ in TYPES] + [AUTRE]),
          _tableau("Niveau de Bloom", Counter(p["bloom"] for p in paires), rag.BLOOM),
          "## Limites\n",
          "- Les annotations sont automatiques : difficulté et Bloom viennent du modèle enseignant "
          "(accord avec un enseignant mesuré par `scripts/accord_gen05.py`), le type de règles sur la consigne.",
          "- Le dataset contient des extraits des cours du corpus : il reste hors du dépôt, et sa "
          "diffusion suit la licence de chaque cours.",
          ]
    (sortie / "FICHE.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"{len(paires)} paires, taux de rejet {_pct(rejetees, recues)} → {sortie / 'FICHE.md'}")
    return mesures


def main(argv=None):
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sous = ap.add_subparsers(dest="action", required=True)
    co = sous.add_parser("construire", help="générer les paires depuis un corpus rangé par domaine")
    co.add_argument("corpus", type=Path)
    co.add_argument("--par-section", type=int, default=4, help="questions visées par section (défaut 4)")
    co.add_argument("--sections-max", type=int, default=40,
                    help="sections interrogées au plus par cours (défaut 40 ; 0 = toutes)")
    co.add_argument("--sortie", type=Path, default=SORTIE)
    fi = sous.add_parser("fiche", help="refaire la fiche, les exemples d'entraînement et l'échantillon")
    fi.add_argument("--sortie", type=Path, default=SORTIE)
    a = ap.parse_args(argv)
    debut = time.monotonic()
    if a.action == "construire":
        construire(a.corpus, a.sortie, a.par_section, a.sections_max or None)
        print(f"Durée : {(time.monotonic() - debut) / 60:.0f} min")
    else:
        fiche(a.sortie)


if __name__ == "__main__":
    main()
