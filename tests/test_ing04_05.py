"""ING-05 (langue, tokenisation, lemmatisation) et ING-04 (OCR des cours numérisés)."""

import json
from types import SimpleNamespace

import pymupdf
import pytest

from src.api import extraction, nlp, rag
from src.api.extraction import PDFRefuse, extraire_texte, verifier_pdf


# ── ING-05 : langue ───────────────────────────────────────────────────────────
@pytest.mark.parametrize("texte, langue", [
    ("La dérivée de f en a est la limite du taux d'accroissement quand h tend vers 0.", "fr"),
    ("The derivative of f at a is the limit of the difference quotient as h tends to 0.", "en"),
    ("Les plantes captent l'énergie lumineuse grâce à la chlorophylle.", "fr"),
    ("Plants capture light energy through chlorophyll in their leaves.", "en"),
    ("Définir la dérivée.", "fr"),                          # court, mais accentué
    ("Why is the sky blue?", "en"),
    ("La Révolution française débute en 1789.", "fr"),
    ("It was the first law of motion stated by Newton.", "en"),
])
def test_detection_de_la_langue(texte, langue):
    assert nlp.detecter_langue(texte) == langue


def test_langue_indecidable():
    assert nlp.detecter_langue("$x^2 + y^2 = 1$", defaut="fr") == "fr"
    assert nlp.detecter_langue("") is None


def test_mots_ambigus_ne_comptent_pas():
    # « a », « on », « or » existent dans les deux langues
    assert nlp.scores_langue("a on or") == {"fr": 0.0, "en": 0.0}


# ── ING-05 : tokenisation, lemmatisation ──────────────────────────────────────
spacy_fr = pytest.mark.skipif(nlp._modele_spacy("fr") is None, reason="modèle spaCy français absent")
spacy_en = pytest.mark.skipif(nlp._modele_spacy("en") is None, reason="modèle spaCy anglais absent")


@spacy_fr
def test_lemmes_francais():
    assert nlp.lemmes("Les dérivées des fonctions usuelles sont continues.") == \
        ["dérivée", "fonction", "usuel", "continu"]


@spacy_en
def test_lemmes_anglais():
    assert nlp.lemmes("The derivatives of usual functions are continuous.") == \
        ["derivative", "usual", "function", "continuous"]


@spacy_fr
def test_jetons_sans_ponctuation():
    jetons = nlp.analyser("Calculer la dérivée : elle est continue.", "fr")
    assert [j.texte for j in jetons] == ["Calculer", "la", "dérivée", "elle", "est", "continue"]
    assert next(j for j in jetons if j.texte == "Calculer").categorie == "VERB"


def test_repli_sans_spacy(monkeypatch):
    monkeypatch.setattr(nlp, "_modele_spacy", lambda langue: None)
    jetons = nlp.analyser("Les dérivées sont continues.", "fr")
    assert [j.lemme for j in jetons] == ["les", "dérivées", "sont", "continues"]
    assert nlp.lemmes("Les dérivées sont continues.", "fr") == ["dérivées", "continues"]


# ── ING-05 dans la génération : questions dans la langue du cours ─────────────
def _generer(monkeypatch, texte):
    monkeypatch.setattr(rag, "_texte_du_pdf", lambda contenu: texte)
    prompts = []

    class FauxLLM:
        def __init__(self, **kw): pass
        def invoke(self, messages):
            prompts.append(messages[0].content)
            return SimpleNamespace(content=json.dumps({"questions": []}))

    monkeypatch.setattr(rag, "ChatOllama", FauxLLM)
    _, rapport = rag.generer_questions_pdf(b"%PDF", "cours.pdf", 1)
    return prompts[0], rapport


def test_cours_anglais_questions_en_anglais(monkeypatch):
    prompt, rapport = _generer(monkeypatch, "Photosynthesis is the process by which plants use the energy of light.")
    assert rapport["langue"] == "en"
    assert "Le cours est en anglais" in prompt


def test_cours_francais_consigne_inchangee(monkeypatch):
    prompt, rapport = _generer(monkeypatch, "La photosynthèse est le processus par lequel les plantes utilisent la lumière.")
    assert rapport["langue"] == "fr"
    assert "Le cours est en anglais" not in prompt


@pytest.mark.parametrize("question, niveau", [
    ("Define the derivative.", "memoriser"), ("What is photosynthesis?", "memoriser"),
    ("Explain why plants need light.", "comprendre"), ("Calculate f(2).", "appliquer"),
    ("Compare C3 and C4 plants.", "analyser"), ("Justify the claim.", "evaluer"),
    ("Propose an experiment.", "creer"),
    ("Quelle est la devise de la République ?", "memoriser"),   # « devise » n'est pas « devise a »
])
def test_bloom_par_verbe_anglais(question, niveau):
    assert rag.bloom_par_verbe(question) == niveau


