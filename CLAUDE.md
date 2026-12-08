# Contexte pour les assistants IA : partie Données

Section tenue par le pôle Données (Arsène Brégeon, Juliette Bros). Les autres pôles peuvent
ajouter leur propre section dans ce fichier.

- **Pour tout chiffre sur les jeux de données** (tailles, sources, modèles d'IA, découpages,
  résultats), lire `docs/donnees.md`, qui fait foi. Ne pas reprendre les chiffres des anciens
  journaux, des fiches ou des diapositives sans les comparer à ce fichier.
- **Jeux actuels** : 9 (français, écrits étudiants), 8 (anglais, écrits étudiants), 5 (anglais,
  général), 6 (français, général). **Les jeux 1 et 3 sont obsolètes** : ne plus les citer.
- **Aucun jeu de données ni aucune copie d'étudiant dans Git**, même anonymisée : le dépôt est
  public, la licence DUMAS interdit la redistribution des jeux 7 et 9, et le registre RGPD
  (`docs/registre-rgpd.md` : traitement T6 pour les jeux publics, T3 pour les copies) l'exclut.
- **Chaque texte passe par `prepare()`** (`src/data/normalisation/`, français ou anglais) avant l'entraînement
  et avant chaque prédiction. Utiliser la colonne `split` telle quelle (découpage par groupe).
- **Le texte d'IA retouché par un étudiant n'est couvert par aucun jeu** : voir la section
  « Ce que les jeux ne couvrent pas encore » de `docs/donnees.md`.
