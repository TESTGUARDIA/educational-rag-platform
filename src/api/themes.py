"""
GEN-06 : thèmes du cours, détectés par BERTopic, pour répartir les questions.

Critère d'acceptation (CDC v2) : « chaque thème détecté reçoit au moins une question ».

Démarche :
1. Le cours est découpé en paragraphes (les titres restent collés à leur paragraphe).
2. Chaque paragraphe est plongé par un modèle de phrases multilingue exécuté localement
   (sentence-transformers, ENF-01).
3. BERTopic regroupe les paragraphes en thèmes et décrit chaque thème par ses mots les
   plus caractéristiques (c-TF-IDF calculé sur les lemmes d'ING-05).
   Un cours n'a que quelques dizaines de paragraphes : UMAP et HDBSCAN, réglés pour des
   milliers de documents, y sont instables. On garde donc BERTopic, mais sans réduction
   de dimension et avec un k-moyennes (nombre de thèmes : voir nombre_de_themes ; au plus
   un thème par question demandée, sinon le critère est impossible à tenir).
   Les annexes (notes, bibliographie, liens) ne sont pas analysées.
4. Chaque section du cours reçoit la part de chaque thème qu'elle contient : c'est ce
   qui sert à placer les questions (voir rag.repartir_par_themes).

Sans BERTopic ou sans modèle de phrases (serveur hors ligne au premier lancement…),
detecter_themes renvoie None et la génération répartit les questions comme avant.
"""
from __future__ import annotations

import logging
import math
import os
import re
from collections import Counter
from dataclasses import dataclass, field
from functools import lru_cache

from .nlp import _MOTS_OUTILS, analyser

logger = logging.getLogger(__name__)

# Modèle de phrases multilingue (fr/en), licence Apache 2.0, ≈ 470 Mo, téléchargé dans
# HF_HOME au premier usage comme les modèles du pôle Évaluation.
MODELE_PHRASES = os.getenv("THEMES_MODELE", "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2")
THEMES_MAX = int(os.getenv("THEMES_MAX", "8"))
PARAGRAPHES_MIN = 6          # en dessous, pas assez de matière pour parler de thèmes
PARAGRAPHES_PAR_THEME = 3    # un thème regroupe au moins 3 paragraphes en moyenne
LONGUEUR_MIN = 80            # un paragraphe plus court est rattaché au suivant
MOTS_PAR_THEME = 6


@dataclass
class Theme:
    id: int
    mots: list[str]                                          # mots caractéristiques (lemmes)
    poids: float                                             # part du cours, en caractères
    sections: dict[int, float] = field(default_factory=dict) # section → part du thème qu'elle contient

    def libelle(self) -> str:
        return ", ".join(self.mots[:4])


@dataclass
class Paragraphe:
    section: int
    texte: str
    theme: int = -1


# Parties qui ne sont pas du cours : on n'y pose pas de question
_TITRE_ANNEXE = re.compile(
    r"^(#+)\s*(notes?( et références)?|références|bibliographie|liens externes|voir aussi|"
    r"annexes?|sources|references|bibliography|external links|see also|further reading)\s*$", re.I)
_TITRE = re.compile(r"^(#+)\s")
# Marques d'une référence bibliographique dans un paragraphe
_REFERENCE = re.compile(r"\bISBN\b|\bISSN\b|\bOCLC\b|\bdoi\b|doi\.org|\bvol\.|\bpp?\.\s*\d|\bet al\.", re.I)


def _est_reference(texte: str) -> bool:
    marques = len(_REFERENCE.findall(texte))
    return marques >= 2 or (marques == 1 and len(texte) < 300)


