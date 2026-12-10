"""GEN-07 : construction du dataset de fine-tuning (scripts/dataset_gen07.py), modèle simulé."""

import csv
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.api import rag

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import dataset_gen07 as ds  # noqa: E402

COURS = {
    b"%PDF derivee": "## Dérivée\n\nLa dérivée de f en a est la limite du taux d'accroissement quand h tend vers 0.",
    b"%PDF newton": "## Newton\n\nUn corps persévère dans son état de repos ou de mouvement rectiligne uniforme.",
}


def _q(question, source, bloom="comprendre", difficulte="moyen"):
    return {"question": question, "raisonnement": "", "reponse": "R", "source": source,
            "bloom": bloom, "difficulte": difficulte}


SORTIES = {   # réponse du modèle selon le cours présent dans la consigne
    "Dérivée": [_q("Définir la dérivée de f en a.", "La dérivée de f en a est la limite du taux"),
                _q("Calculer la dérivée de x².", "une phrase qui n'est pas dans le cours", "appliquer"),
                _q("Pourquoi h tend-il vers 0 ?", "limite du taux d'accroissement quand h tend vers 0",
                   "comprendre", "difficile")],
    "Newton": [_q("Énoncer le principe d'inertie.", "Un corps persévère dans son état de repos"),
               _q("Définir la dérivée de f en a.", "Un corps persévère dans son état de repos")],  # doublon
}


@pytest.fixture()
def corpus(tmp_path, monkeypatch):
    for domaine, nom, contenu in (("maths", "derivee.pdf", b"%PDF derivee"),
                                  ("physique", "newton.pdf", b"%PDF newton")):
        (tmp_path / "corpus" / domaine).mkdir(parents=True, exist_ok=True)
        (tmp_path / "corpus" / domaine / nom).write_bytes(contenu)
    monkeypatch.setattr(rag, "_texte_du_pdf", lambda contenu: COURS[contenu])
    appels = []

    class FauxLLM:
        def __init__(self, **kw):
            pass

        def invoke(self, messages):
            texte = messages[0].content.split("Texte :")[1]
            appels.append(texte)
            cle = "Dérivée" if "Dérivée" in texte else "Newton"
            return SimpleNamespace(content=json.dumps({"questions": SORTIES[cle]}))

    monkeypatch.setattr(rag, "ChatOllama", FauxLLM)
    return tmp_path / "corpus", tmp_path / "sortie", appels


@pytest.mark.parametrize("question, attendu", [
    ("Définir la dérivée de f en a.", "definition"),
    ("Qu'est-ce que la photosynthèse ?", "definition"),
    ("Énoncer le théorème de Rolle.", "enonce"),
    ("Quelle est la formule de la tangente ?", "enonce"),
    ("Calculer la dérivée de ln(1 + x²).", "calcul"),
    ("Expliquer pourquoi une fonction dérivable est continue.", "explication"),
    ("Comparer la photosynthèse en C3 et en C4.", "comparaison"),
    ("Justifier que la réciproque est fausse.", "justification"),
    ("Dérivée et continuité.", "autre"),
])
def test_type_de_question(question, attendu):
    assert ds.type_de_question(question) == attendu


def test_construction_annotations_et_rejets(corpus):
    dossier, sortie, appels = corpus
    ds.construire(dossier, sortie, par_section=2)
    paires = ds._lire_jsonl(sortie / "paires.jsonl")

    assert [(p["domaine"], p["question"], p["type"]) for p in paires] == [
        ("maths", "Définir la dérivée de f en a.", "definition"),
        ("maths", "Pourquoi h tend-il vers 0 ?", "explication"),
        ("physique", "Énoncer le principe d'inertie.", "enonce"),
    ]
    assert {p["difficulte"] for p in paires} == {"moyen", "difficile"}
    assert all(p["section"] == 0 and p["source_verifiee"] == "exacte" for p in paires)

    fiche = (sortie / "FICHE.md").read_text(encoding="utf-8")
    assert "**3 paires**" in fiche and "il en manque 9997" in fiche
    # Reçues : 3 + 2 ; rejetées : 1 source introuvable + 1 doublon d'un autre cours
    assert "| source introuvable dans le cours (GEN-02) | 1 | 20.0 % |" in fiche
    assert "| doublon d'un autre cours | 1 | 20.0 % |" in fiche
    assert "| **Total rejeté** | **2** | **40.0 %** |" in fiche


