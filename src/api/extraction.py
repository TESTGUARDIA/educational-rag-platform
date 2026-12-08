"""
Contrôle et extraction des cours PDF (ING-01, ING-02, ING-03).

ING-01 : `verifier_pdf` refuse tout fichier qui n'est pas un PDF lisible (signature
         `%PDF-`, ouverture réelle), de plus de 20 Mo ou de plus de 300 pages.
ING-02 : `extraire_texte` nettoie la couche texte : normalisation Unicode, caractères
         parasites, césures, numéros de page, en-têtes et pieds de page répétés.
ING-03 : la structure est conservée en Markdown : titres (`#`, `##`, `###` d'après la
         taille de police), listes à puces (`- `), paragraphes. Les formules gardent
         leurs symboles Unicode ; pour les PDF dont la couche texte est illisible
         (Word, Cambria Math), voir l'extraction par vision du prototype
         (src/generation/problemes).
ING-04 : une page sans texte mais avec une image (cours numérisé) est lue par OCR
         (Tesseract, via PyMuPDF), en français et en anglais. Sans Tesseract, un PDF
         entièrement numérisé est refusé à l'import avec un message clair, plutôt que de
         donner un cours vide à la génération.
"""

import logging
import re
import unicodedata
from collections import Counter
from functools import lru_cache

import pymupdf

TAILLE_MAX = 20 * 1024 * 1024
PAGES_MAX = 300
FICHIERS_MAX = 10
OCR_LANGUES = "fra+eng"
OCR_DPI = 300
TEXTE_MIN_PAGE = 20          # caractères : en dessous, une page qui contient une image est numérisée

logger = logging.getLogger(__name__)


class PDFRefuse(ValueError):
    """PDF refusé à l'import (ING-01) ; le message est destiné à l'enseignant."""


def verifier_pdf(contenu: bytes, nom: str = "cours.pdf") -> int:
    """ING-01 : lève PDFRefuse si le fichier n'est pas un cours PDF acceptable ; renvoie le nombre de pages."""
    if not contenu.startswith(b"%PDF-"):
        raise PDFRefuse(f"{nom} : ce fichier n'est pas un PDF")
    if len(contenu) > TAILLE_MAX:
        raise PDFRefuse(f"{nom} : fichier trop volumineux (maximum 20 Mo)")
    try:
        doc = pymupdf.open(stream=contenu, filetype="pdf")
    except Exception:
        raise PDFRefuse(f"{nom} : PDF illisible ou endommagé")
    with doc:
        if doc.needs_pass:
            raise PDFRefuse(f"{nom} : PDF protégé par un mot de passe")
        if doc.page_count == 0:
            raise PDFRefuse(f"{nom} : PDF sans page")
        if doc.page_count > PAGES_MAX:
            raise PDFRefuse(f"{nom} : {doc.page_count} pages (maximum {PAGES_MAX})")
        # ING-04 : un cours entièrement numérisé ne peut être lu que par OCR
        if not ocr_disponible() and all(page_numerisee(p) for p in doc):
            raise PDFRefuse(f"{nom} : PDF numérisé (pages en image) ; la reconnaissance de "
                            "caractères (OCR) n'est pas installée sur ce serveur")
        return doc.page_count


# ── OCR des pages numérisées (ING-04) ────────────────────────────────────────
@lru_cache(maxsize=1)
def ocr_disponible() -> bool:
    """Tesseract et ses langues sont-ils installés (image Docker : oui ; poste de dev : pas forcément) ?"""
    try:
        return bool(pymupdf.get_tessdata())
    except Exception:
        return False


def page_numerisee(page) -> bool:
    """Page sans couche texte utilisable mais avec au moins une image : un scan."""
    return len(page.get_text("text").strip()) < TEXTE_MIN_PAGE and bool(page.get_images())


def _dict_de_page(page) -> dict:
    """Contenu structuré de la page : couche texte du PDF, ou texte reconnu par OCR pour un scan."""
    if page_numerisee(page) and ocr_disponible():
        logger.info("[ING-04] OCR de la page %d", page.number + 1)
        ocr = page.get_textpage_ocr(language=OCR_LANGUES, dpi=OCR_DPI, full=True)
        return page.get_text("dict", textpage=ocr, flags=pymupdf.TEXT_PRESERVE_WHITESPACE)
    return page.get_text("dict", flags=pymupdf.TEXT_PRESERVE_WHITESPACE)


# ── Nettoyage (ING-02) ───────────────────────────────────────────────────────
_PARASITES = re.compile(r"[�□■­​-‏﻿]")   # �, □, ■, tiret conditionnel, espaces nuls
_CONTROLE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_ESPACES = re.compile(r"[ \t  -  ]+")
_NUMERO_PAGE = re.compile(r"^\s*(page\s*)?\d{1,4}(\s*(/|sur)\s*\d{1,4})?\s*$", re.I)
_PUCE = re.compile(r"^\s*[•◦▪▫●○■□►▸‣⁃∙·\-–—]\s+")
_PUCE_SEULE = re.compile(r"^\s*[•◦▪▫●○■□►▸‣⁃∙·]\s*$")


