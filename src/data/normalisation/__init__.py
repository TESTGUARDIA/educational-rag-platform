"""Normaliseurs du pôle Données.

Appliquer `prepare(texte)` à tout texte, avant l'entraînement ET avant chaque prédiction :
- français (jeux 6 et 9) : `from src.data.normalisation.fr_text_normalize import prepare`
- anglais (jeu 8)         : `from src.data.normalisation.en_text_normalize import prepare`

Ne pas modifier ces fichiers sans reconstruire les jeux et réentraîner les modèles :
ils doivent rester identiques à ceux qui ont servi à construire les jeux.
"""
