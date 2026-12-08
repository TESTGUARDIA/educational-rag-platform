"""
GEN-03 : mesure des formules non rendues dans les questions générées.

Critère d'acceptation (CDC v2) : « 0 formule non rendue sur les 3 cours de référence ».

Une formule est « non rendue » quand le site l'afficherait en code brut ou en rouge :
  - KaTeX refuse de la compiler (commande inconnue, accolade manquante…) ;
  - elle est écrite hors de $…$ (\\frac, x^2, u_{n} en texte) ou un « $ » n'est pas fermé.

Le contrôle KaTeX utilise la copie embarquée dans le site (src/web/vendor/katex) et
demande Node.js ; sans Node, seul le second contrôle est fait (le script le signale).

Usage :
  # questions déjà générées (rapports de scripts/mesurer_generation.py)
  python scripts/mesurer_formules.py sortie_banc/mesures_generation/*.json
  # ou générer sur les cours de référence, puis mesurer (Ollama requis)
  python scripts/mesurer_formules.py --generer [cours.pdf ...] [--nb 5]
"""
from __future__ import annotations

import argparse
import datetime
import json
import shutil
import subprocess
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))

from src.api import rag  # noqa: E402

KATEX = RACINE / "src" / "web" / "vendor" / "katex" / "katex.min.js"
# Les 3 cours de référence : deux cours de maths riches en formules, un de physique
COURS_REFERENCE = [
    "cours_test/maths/exo7_cours_derivee.pdf",
    "cours_test/maths/exo7_cours_integrales.pdf",
    "cours_test/physique/wikipedia_lois_du_mouvement_de_newton.pdf",
]

# Compile chaque formule reçue sur l'entrée standard (JSON) ; renvoie les erreurs.
_SCRIPT_NODE = r"""
const katex = require(process.argv[1]);
let entree = "";
process.stdin.on("data", d => entree += d);
process.stdin.on("end", () => {
  const erreurs = JSON.parse(entree).map(f => {
    try { katex.renderToString(f.tex, {displayMode: f.bloc, throwOnError: true, strict: "ignore"}); return null; }
    catch (e) { return String(e.message || e); }
  });
  process.stdout.write(JSON.stringify(erreurs));
});
"""


def erreurs_katex(formules: list[dict]) -> list[str | None] | None:
    """Erreur KaTeX de chaque formule ({"tex", "bloc"}), None si elle compile.
    Renvoie None si Node.js n'est pas disponible."""
    node = shutil.which("node")
    if not node or not KATEX.exists():
        return None
    if not formules:
        return []
    sortie = subprocess.run([node, "-e", _SCRIPT_NODE, str(KATEX)],
                            input=json.dumps(formules), capture_output=True,
                            text=True, encoding="utf-8", check=True)
    return json.loads(sortie.stdout)


def formules_de(texte: str) -> list[dict]:
    """Formules d'un texte, avec leur mode (bloc pour $$…$$ et \\[…\\])."""
    return [{"tex": next(g for g in m.groups() if g is not None),
             "bloc": m.group(0).startswith(("$$", "\\["))}
            for m in rag._FORMULE.finditer(texte or "")]


def mesurer(questions_par_cours: dict[str, list[dict]]) -> dict:
    """Mesure GEN-03 sur {cours: questions}."""
    lignes, a_compiler = [], []
    for cours, questions in questions_par_cours.items():
        for i, q in enumerate(questions):
            for champ in rag.CHAMPS_FORMULES:
                texte = str(q.get(champ) or "")
                for f in formules_de(texte):
                    a_compiler.append(f)
                    lignes.append({"cours": cours, "question": i, "champ": champ,
                                   "extrait": f["tex"], "type": "katex"})
                for p in rag.formules_non_rendues(texte):
                    lignes.append({"cours": cours, "question": i, "champ": champ,
                                   "extrait": p, "type": "hors_formule", "erreur": "écrit hors de $…$"})
    erreurs = erreurs_katex(a_compiler)
    it = iter(erreurs or [])
    for ligne in lignes:
        if ligne["type"] == "katex":
            ligne["erreur"] = next(it) if erreurs is not None else None
    par_cours = {}
    for cours, questions in questions_par_cours.items():
        siennes = [l for l in lignes if l["cours"] == cours]
        par_cours[cours] = {
            "questions": len(questions),
            "formules": sum(l["type"] == "katex" for l in siennes),
            "non_rendues": sum(l.get("erreur") is not None for l in siennes),
        }
    return {
        "katex_verifie": erreurs is not None,
        "formules": len(a_compiler),
        "non_rendues": sum(l.get("erreur") is not None for l in lignes),
        "par_cours": par_cours,
        "problemes": [l for l in lignes if l.get("erreur") is not None],
    }


def _questions_des_rapports(fichiers: list[Path]) -> dict[str, list[dict]]:
    par_cours: dict[str, list[dict]] = {}
    for f in fichiers:
        donnees = json.loads(f.read_text(encoding="utf-8"))
        for r in donnees.get("rapports", []):
            par_cours.setdefault(r.get("fichier", f.name), []).extend(r.get("questions", []))
    return par_cours


def _generer(pdfs: list[Path], nb: int) -> dict[str, list[dict]]:
    par_cours = {}
    for pdf in pdfs:
        print(f"→ {pdf.name} ({nb} questions, modèle {rag.OLLAMA_MODEL})…", flush=True)
        questions, r = rag.generer_questions_pdf(pdf.read_bytes(), pdf.name, nb)
        print(f"   {r['obtenues']}/{r['demandees']} questions en {r['duree_s']} s", flush=True)
        par_cours[pdf.name] = questions
    return par_cours


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("fichiers", nargs="*", type=Path,
                    help="rapports JSON (ou, avec --generer, cours PDF ; défaut : les 3 cours de référence)")
    ap.add_argument("--generer", action="store_true", help="générer les questions avec Ollama avant de mesurer")
    ap.add_argument("--nb", type=int, default=5, help="questions par cours avec --generer (défaut 5)")
    a = ap.parse_args(argv)

    if a.generer:
        pdfs = a.fichiers or [RACINE / c for c in COURS_REFERENCE]
        manquants = [p for p in pdfs if not p.exists()]
        if manquants:
            ap.error(f"introuvable : {', '.join(map(str, manquants))} (scripts/telecharger_cours_test.py)")
        questions = _generer(pdfs, a.nb)
    else:
        if not a.fichiers:
            ap.error("donner des rapports JSON, ou --generer")
        questions = _questions_des_rapports(a.fichiers)

    m = mesurer(questions)
    print("\n| Cours | Questions | Formules | Non rendues |\n|---|---|---|---|")
    for cours, c in m["par_cours"].items():
        print(f"| {cours} | {c['questions']} | {c['formules']} | {c['non_rendues']} |")
    print(f"| **Total** | {sum(c['questions'] for c in m['par_cours'].values())} | "
          f"{m['formules']} | **{m['non_rendues']}** (cible : 0) |")
    if not m["katex_verifie"]:
        print("\nAttention : Node.js introuvable, la compilation KaTeX n'a pas été vérifiée.")
    for p in m["problemes"][:15]:
        print(f"- {p['cours']} Q{p['question'] + 1} {p['champ']} : {p['extrait']!r} → {p['erreur']}")

    sortie = RACINE / "sortie_banc" / "mesures_formules"
    sortie.mkdir(parents=True, exist_ok=True)
    fichier = sortie / f"{datetime.datetime.now():%Y-%m-%d_%H%M}.json"
    fichier.write_text(json.dumps(m, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nDétail : {fichier.relative_to(RACINE)}")
    return 0 if m["non_rendues"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