def paragraphes(sections: list) -> list[Paragraphe]:
    """Paragraphes du cours, avec la section d'où ils viennent. Un titre ou un bloc trop
    court est rattaché au bloc suivant de la même section ; « (suite) » est ignoré.
    Les annexes (notes, bibliographie, liens) et les références isolées sont écartées."""
    resultat = []
    niveau_annexe = None            # niveau du titre d'annexe en cours, None hors annexe
    for i, s in enumerate(sections):
        en_attente = ""
        for bloc in (b.strip() for b in s.page_content.split("\n\n")):
            if not bloc or bloc.endswith("(suite)"):
                continue
            titre = _TITRE.match(bloc)
            if titre:
                niveau = len(titre.group(1))
                annexe = _TITRE_ANNEXE.match(bloc.split("\n", 1)[0])
                if annexe:
                    niveau_annexe = niveau
                elif niveau_annexe is not None and niveau <= niveau_annexe:
                    niveau_annexe = None
            if niveau_annexe is not None or _est_reference(bloc):
                continue
            bloc = (en_attente + "\n" + bloc).strip() if en_attente else bloc
            if len(bloc) < LONGUEUR_MIN or (bloc.startswith("#") and "\n" not in bloc):
                en_attente = bloc
                continue
            resultat.append(Paragraphe(i, bloc))
            en_attente = ""
        if en_attente:
            if resultat and resultat[-1].section == i:
                resultat[-1].texte += "\n" + en_attente
            else:
                resultat.append(Paragraphe(i, en_attente))
    return resultat


@lru_cache(maxsize=1)
def _modele_phrases():
    try:
        from sentence_transformers import SentenceTransformer
        return SentenceTransformer(MODELE_PHRASES, device="cpu")
    except Exception as e:      # paquet absent, modèle non téléchargé et pas d'Internet…
        logger.warning("[THEMES] modèle de phrases indisponible (%s) : répartition sans thèmes", e)
        return None


def plonger(textes: list[str]):
    """Vecteurs normalisés des textes, ou None si le modèle de phrases est indisponible."""
    modele = _modele_phrases()
    if modele is None:
        return None
    return modele.encode(textes, normalize_embeddings=True, show_progress_bar=False)


def nombre_de_themes(vecteurs, k_max: int) -> int:
    """
    Nombre de thèmes entre 2 et k_max : celui qui maximise le score de silhouette, mais
    au moins √(paragraphes / 10).

    Mesuré sur 5 cours de test (maths, physique, histoire, SVT) : la silhouette reste
    entre 0,07 et 0,20 pour tout nombre de thèmes, car les paragraphes d'un même cours
    ne forment pas de groupes bien séparés. Elle choisit alors toujours 2 thèmes, trop
    peu pour répartir 5 à 20 questions ; le plancher donne 3 à 5 thèmes sur ces cours.
    Quand les groupes sont nets, la silhouette l'emporte.
    """
    from sklearn.cluster import KMeans
    from sklearn.metrics import silhouette_score
    plancher = min(k_max, max(2, round(math.sqrt(len(vecteurs) / 10))))
    meilleur, score_max = 2, -1.0
    for k in range(2, k_max + 1):
        etiquettes = KMeans(n_clusters=k, random_state=0, n_init=10).fit_predict(vecteurs)
        if len(set(etiquettes)) < 2:
            continue
        score = silhouette_score(vecteurs, etiquettes, metric="cosine")
        if score > score_max:
            meilleur, score_max = k, score
    return max(meilleur, plancher)


# Mots qui ne décrivent pas un thème : mots-outils des deux langues (un cours français
# cite souvent de l'anglais), et adverbes ou verbes passe-partout
_MOTS_VIDES = _MOTS_OUTILS["fr"] | _MOTS_OUTILS["en"] | set(
    "plus moins très aussi ainsi alors comme tout tous toute toutes autre autres même "
    "également cela ceci celui celle exister permettre donner voir dire".split())


def mots_du_theme(texte: str, langue: str | None = None) -> list[str]:
    """Lemmes porteurs de sens d'un texte, pour décrire les thèmes (c-TF-IDF).
    La longueur est celle du mot écrit : spaCy lemmatise la variable « g » en « gramme »."""
    return [j.lemme for j in analyser(texte, langue)
            if not j.mot_outil and len(j.texte) > 2 and j.lemme.isalpha() and j.lemme not in _MOTS_VIDES]


