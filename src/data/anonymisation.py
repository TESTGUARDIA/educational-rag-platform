"""
Anonymisation des copies avant stockage (ENF-02).

    from src.data.anonymisation import anonymiser
    texte, rapport = anonymiser("Je suis Lucas Moreau, lucas@exemple.fr", noms_connus=["Lucas Moreau"])
    # texte   = "Je suis [NOM], [EMAIL]"
    # rapport = {"NOM": 1, "EMAIL": 1, "TEL": 0, "NUM_ETUDIANT": 0}

Remplacements, dans cet ordre :
  1. adresses e-mail            -> [EMAIL]
  2. numéros de téléphone (FR)  -> [TEL]           (avec séparateurs ou indicatif ; dix
                                   chiffres collés seulement après « tél », « portable »…)
  3. numéros d'étudiant         -> [NUM_ETUDIANT]  (seulement s'ils sont annoncés :
                                   « n° étudiant », « matricule »… ; un nombre seul n'est
                                   jamais remplacé, les copies de maths en sont pleines)
  4. noms connus (liste de la classe) -> [NOM]
       - nom complet : insensible à la casse et aux accents ;
       - partie seule (« Moreau ») : seulement écrite avec une majuscule, et jamais si
         c'est un mot courant (« Petit », « Masse ») ou un nom de savant (« Pascal »)
  5. noms de personnes détectés par spaCy (PER en français, PERSON en anglais) -> [NOM]
     (seulement les entités qui commencent par une majuscule)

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
tchebychev thales turing wallis watt weierstrass young zorn snell collatz
""".split())

# Mots courants qui sont aussi des noms de famille : une partie de nom seule ne les masque
# pas (« Un petit angle », « Petit à petit »). Le nom complet reste masqué.
MOTS_COURANTS = frozenset("""
petit petite grand grande blanc blanche noir noire rouge vert verte brun brune roux rousse
fort forte gros grosse long longue court courte bon bonne beau belle masse force point
droit droite carre cote angle base aire rayon centre loi page rose lion loup roi
fontaine riviere roche bois mur porte marchand boucher boulanger berger meunier moulin vigne
""".split())
MODELES_SPACY = {"fr": ("fr_core_news_md", "PER"), "en": ("en_core_web_sm", "PERSON")}
LONGUEUR_MIN_PARTIE_NOM = 3     # « Le », « Da » : trop courts pour être cherchés seuls

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
# 06 12 34 56 78 · 06.12.34.56.78 · 0612345678 · +33 6 12 34 56 78 · 0033 6 12 34 56 78
_TEL = re.compile(
    # indicatif +33 / 0033 (séparateurs facultatifs) ou 0 suivi de groupes séparés
    r"(?<![\w+])(?:(?:\+|00)33\s?(?:\(0\)\s?)?[1-9](?:[\s.-]?\d{2}){4}"
    r"|0[1-9](?:[\s.-]\d{2}){4})(?!\d)"
)
# Dix chiffres collés (« 0612345678 ») : seulement annoncés, sinon « x = 0612345678 »
# dans une copie de maths deviendrait [TEL]
_TEL_COLLE = re.compile(
    r"(?P<intro>\b(?:t[ée]l(?:[ée]phone)?|portable|mobile|phone|joindre|appel(?:er|ez)|"
    r"num[ée]ro)\b[^\d\n]{0,15})(?P<num>0[1-9]\d{8})(?!\d)",
    re.IGNORECASE,
)
_NUM_ETUDIANT = re.compile(
    r"(?P<intro>\b(?:n(?:°|o|um(?:[ée]ro)?)\.?\s*(?:d['’]\s*)?[ée]tudiant|matricule|"
    r"identifiant\s+[ée]tudiant|student\s+(?:id|number|no\.?))\s*(?:(?:est|is)\s+)?[:#]?\s*)"
    # lettres et chiffres mêlés (« E21904512 », « 2023A1234 »), au moins 4 chiffres
    r"(?P<num>(?=(?:[A-Za-z]*\d){4})[A-Za-z0-9]{4,15})\b",
    re.IGNORECASE,
)


def anonymiser(texte: str, langue: str = "fr", noms_connus: list[str] | None = None) -> tuple[str, dict]:
    """Retourne le texte anonymisé et un rapport {type: nombre de remplacements}."""
    rapport = dict.fromkeys(TYPES, 0)
    if not texte:
        return texte, rapport

    texte, rapport["EMAIL"] = _EMAIL.subn("[EMAIL]", texte)
    texte, rapport["TEL"] = _TEL.subn("[TEL]", texte)
    texte, n = _TEL_COLLE.subn(r"\g<intro>[TEL]", texte)
    rapport["TEL"] += n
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


def _variantes(noms: list[str]) -> tuple[list[str], list[str]]:
    """
    (noms complets, parties seules), sans accents ni casse, du plus long au plus court.
    « Jean-Pierre Dupont » -> complets : jean-pierre dupont ; parties : jean-pierre, jean,
    pierre, dupont. Les parties trop courtes, courantes ou protégées sont écartées.
    """
    complets, parties = set(), set()
    for nom in noms:
        nom = " ".join(nom.split())
        if not nom:
            continue
        if " " in nom:
            complets.add(_sans_accents(nom))
        morceaux = nom.split(" ")
        morceaux += [p for m in nom.split(" ") if "-" in m for p in m.split("-")]
        for p in morceaux:
            p = _sans_accents(p.strip(" -'’"))
            if len(p) >= LONGUEUR_MIN_PARTIE_NOM and p not in MOTS_COURANTS and p not in NOMS_PROTEGES:
                parties.add(p)
    par_longueur = lambda e: sorted(e, key=len, reverse=True)   # « Jean-Pierre » avant « Jean »
    return par_longueur(complets), par_longueur(parties - complets)


def _remplacer_noms_connus(texte: str, noms: list[str]) -> tuple[str, int]:
    complets, parties = _variantes(noms)
    if not complets and not parties:
        return texte, 0
    alternatives = [re.escape(v) for v in complets + parties]
    motif = re.compile(r"(?<!\w)(?:" + "|".join(alternatives) + r")(?!\w)")
    complets = set(complets)
    morceaux, fin, n = [], 0, 0
    for m in motif.finditer(_sans_accents(texte)):
        # une partie seule n'est masquée que si elle est écrite avec une majuscule
        if m.group() not in complets and not texte[m.start()].isupper():
            continue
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


def ner_disponible(langue: str = "fr") -> bool:
    """Vrai si le modèle spaCy de la langue est chargé (l'étape 5 sera appliquée)."""
    return _modele_spacy(langue) is not None


def _remplacer_noms_ner(texte: str, langue: str) -> tuple[str, int]:
    nlp = _modele_spacy(langue)
    if nlp is None:
        return texte, 0
    etiquette = MODELES_SPACY[langue][1]
    # Les marqueurs déjà posés ([EMAIL], [NOM]…) ne sont jamais des personnes, ni un mot
    # en minuscules (spaCy prend « cogito » pour une personne)
    entites = [e for e in nlp(texte).ents if e.label_ == etiquette and e.text[:1].isupper()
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
