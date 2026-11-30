"""
Anonymisation des copies avant stockage (ENF-02).

    from src.data.anonymisation import anonymiser
    texte, rapport = anonymiser("Je suis Lucas Moreau, lucas@exemple.fr", noms_connus=["Lucas Moreau"])
    # texte   = "Je suis [NOM], [EMAIL]"
    # rapport = {"NOM": 1, "EMAIL": 1, "TEL": 0, "NUM_ETUDIANT": 0}

Remplacements, dans cet ordre :
  1. adresses e-mail            -> [EMAIL]
  2. numéros de téléphone (FR)  -> [TEL]
  3. numéros d'étudiant         -> [NUM_ETUDIANT]  (seulement s'ils sont annoncés :
                                   « n° étudiant », « matricule »… ; un nombre seul n'est
                                   jamais remplacé, les copies de maths en sont pleines)
  4. noms connus (liste de la classe), insensibles à la casse et aux accents -> [NOM]
  5. noms de personnes détectés par spaCy (PER en français, PERSON en anglais) -> [NOM]

Le rapport ne contient que des nombres, jamais les valeurs remplacées : il peut être
journalisé sans risque. Si spaCy ou son modèle est absent (hors Docker), l'étape 5 est
sautée avec un avertissement : les étapes 1 à 4 restent appliquées.
"""

from __future__ import annotations

import importlib.util
import logging
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

log = logging.getLogger("testguardai.anonymisation")

TYPES = ("NOM", "EMAIL", "TEL", "NUM_ETUDIANT")

# Noms de savants cités dans les cours (« théorème de Pythagore ») : ce ne sont pas des
# données personnelles, et les masquer fausserait la correction automatique. La NER ne
# les remplace pas. Un élève qui porte un de ces noms reste masqué par la liste de la
# classe (étape 4, appliquée avant la NER).
NOMS_PROTEGES = frozenset("""
abel ampere archimede avogadro banach bayes bernoulli bezout bohr boltzmann bolzano boole
cantor carnot cauchy cayley chasles coulomb cramer darboux descartes dirac dirichlet einstein
euclide euler faraday fermat fibonacci fourier fresnel galilee galois gauss gram green
hamilton heisenberg heine hermite hilbert hooke huygens jacobi jordan joule kelvin kepler
kirchhoff kolmogorov lagrange laplace lavoisier lebesgue legendre leibniz lorentz maclaurin
markov maxwell mendeleiev moivre napier navier newton noether ohm pascal planck poisson
pythagore riemann rolle schmidt schrodinger schwarz simpson stirling stokes sylvester taylor
tchebychev thales turing wallis watt weierstrass young
""".split())
MODELES_SPACY = {"fr": ("fr_core_news_md", "PER"), "en": ("en_core_web_sm", "PERSON")}
LONGUEUR_MIN_PARTIE_NOM = 3     # « Le », « Da » : trop courts pour être cherchés seuls

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
# 06 12 34 56 78 · 06.12.34.56.78 · 0612345678 · +33 6 12 34 56 78 · 0033 6 12 34 56 78
_TEL = re.compile(r"(?<![\w+])(?:(?:\+|00)33\s?(?:\(0\)\s?)?|0)[1-9](?:[\s.-]?\d{2}){4}(?!\d)")
_NUM_ETUDIANT = re.compile(
    r"(?P<intro>\b(?:n(?:°|o|um(?:[ée]ro)?)\.?\s*(?:d['’]\s*)?[ée]tudiant|matricule|"
    r"identifiant\s+[ée]tudiant|student\s+(?:id|number|no\.?))\s*[:#]?\s*)"
    r"(?P<num>[A-Za-z]{0,3}\d{4,12})\b",
    re.IGNORECASE,
)


def anonymiser(texte: str, langue: str = "fr", noms_connus: list[str] | None = None) -> tuple[str, dict]:
    """Retourne le texte anonymisé et un rapport {type: nombre de remplacements}."""
    rapport = dict.fromkeys(TYPES, 0)
    if not texte:
        return texte, rapport

    texte, rapport["EMAIL"] = _EMAIL.subn("[EMAIL]", texte)
    texte, rapport["TEL"] = _TEL.subn("[TEL]", texte)
    texte, rapport["NUM_ETUDIANT"] = _NUM_ETUDIANT.subn(r"\g<intro>[NUM_ETUDIANT]", texte)
    texte, n = _remplacer_noms_connus(texte, noms_connus or [])
    rapport["NOM"] += n
    texte, n = _remplacer_noms_ner(texte, langue)
    rapport["NOM"] += n
    return texte, rapport