def _mots_frequents(textes: list[str], langue: str | None) -> list[str]:
    compte = Counter(m for t in textes for m in mots_du_theme(t, langue))
    return [m for m, _ in compte.most_common(MOTS_PAR_THEME)]


def detecter_themes(sections: list, langue: str | None = None, nb_max: int = THEMES_MAX,
                    plongeur=None) -> tuple[list[Theme], list[Paragraphe]] | None:
    """
    Thèmes du cours (au plus nb_max) et paragraphes étiquetés, ou None si l'analyse est
    impossible (cours trop court, BERTopic ou modèle de phrases indisponible).
    """
    paras = paragraphes(sections)
    if len(paras) < PARAGRAPHES_MIN or nb_max < 1:
        return None
    try:
        from bertopic import BERTopic
        from bertopic.dimensionality import BaseDimensionalityReduction
        from sklearn.cluster import KMeans
        from sklearn.feature_extraction.text import CountVectorizer
    except ImportError as e:
        logger.warning("[THEMES] BERTopic indisponible (%s) : répartition sans thèmes", e)
        return None
    textes = [p.texte for p in paras]
    vecteurs = (plongeur or plonger)(textes)
    if vecteurs is None:
        return None

    k_max = min(nb_max, THEMES_MAX, len(paras) // PARAGRAPHES_PAR_THEME)
    if k_max < 2:
        k, etiquettes, mots = 1, [0] * len(paras), {0: _mots_frequents(textes, langue)}
    else:
        k = nombre_de_themes(vecteurs, k_max)
        modele = BERTopic(
            umap_model=BaseDimensionalityReduction(),
            hdbscan_model=KMeans(n_clusters=k, random_state=0, n_init=10),
            # c-TF-IDF sur les lemmes (ING-05) : « dérivées » et « dérivée » comptent ensemble
            vectorizer_model=CountVectorizer(analyzer=lambda t: mots_du_theme(t, langue)),
            # « english » (défaut) efface accents et apostrophes avant le comptage :
            # « dérivée » y devient « drive », « l'intégrale » « lintgrale »
            language="multilingual",
            top_n_words=MOTS_PAR_THEME, calculate_probabilities=False, verbose=False)
        etiquettes, _ = modele.fit_transform(textes, embeddings=vecteurs)
        mots = {t: [m for m, _ in (modele.get_topic(t) or [])] for t in set(etiquettes)}

    total = sum(len(p.texte) for p in paras)
    themes: dict[int, Theme] = {}
    for p, t in zip(paras, etiquettes):
        p.theme = int(t)
        th = themes.setdefault(p.theme, Theme(p.theme, mots.get(t, []), 0.0))
        th.poids += len(p.texte) / total
        th.sections[p.section] = th.sections.get(p.section, 0.0) + len(p.texte)
    # Thèmes numérotés du plus gros au plus petit, sections en part du thème
    ordre = sorted(themes.values(), key=lambda th: -th.poids)
    renumerote = {th.id: i for i, th in enumerate(ordre)}
    for p in paras:
        p.theme = renumerote[p.theme]
    for i, th in enumerate(ordre):
        th.id = i
        somme = sum(th.sections.values())
        th.sections = {s: v / somme for s, v in sorted(th.sections.items())}
        th.poids = round(th.poids, 3)
    logger.info("[THEMES] %d thèmes : %s", len(ordre), " | ".join(th.libelle() for th in ordre))
    return ordre, paras


_MOT = re.compile(r"\w+")


def theme_de_la_source(source: str, section: int, paras: list[Paragraphe]) -> int | None:
    """Thème du paragraphe de `section` qui partage le plus de mots avec la citation."""
    mots_source = set(_MOT.findall((source or "").lower()))
    candidats = [p for p in paras if p.section == section]
    if not mots_source or not candidats:
        return None
    meilleur = max(candidats, key=lambda p: len(mots_source & set(_MOT.findall(p.texte.lower()))))
    return meilleur.theme
