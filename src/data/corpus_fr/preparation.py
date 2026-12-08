"""
Préparation d'un texte français pour la détection (DET-02, DET-04).

    from src.data.corpus_fr.preparation import preparer
    texte = preparer(texte_anonymise)      # None si le texte est inutilisable

À appliquer à l'IDENTIQUE à la construction du corpus, à l'entraînement et à l'inférence :
un détecteur entraîné sur des textes préparés n'a jamais vu ce que la préparation retire.

1. Marqueurs d'anonymisation retirés : [NOM], [EMAIL], [TEL], [NUM_ETUDIANT] n'apparaissent
   que dans les copies humaines ; laissés, ils trahiraient le label (relecture de la PR #24).
   Ils sont retirés avant la déduplication, pour que deux copies qui ne diffèrent que par le
   nom de l'élève soient reconnues comme doublons.
2. prepare() du pôle Données (src/data/normalisation/fr_text_normalize.py) : Markdown,
   guillemets, espaces avant « ; : ! ? », formules d'assistant (« N'hésitez pas… »), URL.
   Rejette le texte s'il contient du code ou du LaTeX, ou s'il fait moins de 30 mots ;
   le coupe à 500 mots. Ce fichier ne se modifie pas sans reconstruire les jeux.
"""

from __future__ import annotations

import re

from src.data.anonymisation import TYPES
from src.data.normalisation.fr_text_normalize import prepare

_MARQUEURS = re.compile(r"[ \t]*\[(?:" + "|".join(TYPES) + r")\]")


def neutraliser_marqueurs(texte: str) -> str:
    """Retire les marqueurs posés par l'anonymisation (« Copie de [NOM]. » -> « Copie de. »)."""
    return _MARQUEURS.sub("", texte)


def preparer(texte: str) -> str | None:
    return prepare(neutraliser_marqueurs(texte))