# ─── Noms connus ───────────────────────────────────────────────────────────────
def _sans_accents(texte: str) -> str:
    """Minuscules sans accents, caractère par caractère : les positions restent alignées."""
    # [0] après NFD : la lettre de base sans ses accents (et « İ ».lower() = 2 caractères)
    return "".join(unicodedata.normalize("NFD", c.lower())[0] for c in texte)


def _variantes(noms: list[str]) -> list[str]:
    """Nom complet, puis chaque partie (« Jean-Pierre Dupont » -> Jean-Pierre, Jean, Pierre, Dupont)."""
    vues = set()
    for nom in noms:
        nom = " ".join(nom.split())
        parties = [nom] + nom.split(" ")
        parties += [p for partie in nom.split(" ") if "-" in partie for p in partie.split("-")]
        for p in parties:
            p = _sans_accents(p.strip(" -'’"))
            if len(p) >= LONGUEUR_MIN_PARTIE_NOM:
                vues.add(p)
    return sorted(vues, key=len, reverse=True)     # le plus long d'abord : « Jean-Pierre » avant « Jean »


def _remplacer_noms_connus(texte: str, noms: list[str]) -> tuple[str, int]:
    variantes = _variantes(noms)
    if not variantes:
        return texte, 0
    motif = re.compile(r"(?<!\w)(?:" + "|".join(re.escape(v) for v in variantes) + r")(?!\w)")
    morceaux, fin, n = [], 0, 0
    for m in motif.finditer(_sans_accents(texte)):
        morceaux += [texte[fin:m.start()], "[NOM]"]
        fin, n = m.end(), n + 1
    return "".join(morceaux) + texte[fin:], n


# ─── Noms détectés par spaCy ───────────────────────────────────────────────────
@lru_cache(maxsize=None)
def _modele_spacy(langue: str):
    nom, _ = MODELES_SPACY.get(langue, (None, None))
    if not nom:
        return None
    try:
        import spacy
        return spacy.load(nom, disable=["parser", "lemmatizer"])
    except (ImportError, OSError) as e:
        log.warning("Anonymisation sans NER pour « %s » : modèle spaCy %s indisponible (%s)",
                    langue, nom, type(e).__name__)
        return None


def _remplacer_noms_ner(texte: str, langue: str) -> tuple[str, int]:
    nlp = _modele_spacy(langue)
    if nlp is None:
        return texte, 0
    etiquette = MODELES_SPACY[langue][1]
    # Les marqueurs déjà posés ([EMAIL], [NOM]…) ne sont jamais des personnes
    entites = [e for e in nlp(texte).ents if e.label_ == etiquette and not e.text.startswith("[")
               and not _nom_protege(e.text)]
    for e in sorted(entites, key=lambda e: e.start_char, reverse=True):
        texte = texte[:e.start_char] + "[NOM]" + texte[e.end_char:]
    return texte, len(entites)


def _nom_protege(entite: str) -> bool:
    """Vrai si chaque mot de l'entité est un nom de savant (« Riemann », « Gram-Schmidt »)."""
    mots = re.findall(r"\w+", _sans_accents(entite))
    return bool(mots) and all(m in NOMS_PROTEGES for m in mots)


# ─── Langue ────────────────────────────────────────────────────────────────────
_LANGUE_PY = Path(__file__).resolve().parents[1] / "evaluation" / "projet-ia" / "projet_ia" / "detection" / "langue.py"


@lru_cache(maxsize=1)
def _detecteur_langue():
    """
    Réutilise projet_ia/detection/langue.py (pôle Évaluation) en le chargeant par son
    chemin : importer projet_ia.detection chargerait PyTorch pour rien.
    """
    spec = importlib.util.spec_from_file_location("projet_ia_langue", _LANGUE_PY)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.detecter_langue


def detecter_langue(texte: str, defaut: str = "fr") -> str:
    """« fr » ou « en » ; `defaut` si le texte est trop court ou ambigu."""
    return _detecteur_langue()(texte) or defaut
