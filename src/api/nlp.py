"""
ING-05 : pipeline NLP des cours : détection de la langue, tokenisation, lemmatisation.

- `detecter_langue` : comptage de mots-outils français et anglais, plus les lettres
  accentuées. Sans modèle, instantané, et assez sûr pour router un cours (critère du
  CDC : ≥ 98 % de textes fr/en bien classés, mesuré par scripts/mesurer_langue.py).
- `analyser` : jetons, lemmes et catégories grammaticales avec spaCy (`fr_core_news_md`,
  `en_core_web_sm`, déjà installés dans l'image Docker pour le pôle Évaluation). Sans
  spaCy, un découpage simple prend le relais (lemme = mot en minuscules) : la génération
  ne s'arrête jamais faute de modèle.
"""

import logging
import re
from dataclasses import dataclass
from functools import lru_cache

logger = logging.getLogger(__name__)

LANGUES = ("fr", "en")
MODELES_SPACY = {"fr": ("fr_core_news_md", "fr_core_news_sm"), "en": ("en_core_web_sm", "en_core_web_md")}

# Mots-outils propres à chaque langue. Les mots ambigus entre les deux (« a », « on »,
# « or », « as », « plus », « son »…) sont exclus : ils ne départagent rien.
_MOTS_OUTILS = {
    "fr": set("""le la les l un une des du de d au aux ce cet cette ces ces mon ma mes ton ta tes sa ses
        notre nos votre vos leur leurs et ou mais donc car ni que qu qui quoi dont où est sont
        était étaient être été avoir ont avait sera seront fait faire peut peuvent doit
        dans pour par sur sous avec sans entre vers chez depuis pendant selon après avant
        il elle ils elles nous vous je j tu me m te t se s y lui eux ne n pas plus moins très
        aussi alors ainsi comme si quand lorsque puis cela ceci ça c celui celle ceux tout tous
        toute toutes même autre autres chaque quel quelle quels quelles est-ce lequel laquelle
        on""".split()) - {"on", "s", "t", "m", "me"},
    "en": set("""the a an this that these those my your his her its our their and or but so nor
        if then than because while when where which who whom whose what why how is are was
        were be been being am has have had do does did will would shall should can could may
        might must of to in into on onto at by for with without from about over under between
        through during before after above below up down out off again further once here there
        all any both each few more most other some such no not only own same too very it they
        them we us you he she him i me itself themselves also just""".split())
          - {"a", "an", "on", "or", "as", "i", "me", "plus", "son"},
}
_LETTRES_FR = set("éèêëàâçùûôîïœ")
_MOT = re.compile(r"[a-zA-ZÀ-ÖØ-öø-ÿœŒ]+")
_SANS_LANGUE = re.compile(r"https?://\S+|www\.\S+|\bdoi:?\s*10\.\S+|\b10\.\d{4,}/\S+", re.I)   # URL, DOI


def scores_langue(texte: str) -> dict[str, float]:
    """Nombre de mots-outils de chaque langue ; une lettre accentuée française compte pour 0,5."""
    texte = _SANS_LANGUE.sub(" ", texte or "")
    mots = [m.lower() for m in _MOT.findall(texte)]
    scores = {l: float(sum(m in _MOTS_OUTILS[l] for m in mots)) for l in LANGUES}
    scores["fr"] += 0.5 * sum(c in _LETTRES_FR for c in (texte or "").lower())
    return scores


def detecter_langue(texte: str, defaut: str | None = None) -> str | None:
    """« fr » ou « en » ; `defaut` si le texte ne départage pas les deux (trop court, formules seules)."""
    scores = scores_langue(texte)
    if scores["fr"] == scores["en"]:
        return defaut
    return max(scores, key=scores.get)


# ── Tokenisation et lemmatisation ─────────────────────────────────────────────
@dataclass(frozen=True)
class Jeton:
    texte: str
    lemme: str
    categorie: str          # catégorie grammaticale universelle (NOUN, VERB…), « X » sans spaCy
    mot_outil: bool


@lru_cache(maxsize=None)
def _modele_spacy(langue: str):
    """Le modèle spaCy de la langue, chargé une fois ; None si spaCy ou le modèle manque."""
    try:
        import spacy
    except ImportError:
        logger.warning("[ING-05] spaCy absent : tokenisation simple, sans lemmes")
        return None
    for nom in MODELES_SPACY.get(langue, ()):
        try:
            return spacy.load(nom, disable=["ner", "parser"])
        except OSError:
            continue
    logger.warning("[ING-05] aucun modèle spaCy pour « %s » : tokenisation simple", langue)
    return None


def analyser(texte: str, langue: str | None = None) -> list[Jeton]:
    """Jetons du texte (ponctuation et espaces exclus), avec lemme et catégorie."""
    langue = langue if langue in LANGUES else detecter_langue(texte, defaut="fr")
    modele = _modele_spacy(langue)
    if modele is None:
        return [Jeton(m, m.lower(), "X", m.lower() in _MOTS_OUTILS[langue])
                for m in re.findall(r"\w+", texte or "")]
    return [Jeton(t.text, t.lemma_.lower() or t.text.lower(), t.pos_, t.is_stop)
            for t in modele(texte or "") if not (t.is_punct or t.is_space)]


def lemmes(texte: str, langue: str | None = None, sans_mots_outils: bool = True) -> list[str]:
    """Lemmes du texte, pour comparer des questions ou repérer des thèmes (« dérivées » → « dérivée »)."""
    return [j.lemme for j in analyser(texte, langue) if not (sans_mots_outils and j.mot_outil)]
