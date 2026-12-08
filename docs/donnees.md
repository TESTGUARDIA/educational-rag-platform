# Jeux de données : état actuel

Mis à jour le 2 décembre 2026 par le pôle Données (Arsène Brégeon, Juliette Bros).
**Ce fichier fait foi** pour les chiffres des jeux de données : rapport, diapositives,
fiches algorithmes et scénarios de test doivent reprendre ces valeurs.

## Où sont les données

Les jeux de données ne sont **pas dans Git**. Ils sont gardés par le pôle Données, hors
dépôt, et transmis sur demande. Deux raisons :

- leur taille (jusqu'à 2 Go par jeu) ;
- la licence des mémoires DUMAS (autorisation HAL : usage de recherche autorisé,
  redistribution interdite) et le [registre RGPD](registre-rgpd.md) (traitement T6 pour les
  jeux publics, T3 pour les copies réelles : « jamais dans Git »).

Ne jamais ajouter au dépôt un fichier de textes (`.jsonl`, `.csv`, `.parquet`) issu des
jeux 7 et 9, ni une copie d'étudiant, même anonymisée.

## Jeux actuels

| Jeu | Langue | Lignes | Humain / IA | Usage |
|---|---|---|---|---|
| **9** · détection, écrits étudiants | français | 145 884 | 72 942 / 72 942 | **Jeu principal français** (DET-02, DET-04). Passages de mémoires DUMAS et résumés de thèses (2005-2021) contre des textes de 128 modèles d'IA issus de corpus publics (Compar:IA, Magpie-fr, Millesime, DetectRL-X). Aucun texte généré par nous. Usage interne seulement. |
| **8** · détection, écrits étudiants | anglais | 147 866 | 73 933 / 73 933 | **Jeu principal anglais.** Dissertations scolaires (grades 6-12) et universitaires, 22 générateurs. Deux fichiers à part : 28 851 réponses courtes notées (pour la correction, COR) et 3 600 textes mixtes humain/IA (MixSet, pour DET-07). |
| **6** · détection, général | français | 600 000 | 300 000 / 300 000 | Pré-entraînement ou test de robustesse (avis, web, Wikipédia, presse, livres, thèses). |
| **5** · détection, général | anglais | 1 356 182 | 678 091 / 678 091 | Jeu du premier modèle anglais, 47 générateurs. Les chiffres « 67 903 textes de test, 91,3 % détectés, 0,99 % de faux positifs » portent sur son découpage de test : du texte général, pas des copies. |
| **7** · humain seul | français | 160 070 | humain | Réservoir humain du jeu 9. Usage interne seulement. |

Toujours manquant : **≥ 300 copies réelles** d'étudiants, antérieures au 30/11/2022 et
anonymisées (objectif validé par le client le 17/11). Elles serviront de **jeu de test** des
faux positifs sur de vraies copies (DET-06), pas d'entraînement. En attente du tuteur.

## Règles communes aux jeux de détection

- Colonnes : `label` (`human` ou `ai`), `text`, `split`, `group_id`, `ai_model`, `source`,
  `domain`, `length_category`.
- **Utiliser la colonne `split` telle quelle.** Le découpage est fait par groupe
  (`group_id` : un même document source n'est jamais à la fois en entraînement et en test).
- **Passer chaque texte par `prepare()`** (`src/data/normalisation/fr_text_normalize.py`
  pour les jeux 6 et 9, `src/data/normalisation/en_text_normalize.py` pour le jeu 8) **avant l'entraînement et avant chaque prédiction**,
  y compris dans l'API. Sinon des détails de mise en forme (guillemets, espaces, markdown)
  trahissent l'étiquette et le score mesuré est faux.
- Textes humains antérieurs au lancement de ChatGPT (30/11/2022) : année ≤ 2021 quand la
  date est connue.
- Équilibre 1:1 humain/IA par domaine et par tranche de longueur.

## Jeux obsolètes : ne plus citer

| Jeu | Remplacé par | Pourquoi |
|---|---|---|
| 1 · détection anglais (94 896) | jeu 5 | 14 fois plus petit. Le journal annonçait 209 378 : c'était un premier passage sans filtres de qualité, écrasé sept minutes plus tard. |
| 3 · « réécritures » (100 002) | jeux 8 (MixSet) et 9 | Étiquettes MAGE inversées sur 48 884 lignes. Une fois corrigé, il est déséquilibré (environ 51 000, 33 000 et 15 500), pas en tiers. Sa classe « IA reformulée » est un texte d'IA paraphrasé par une autre IA, **pas** un texte d'IA retouché par un étudiant. |

## Ce que les jeux ne couvrent pas encore

- **Texte d'IA retouché à la main par un étudiant** (scénario de test 3). Aucun jeu ne le
  couvre : le jeu 3 ne le testait pas (voir ci-dessus). Le plus proche disponible est le
  fichier de 3 600 textes mixtes humain/IA du jeu 8 (MixSet). Le chiffre de 15 à 31 % de
  l'article ARB porte sur des textes **humains réécrits par une IA**, un autre cas : ne pas
  l'utiliser pour ce scénario. Pour l'audit, présenter ce cas comme une limite connue, avec un
  exemple fait à la main.
- **Copies réelles en français** : en attente (voir plus haut). Tant qu'elles manquent, le
  taux de faux positifs sur de vraies copies n'est pas mesuré.

Les normaliseurs sont dans `src/data/normalisation/`. Les scripts de construction des jeux
actuels (5, 6, 7, 8, 9) sont disponibles auprès du pôle Données.
