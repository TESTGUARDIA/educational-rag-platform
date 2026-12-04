"""Import et extraction des cours PDF (src/api/extraction.py) : ING-01, ING-02, ING-03."""

import pymupdf
import pytest

from src.api import extraction
from src.api.extraction import PDFRefuse, extraire_texte, nettoyer, verifier_pdf
from src.api.rag import decouper_sections


def fabriquer_pdf(pages: list[list[tuple[str, float, bool]]], mot_de_passe: str | None = None) -> bytes:
    """PDF de test : chaque page est une liste de lignes (texte, taille de police, gras)."""
    doc = pymupdf.open()
    for lignes in pages:
        page = doc.new_page()
        page.insert_text((72, 30), "Cours de test - Chapitre 1", fontsize=8)       # en-tête courant
        y = 80
        for texte, taille, gras in lignes:
            # Un paragraphe de plusieurs lignes (séparées par « | ») forme un seul bloc, comme dans un vrai PDF
            lignes_paragraphe = texte.split(" | ")
            page.insert_text((72, y), "\n".join(lignes_paragraphe), fontsize=taille,
                             fontname="hebo" if gras else "helv")
            y += taille * 1.6 * len(lignes_paragraphe) + taille
        page.insert_text((290, 800), str(page.number + 1), fontsize=8)              # numéro de page
    options = {}
    if mot_de_passe:
        options = {"encryption": pymupdf.PDF_ENCRYPT_AES_256, "user_pw": mot_de_passe, "owner_pw": mot_de_passe}
    contenu = doc.tobytes(**options)
    doc.close()
    return contenu


CORPS = 10
COURS = [
    [("Les derivees", 20, False),
     ("Definition", 15, False),
     ("La derivee de f en a est la limite du taux d'accroissement quand h tend vers 0.", CORPS, False),
     ("Une fonction derivable en a est continue en a ; la reciproque est fausse, la valeur | "
      "absolue en donne un contre-exemple car elle n'est pas deri- | vable en 0.", CORPS, False)],
    [("Proprietes", 15, False),
     ("• la derivee d'une somme est la somme des derivees | "
      "• la derivee d'un produit suit la regle de Leibniz", CORPS, False),
     ("Methode de calcul", CORPS, True),
     ("On decompose la fonction en fonctions usuelles puis on applique les regles.", CORPS, False)],
    [("Applications", 15, False),
     ("Le signe de la derivee donne les variations de la fonction sur un intervalle.", CORPS, False)],
]


# ── ING-01 : refuser tout ce qui n'est pas un cours PDF acceptable ────────────
def test_pdf_valide_accepte():
    assert verifier_pdf(fabriquer_pdf(COURS)) == 3


@pytest.mark.parametrize("contenu, message", [
    (b"PK\x03\x04 un docx renomme en .pdf", "pas un PDF"),
    (b"\x89PNG\r\n\x1a\n", "pas un PDF"),
    (b"%PDF-1.7\n tronque et illisible", "illisible"),
])
def test_faux_pdf_refuse(contenu, message):
    with pytest.raises(PDFRefuse, match=message):
        verifier_pdf(contenu, "cours.pdf")


def test_pdf_trop_lourd(monkeypatch):
    monkeypatch.setattr(extraction, "TAILLE_MAX", 100)
    with pytest.raises(PDFRefuse, match="20 Mo"):
        verifier_pdf(fabriquer_pdf(COURS))


def test_pdf_trop_de_pages(monkeypatch):
    monkeypatch.setattr(extraction, "PAGES_MAX", 2)
    with pytest.raises(PDFRefuse, match="3 pages"):
        verifier_pdf(fabriquer_pdf(COURS))


def test_pdf_protege_refuse():
    with pytest.raises(PDFRefuse, match="mot de passe"):
        verifier_pdf(fabriquer_pdf(COURS, mot_de_passe="secret"))


# ── ING-02 : texte propre ─────────────────────────────────────────────────────
def test_nettoyage_unicode():
    assert nettoyer("étude de la ﬁn  du cours �□") == "étude de la fin du cours"


def test_entetes_numeros_de_page_et_cesures():
    texte = extraire_texte(fabriquer_pdf(COURS))
    assert "Cours de test" not in texte                    # en-tête répété sur toutes les pages
    assert not any(l.strip().isdigit() for l in texte.splitlines())   # numéros de page
    assert "n'est pas derivable en 0." in texte            # césure « deri- / vable » recollée


# ── ING-03 : structure conservée ──────────────────────────────────────────────
def test_titres_listes_et_paragraphes():
    texte = extraire_texte(fabriquer_pdf(COURS))
    blocs = texte.split("\n\n")
    assert "# Les derivees" in blocs
    assert "## Definition" in blocs and "## Proprietes" in blocs and "## Applications" in blocs
    assert "### Methode de calcul" in blocs                 # intertitre en gras
    assert ("- la derivee d'une somme est la somme des derivees\n"
            "- la derivee d'un produit suit la regle de Leibniz") in texte or \
           "- la derivee d'une somme est la somme des derivees" in blocs
    # Les lignes d'un même paragraphe sont recollées
    assert any(b.startswith("Une fonction derivable en a est continue en a ; la reciproque est fausse, "
                            "la valeur absolue") for b in blocs)


def test_sections_suivent_les_titres_et_couvrent_tout():
    texte = extraire_texte(fabriquer_pdf(COURS))
    sections = decouper_sections(texte, taille=200)
    assert all(len(s.page_content) <= 200 + 60 for s in sections)   # + titre de rappel éventuel
    assert any(s.page_content.startswith("## Proprietes") for s in sections)
    # Tout le cours est couvert : chaque paragraphe se retrouve dans une section
    for bloc in texte.split("\n\n"):
        assert any(bloc in s.page_content for s in sections) or len(bloc) > 200


def test_section_coupee_rappelle_son_titre():
    texte = "## Chapitre A\n\n" + "\n\n".join(f"Paragraphe {i} " + "mot " * 30 for i in range(4))
    sections = decouper_sections(texte, taille=300)
    assert len(sections) > 1
    assert all(s.page_content.startswith("## Chapitre A") for s in sections)
    assert sections[1].page_content.startswith("## Chapitre A (suite)")
