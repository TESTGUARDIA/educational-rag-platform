"""GEN-05 : niveau de Bloom et difficulté de chaque question, du modèle jusqu'à la base."""

import json
from types import SimpleNamespace

import pytest

from src.api import rag
from src.api.rag import BLOOM, DIFFICULTES, annoter_niveaux, bloom_par_verbe, schema_questions

from .conftest import PDF


@pytest.mark.parametrize("question, niveau", [
    ("Définir la dérivée d'une fonction en un point.", "memoriser"),
    ("Qu'est-ce que la photosynthèse ?", "memoriser"),
    ("Expliquer pourquoi une fonction dérivable est continue.", "comprendre"),
    ("Calculer la dérivée de x ↦ ln(1 + x²).", "appliquer"),
    ("Comparer la photosynthèse en C3 et en C4.", "analyser"),
    ("Justifier que la réciproque est fausse.", "evaluer"),
    ("Proposer une expérience pour mesurer le dégagement de dioxygène.", "creer"),
    ("Dérivée et continuité.", None),
])
def test_bloom_par_verbe(question, niveau):
    assert bloom_par_verbe(question) == niveau


def test_verbe_le_plus_exigeant_retenu():
    assert bloom_par_verbe("Définir puis justifier la propriété.") == "evaluer"


@pytest.mark.parametrize("brut, bloom, difficulte, origine", [
    ({"bloom": "Mémoriser", "difficulte": "Facile"}, "memoriser", "facile", "modele"),
    ({"bloom": "ÉVALUER", "difficulte": "moyenne"}, "evaluer", "moyen", "modele"),
    ({"bloom": "application", "difficulte": "difficile"}, "appliquer", "difficile", "modele"),
    ({"bloom": "n'importe quoi", "difficulte": "?"}, "appliquer", "moyen", "verbe"),   # repli
    ({}, "appliquer", "moyen", "verbe"),
])
def test_annotation_normalisee(brut, bloom, difficulte, origine):
    q = annoter_niveaux({"question": "Calculer f'(2).", **brut})
    assert (q["bloom"], q["difficulte"], q["bloom_origine"]) == (bloom, difficulte, origine)


def test_repli_sans_verbe_reconnu():
    q = annoter_niveaux({"question": "Dérivée et continuité."})
    assert q["bloom"] == "comprendre" and q["bloom_origine"] == "verbe"


def test_schema_impose_les_niveaux():
    item = schema_questions(2)["properties"]["questions"]["items"]
    assert item["properties"]["bloom"]["enum"] == BLOOM
    assert item["properties"]["difficulte"]["enum"] == DIFFICULTES
    assert {"bloom", "difficulte"} <= set(item["required"])


def test_rapport_de_repartition(monkeypatch):
    cours = "La dérivée de f en a est la limite du taux d'accroissement quand h tend vers 0."
    monkeypatch.setattr(rag, "_texte_du_pdf", lambda contenu: cours)
    sortie = {"questions": [
        {"question": "Définir la dérivée de f en a.", "raisonnement": "", "reponse": "R",
         "source": "La dérivée de f en a est la limite du taux", "bloom": "memoriser", "difficulte": "facile"},
        {"question": "Expliquer le rôle de h dans la définition de la dérivée.", "raisonnement": "",
         "reponse": "R", "source": "limite du taux d'accroissement quand h tend vers 0",
         "bloom": "appliquer", "difficulte": "moyen"},
    ]}

    class FauxLLM:
        def __init__(self, **kw): pass
        def invoke(self, messages): return SimpleNamespace(content=json.dumps(sortie))

    monkeypatch.setattr(rag, "ChatOllama", FauxLLM)
    questions, rapport = rag.generer_questions_pdf(b"%PDF", "cours.pdf", nb_questions=2)
    assert [q["bloom"] for q in questions] == ["memoriser", "appliquer"]
    assert rapport["bloom"]["memoriser"] == 1 and rapport["difficulte"]["moyen"] == 1
    assert rapport["bloom_accord_verbe"] == "1/2"      # « Expliquer » suggère « comprendre »