def test_reprise_sans_refaire_les_cours(corpus):
    dossier, sortie, appels = corpus
    ds.construire(dossier, sortie, par_section=2)
    n = len(appels)
    ds.construire(dossier, sortie, par_section=2)
    assert len(appels) == n                                    # aucun cours refait
    assert len(ds._lire_jsonl(sortie / "paires.jsonl")) == 3   # rien en double


def test_exemples_d_entrainement_par_cours(corpus):
    dossier, sortie, _ = corpus
    ds.construire(dossier, sortie, par_section=2)
    paires = ds._lire_jsonl(sortie / "paires.jsonl")
    exemples = [json.loads(l) for nom in ds.DECOUPAGE
                for l in (sortie / f"sft_{nom}.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(exemples) == 2                                  # une section par cours
    # Un cours n'est jamais à cheval sur deux parties
    assert len({p["partie"] for p in paires if p["domaine"] == "maths"}) == 1
    derivee = next(e for e in exemples if "Dérivée" in e["messages"][0]["content"])
    assert "génère exactement 2 couples" in derivee["messages"][0]["content"]
    sortie_attendue = json.loads(derivee["messages"][1]["content"])["questions"]
    assert [q["question"] for q in sortie_attendue] == ["Définir la dérivée de f en a.", "Pourquoi h tend-il vers 0 ?"]
    assert set(sortie_attendue[0]) == set(ds.CHAMPS_SFT)


def test_relecture_comptee_dans_la_fiche(corpus):
    dossier, sortie, _ = corpus
    ds.construire(dossier, sortie, par_section=2)
    chemin = sortie / "relecture.csv"
    lignes = list(csv.reader(chemin.read_text(encoding="utf-8-sig").splitlines(), delimiter=";"))
    assert len(lignes) == 2                                    # en-tête + 5 % de 3 paires (au moins 1)
    lignes[1][5] = "non"
    with open(chemin, "w", newline="", encoding="utf-8-sig") as f:
        csv.writer(f, delimiter=";").writerows(lignes)
    mesures = ds.fiche(sortie)
    assert (mesures["relues"], mesures["relue_non"]) == (1, 1)
    assert "taux de rejet à la relecture : 100.0 %" in (sortie / "FICHE.md").read_text(encoding="utf-8")
    # La relecture remplie n'est jamais écrasée
    assert chemin.read_text(encoding="utf-8-sig").count(";non;") == 1


def test_partie_stable():
    assert ds.partie("0000000000") == "train"
    assert {ds.partie(f"{i:010x}") for i in range(0, 10**6, 997)} == {"train", "val", "test"}


# ── Plafond de sections par cours (équilibre des domaines, budget GPU) ─────────
def test_echantillonner_sections_regulierement():
    sections = list(range(250))
    retenues = rag.echantillonner_sections(sections, 40)
    assert len(retenues) == 40 and retenues == sorted(set(retenues))
    assert retenues[0] == 0 and retenues[-1] >= 240          # tout le document est couvert
    assert rag.echantillonner_sections(sections[:30], 40) == sections[:30]


def test_long_cours_plafonne(monkeypatch):
    longues = [SimpleNamespace(page_content=f"Section {k} : un paragraphe du cours.", metadata={}) for k in range(100)]
    monkeypatch.setattr(rag, "_sections_du_pdf", lambda contenu: longues)
    appels = []

    class FauxLLM:
        def __init__(self, **kw):
            pass

        def invoke(self, messages):
            appels.append(1)
            return SimpleNamespace(content=json.dumps({"questions": []}))
    monkeypatch.setattr(rag, "ChatOllama", FauxLLM)

    _, rapport = rag.generer_questions_pdf(b"%PDF", "long.pdf", 4 * 10, sections_max=10)
    assert rapport["sections"] == 100 and rapport["sections_retenues"] == 10
    assert rapport["sections_interrogees"] == 10              # 4 questions sur chacune des 10, pas 1 sur 40
    _, rapport = rag.generer_questions_pdf(b"%PDF", "long.pdf", 4 * 100)
    assert rapport["sections_retenues"] == 100                # l'application n'est pas plafonnée
