# Anonymisation des copies (ENF-02)

Module : [`src/data/anonymisation.py`](../src/data/anonymisation.py) · Tests :
[`tests/test_anonymisation.py`](../tests/test_anonymisation.py) · Mesure :
[`scripts/mesurer_anonymisation.py`](../scripts/mesurer_anonymisation.py)

## Où il s'applique

| Point d'entrée | Ce qui est stocké |
|---|---|
| `POST /soumissions` (copie rendue par un étudiant) | Uniquement le texte anonymisé, dans `ReponseEtudiant`. La détection IA et la correction travaillent sur ce texte. Aucune version brute n'est écrite sur disque ni dans les logs. |
| Construction du corpus français (J2-04) | Chaque texte est anonymisé avant filtrage et écriture. |

**Emplacement** : `src/data/`, car le module sert à la fois au backend web et au pôle
Données. Il ne dépend d'aucun modèle de l'évaluation, sauf spaCy, déjà installé par `Dockerfile.api`.

## Méthode

`anonymiser(texte, langue="fr", noms_connus=None)` renvoie `(texte_anonymisé, rapport)`.
Les remplacements se font dans cet ordre :

| Étape | Détection | Remplacé par |
|---|---|---|
| 1 | Adresses e-mail (expression régulière) | `[EMAIL]` |
| 2 | Numéros de téléphone français : `06 12 34 56 78`, `06.12…`, `+33 6…`, `0033 6…`. Dix chiffres collés (`0612345678`) seulement après « tél », « portable », « numéro »… : `x = 0612345678` reste intact | `[TEL]` |
| 3 | Numéros d'étudiant **annoncés** : « n° étudiant », « numéro d'étudiant (est) », « matricule », « student ID ». Lettres et chiffres mêlés, au moins 4 chiffres (`E21904512`, `2023A1234`, `12345678`) | `[NUM_ETUDIANT]` |
| 4 | Noms connus. Le nom complet est cherché sans tenir compte de la casse ni des accents. Chaque partie de 3 lettres ou plus (« Jean-Pierre Dubois » → Jean-Pierre, Jean, Pierre, Dubois) n'est masquée seule que si elle est écrite avec une majuscule, et jamais si c'est un mot courant (`MOTS_COURANTS` : « Petit », « Masse »…) ou un nom de savant (`NOMS_PROTEGES` : « Pascal »). Dans `/soumissions`, la liste contient l'auteur de la copie et les étudiants qui ont rendu le même devoir. | `[NOM]` |
| 5 | Noms de personnes détectés par spaCy : entités `PER` de `fr_core_news_md`, `PERSON` de `en_core_web_sm`, qui commencent par une majuscule (« cogito » était pris pour une personne) | `[NOM]` |

La langue est détectée par `projet_ia/detection/langue.py` (pôle Évaluation), chargé par
son chemin pour éviter d'importer PyTorch.

Le **rapport** ne contient que des nombres (`{"NOM": 2, "EMAIL": 1, "TEL": 0, "NUM_ETUDIANT": 0}`) :
il peut être journalisé. Les valeurs remplacées ne sont jamais conservées.

## Limites connues

- **NER imparfaite** : spaCy rate des noms rares, étrangers ou écrits en minuscules.
  C'est pour cela que l'étape 4 (liste de la classe) existe et doit être alimentée.
- **Faux positifs de la NER** : spaCy prend « Pythagore », « Riemann » ou « Newton » pour des
  personnes (vérifié). Masqués, ils fausseraient la correction automatique. La NER ne remplace
  donc pas les noms de la liste `NOMS_PROTEGES` (environ 120 savants cités dans les cours).
  Un élève qui porte l'un de ces noms est masqué quand son nom complet est écrit ; « la loi de
  Pascal » seul reste lisible. Les autres noms propres d'un cours (lieux, œuvres, savants absents de la liste)
  peuvent encore être masqués : la liste est à compléter par les pôles, et l'effet sur la
  correction est à mesurer sur les vraies copies.
- **Numéros d'étudiant** : seuls les numéros précédés d'un mot-clé sont reconnus. Un numéro
  écrit seul n'est pas masqué, pour ne pas toucher aux nombres des copies de maths. Le format
  réel des numéros d'étudiant est à confirmer.
- **Hors Docker sans spaCy**, l'étape 5 est sautée avec un avertissement. La CI n'installe pas
  spaCy : les tests de NER y sont sautés, ceux des étapes 1 à 4 tournent.
- **Liste de la classe** : il n'existe pas encore de table d'inscription aux devoirs. La liste
  contient donc l'auteur et les étudiants qui ont déjà rendu le devoir ; les premiers à rendre
  sont moins bien protégés contre la mention d'un camarade (la NER prend alors le relais).
  Ne pas y mettre tous les comptes de la plateforme : plus la liste est longue, plus des mots
  ordinaires risquent d'être masqués (relecture de la PR #23).
- **Partie de nom en minuscules** (« lucas ») : non masquée par l'étape 4, pour ne pas toucher
  aux mots ordinaires ; seule la NER peut la rattraper.
- Adresses postales, dates de naissance et noms d'établissement ne sont pas traités.

## Mesure (preuve pour ENF-02)

Le critère ING-06 (« rappel ≥ 95 % sur 200 copies ») a été retiré du CDC v2. La mesure reste
la preuve d'ENF-02 :

```bash
python scripts/mesurer_anonymisation.py <dossier de copies annotées, hors dépôt> --seuil 0.95
```

Format d'annotation et exemple inventé : `tests/donnees/anonymisation_exemple/`.
Le script n'affiche jamais les valeurs, seulement des nombres et des noms de fichiers.