# ── Stockage et visibilité (backend) ──────────────────────────────────────────
def test_niveaux_et_source_enregistres(client, prof, eleve, faux_modeles):
    did = client.post("/devoirs", headers=prof, json={"titre": "Dérivées"}).json()["id"]
    r = client.post(f"/devoirs/{did}/generer", headers=prof,
                    files={"fichier": ("cours.pdf", PDF, "application/pdf")}, data={"nb_questions": "2"})
    assert r.status_code == 200, r.text
    q = r.json()["questions"][0]
    assert (q["source"], q["bloom"], q["difficulte"]) == ("Citation 1 du cours", "comprendre", "moyen")

    # L'élève voit le niveau mais ni la réponse attendue ni la citation qui la contient
    vues = client.get(f"/devoirs/{did}/questions", headers=eleve).json()
    assert vues[0]["bloom"] == "comprendre"
    assert "source" not in vues[0] and "reponse_attendue" not in vues[0]


# ── Mesure de l'accord avec un enseignant (scripts/accord_gen05.py) ───────────
def test_accord_enseignant_de_bout_en_bout(tmp_path):
    import csv
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    import accord_gen05 as accord

    niveaux = [("memoriser", "facile"), ("appliquer", "moyen"), ("analyser", "difficile"), ("evaluer", "moyen")]
    mesures = tmp_path / "mesures.json"
    mesures.write_text(json.dumps({"rapports": [{"fichier": "cours.pdf", "modele": "test", "questions": [
        {"question": f"Q{i}", "reponse": f"R{i}", "bloom": b, "difficulte": d, "bloom_origine": "modele",
         "bloom_verbe": "memoriser"}
        for i, (b, d) in enumerate(niveaux)]}]}), encoding="utf-8")
    accord.exporter([mesures], n=4, graine=0, dossier=tmp_path)

    # Le fichier envoyé à l'enseignant ne révèle pas les niveaux du modèle
    contenu = (tmp_path / accord.CSV_ENSEIGNANT).read_text(encoding="utf-8-sig")
    assert "analyser" not in contenu.split("Consigne")[0]

    # L'enseignant annote : d'accord sur Bloom 3 fois sur 4 (dont un numéro et un accent), toujours sur la difficulté
    etiquettes = json.loads((tmp_path / accord.ETIQUETTES).read_text(encoding="utf-8"))
    lignes = list(csv.reader(contenu.splitlines(), delimiter=";"))
    for ligne in lignes[1:]:
        if ligne and ligne[0].isdigit():
            m = etiquettes[ligne[0]]
            ligne[4] = {"memoriser": "Mémoriser", "appliquer": "3", "analyser": "analyse",
                        "evaluer": "creer"}[m["bloom"]]
            ligne[5] = m["difficulte"]
    with open(tmp_path / accord.CSV_ENSEIGNANT, "w", newline="", encoding="utf-8-sig") as f:
        csv.writer(f, delimiter=";").writerows(lignes)

    res = accord.comparer(tmp_path)
    assert res["bloom"]["n"] == 4 and res["bloom"]["accord"] == 0.75
    assert res["bloom"]["accord_a_un_niveau_pres"] == 1.0          # évaluer / créer : niveaux voisins
    assert res["difficulte"]["accord"] == 1.0 and res["difficulte"]["kappa"] == 1.0
    assert [d[1:4] for d in res["desaccords"]] == [("bloom", "evaluer", "creer")]
    # La règle sur le verbe (toujours « memoriser » ici) ne s'accorde qu'avec la 1re annotation
    assert res["bloom_par_verbe"]["n"] == 4 and res["bloom_par_verbe"]["accord"] == 0.25


def test_kappa_hasard_et_accord_parfait():
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    from accord_gen05 import kappa

    assert kappa([("a", "a"), ("b", "b")]) == 1.0
    assert kappa([("a", "a"), ("a", "b"), ("b", "a"), ("b", "b")]) == 0.0


# ── GEN-08 : difficulté visée, pour mesurer l'écart visée / observée ─────────
def test_difficulte_visee_dans_la_consigne(monkeypatch):
    monkeypatch.setattr(rag, "_texte_du_pdf", lambda contenu: "La dérivée de f en a est la limite du taux.")
    prompts = []

    class FauxLLM:
        def __init__(self, **kw): pass
        def invoke(self, messages):
            prompts.append(messages[0].content)
            return SimpleNamespace(content='{"questions": []}')

    monkeypatch.setattr(rag, "ChatOllama", FauxLLM)
    _, rapport = rag.generer_questions_pdf(b"%PDF", "cours.pdf", 1, difficulte_visee="difficile")
    assert 'Difficulté visée : toutes les questions doivent être de difficulté "difficile"' in prompts[0]
    assert rapport["difficulte_visee"] == "difficile"
    rag.generer_questions_pdf(b"%PDF", "cours.pdf", 1)
    assert "Difficulté visée" not in prompts[1]