# ── ING-04 : cours numérisé ───────────────────────────────────────────────────
def _pdf_numerise(texte="Chapitre 1. La dérivée d'une fonction.") -> bytes:
    """Un PDF « scanné » : la page est une image, sans couche texte."""
    with pymupdf.open() as source:
        page = source.new_page()
        page.insert_text((72, 100), texte, fontsize=14)
        image = page.get_pixmap(dpi=150).tobytes("png")
    with pymupdf.open() as scan:
        scan.new_page().insert_image(pymupdf.Rect(0, 0, 595, 842), stream=image)
        return scan.tobytes()


def test_page_numerisee_reconnue():
    with pymupdf.open(stream=_pdf_numerise(), filetype="pdf") as doc:
        assert extraction.page_numerisee(doc[0])
    with pymupdf.open() as doc:
        doc.new_page().insert_text((72, 72), "Un vrai texte de cours, assez long pour compter.")
        assert not extraction.page_numerisee(doc[0])


def test_scan_refuse_sans_ocr(monkeypatch):
    monkeypatch.setattr(extraction, "ocr_disponible", lambda: False)
    with pytest.raises(PDFRefuse, match="numérisé"):
        verifier_pdf(_pdf_numerise(), "scan.pdf")


def test_scan_lu_par_ocr(monkeypatch):
    """Le texte reconnu passe par la même mise en forme que la couche texte (OCR simulé)."""
    monkeypatch.setattr(extraction, "ocr_disponible", lambda: True)
    reconnu = {"blocks": [{"lines": [
        {"bbox": (72, 300, 400, 320), "spans": [{"text": "La dérivée de f en a est la limite", "size": 11, "flags": 0}]},
        {"bbox": (72, 320, 400, 340), "spans": [{"text": "du taux d'accroissement.", "size": 11, "flags": 0}]},
    ]}]}
    appels = []

    def faux_ocr(self, **kw):
        appels.append(kw)
        return "page OCR"

    monkeypatch.setattr(pymupdf.Page, "get_textpage_ocr", faux_ocr)
    vrai_get_text = pymupdf.Page.get_text
    monkeypatch.setattr(pymupdf.Page, "get_text",
                        lambda self, mode="text", **kw: reconnu if kw.get("textpage") == "page OCR"
                        else vrai_get_text(self, mode, **kw))
    assert verifier_pdf(_pdf_numerise(), "scan.pdf") == 1
    assert extraire_texte(_pdf_numerise()) == "La dérivée de f en a est la limite du taux d'accroissement."
    assert appels[0]["language"] == "fra+eng"


@pytest.mark.skipif(not extraction.ocr_disponible(), reason="Tesseract absent (présent dans l'image Docker)")
def test_ocr_reel():
    texte = extraire_texte(_pdf_numerise("Chapitre 1. La derivee d'une fonction."))
    assert "derivee" in texte.lower() and "fonction" in texte.lower()


# ── Mesure du critère ING-05 (scripts/mesurer_langue.py) ──────────────────────
def test_echantillon_sans_bibliographie_ni_formules(tmp_path):
    import random
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    import mesurer_langue as ml

    texte = ("La dérivée mesure la variation instantanée d'une fonction en un point donné.\n\n"
             "x3+1 2) x2 x3+1 3) x5 x3−x2−x+1 et ainsi de suite.\n\n"
             "## Références\n\nSmith, « Solar energy harvesting in the epicuticle of hornets », Nature.")
    extraits = ml.extraits(texte, random.Random(0))
    assert all("Solar" not in e for e in extraits)                 # bibliographie exclue
    assert any("dérivée" in e for e in extraits)
    ecartes = __import__("collections").Counter()
    assert ml.extraits("x3+1 2) x2 x3+1 3) x5 x3−x2−x+1 et ainsi de suite.", random.Random(0), ecartes) == []
    assert sum(ecartes.values()) == 1                               # formules seules : sans langue

    (tmp_path / "fr.txt").write_text(texte, encoding="utf-8")
    (tmp_path / "en.txt").write_text("The derivative measures how a function changes at a given point.",
                                     encoding="utf-8")
    chemin = ml.echantillon({"fr": [tmp_path / "fr.txt"], "en": [tmp_path / "en.txt"]}, 4, tmp_path)
    assert ml.mesurer(chemin)["taux"] == 1.0