def nettoyer(texte: str) -> str:
    """Normalisation Unicode (NFKC : ligatures « ﬁ », exposants…), parasites et espaces."""
    texte = unicodedata.normalize("NFKC", texte)
    texte = _PARASITES.sub("", texte)
    texte = _CONTROLE.sub("", texte)
    return _ESPACES.sub(" ", texte).strip()


def _cle_repetition(ligne: str) -> str:
    """Les en-têtes et pieds de page varient souvent par un numéro : on les ignore pour comparer."""
    return re.sub(r"\d+", "#", ligne.lower()).strip()


# ── Extraction structurée (ING-03) ───────────────────────────────────────────
def _lignes_de_page(page) -> list[dict]:
    """Lignes d'une page avec leur taille de police dominante, leur graisse et leur position."""
    lignes = []
    hauteur = page.rect.height or 1
    for bloc in _dict_de_page(page)["blocks"]:
        for ligne in bloc.get("lines", []):
            spans = [s for s in ligne["spans"] if s["text"].strip()]
            if not spans:
                continue
            texte = nettoyer("".join(s["text"] for s in ligne["spans"]))
            if not texte:
                continue
            poids = Counter()
            for s in spans:
                poids[round(s["size"], 1)] += len(s["text"].strip())
            lignes.append({
                "texte": texte,
                "taille": poids.most_common(1)[0][0],
                "gras": all(s["flags"] & 16 for s in spans),
                "bloc": id(bloc),
                "y": ligne["bbox"][1] / hauteur,
            })
    return lignes


def _niveaux_de_titre(lignes: list[dict], corps: float) -> dict[float, int]:
    """Tailles nettement plus grandes que le corps → niveaux 1 à 3, de la plus grande à la plus petite."""
    grandes = sorted({l["taille"] for l in lignes if l["taille"] >= corps * 1.15}, reverse=True)
    return {t: min(i + 1, 3) for i, t in enumerate(grandes)}


def extraire_texte(contenu: bytes) -> str:
    """Texte du PDF en Markdown simple : titres, listes, paragraphes ; en-têtes et numéros de page retirés."""
    with pymupdf.open(stream=contenu, filetype="pdf") as doc:
        pages = [_lignes_de_page(p) for p in doc]

    toutes = [l for p in pages for l in p]
    if not toutes:
        return ""
    tailles = Counter()
    for l in toutes:
        tailles[l["taille"]] += len(l["texte"])
    corps = tailles.most_common(1)[0][0]
    niveaux = _niveaux_de_titre(toutes, corps)

    # En-têtes / pieds de page : même ligne (aux numéros près) en haut ou en bas d'au
    # moins 3 pages (les titres courants changent à chaque chapitre : pas de « moitié »).
    marges = Counter(_cle_repetition(l["texte"]) for p in pages
                     for l in {_cle_repetition(x["texte"]): x for x in p
                               if x["y"] < 0.1 or x["y"] > 0.9}.values())
    seuil = 3 if len(pages) >= 3 else len(pages) + 1     # sous 3 pages : rien n'est répété
    repetees = {cle for cle, n in marges.items() if n >= seuil}

    morceaux: list[str] = []
    paragraphe: list[str] = []
    bloc_courant = None

    def fermer():
        if paragraphe:
            morceaux.append(_joindre(paragraphe))
            paragraphe.clear()

    for p in pages:
        for l in p:
            texte = l["texte"]
            if _NUMERO_PAGE.match(texte) or _cle_repetition(texte) in repetees or _PUCE_SEULE.match(texte):
                continue
            niveau = niveaux.get(l["taille"])
            court = len(texte) <= 120 and not texte.endswith((".", ",", ";", ":"))
            if niveau and court:
                fermer()
                morceaux.append(f"{'#' * niveau} {texte}")
            elif l["gras"] and len(texte) <= 80 and not texte.endswith((".", ",")) and l["bloc"] != bloc_courant:
                fermer()                                  # intertitre en gras de la taille du corps
                morceaux.append(f"### {texte}")
            elif _PUCE.match(texte):
                fermer()
                paragraphe.append("- " + _PUCE.sub("", texte))
            else:
                if l["bloc"] != bloc_courant and paragraphe and not paragraphe[0].startswith("- "):
                    fermer()
                paragraphe.append(texte)
            bloc_courant = l["bloc"]
        fermer()
    return "\n\n".join(m for m in morceaux if m.strip())


def _joindre(lignes: list[str]) -> str:
    """Recolle les lignes d'un paragraphe, en réparant les césures « déri- / vable »."""
    texte = lignes[0]
    for suite in lignes[1:]:
        if re.search(r"\w-$", texte) and suite[:1].islower():
            texte = texte[:-1] + suite
        else:
            texte = f"{texte} {suite}"
    return texte
