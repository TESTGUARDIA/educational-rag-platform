# Fiche algorithme — Données (pôle Données)

> Rédigée pour l'audit blanc du 10/12, corrigée d'après la relecture du pôle Données
> (PR #27, 02/12/2026). **Les chiffres des jeux font foi dans `docs/donnees.md`** (PR #29) :
> en cas d'écart, c'est ce fichier qui a raison.

## 1. Rôle

Fournir les jeux de données d'entraînement et d'évaluation des modèles de détection IA, en
français et en anglais, et construire le corpus de copies réelles qui sert de test des faux
positifs. Exigences : DET-02 (corpus français, J2), DET-04, DET-06, ENF-02 (anonymisation).

## 2. Entrée → méthode → sortie

```mermaid
flowchart LR
    S1[Corpus publics<br/>mémoires DUMAS, thèses,<br/>textes de 128 modèles] --> P[prepare&#40;&#41;<br/>normalisation]
    S2[Copies réelles<br/>avant le 30/11/2022] --> AN[Anonymisation] --> P
    P --> F[Filtres de qualité]
    F --> DD[Doublons et<br/>quasi-doublons]
    DD --> EQ[Équilibrage<br/>des classes]
    EQ --> SP[Découpage<br/>par groupe]
    SP --> O[Jeux hors dépôt<br/>+ build_log + fiche]
```

## 3. Jeux utilisés

| Jeu | Usage | Volume |
|---|---|---|
| 9 | Détection, français, écrits étudiants | 145 884 : 72 942 humains (mémoires DUMAS et résumés de thèses, 2005-2021), 72 942 IA (128 modèles) |
| 8 | Détection, anglais, écrits étudiants | 147 866 ; à part : 28 851 réponses courtes notées et 3 600 textes mixtes (MixSet) |
| 5 | Détection, anglais, général | 1 356 182, 47 générateurs, jeu du modèle anglais actuel |
| 6 | Détection, français, général | 600 000 |

Les jeux sont **hors dépôt**. Les textes humains datent d'avant le 30/11/2022, les découpages
sont faits **par groupe**, et chaque texte passe par `prepare()`
(`src/data/normalisation/fr_text_normalize.py` / `en_text_normalize.py`) avant l'entraînement
et avant chaque prédiction. Le jeu 9 est à **usage interne** : la licence DUMAS interdit la
redistribution. Il manque encore **au moins 300 copies réelles anonymisées**, qui serviront de
test des faux positifs (DET-06).

Les jeux 1 et 3 sont obsolètes et ne sont plus cités (raisons dans `docs/donnees.md`).

### Corpus de copies réelles (DET-02, outils en cours de relecture)

`src/data/corpus_fr/construire.py`, PR #24. Les étapes, dans l'ordre :
1. anonymisation (refus de tourner sans le modèle spaCy français) ;
2. langue française ;
3. longueur de 50 à 1 000 mots ;
4. préparation : marqueurs d'anonymisation retirés, puis `prepare()` ;
5. filtres de qualité du CDC §8 ;
6. date des textes humains avant le 30/11/2022 ;
7. doublons exacts et quasi-doublons (MinHash + Jaccard ≥ 0,8 sur des 3-grammes de mots) ;
8. équilibrage ;
9. découpage train / validation / test **par sujet**, label par label, avec un refus si une
   partie est vide ou déséquilibrée.

Le script produit `build_log.txt`, `stats.json` et `fiche_descriptive.md`.

## 4. Paramètres importants

| Paramètre | Valeur | Où |
|---|---|---|
| Filtres de qualité | ratio de mots uniques ≥ 0,25 ; répétition de phrase ≤ 3 ; dominance d'un mot < 0,40 | CDC §8, `construire.py` |
| Normalisation | `prepare()` : Markdown, guillemets, espaces avant « ; : ! ? », formules d'assistant ; 30 à 500 mots | `src/data/normalisation/` |
| Date limite des textes humains | 30/11/2022 (sortie de ChatGPT) | `construire.py` |
| Cible des copies réelles | ≥ 300, antérieures au 30/11/2022 (validé par le client le 17/11) | `construire.py` |
| Quasi-doublons | Jaccard ≥ 0,8 (réglable) | `construire.py` |
| Équilibre par partie | part de chaque classe à 50 % ± 10 points (réglable) | `construire.py` |

## 5. Résultats mesurés

Volumes : voir le tableau du § 3. Le modèle anglais actuel est entraîné sur le jeu 5 ; ses
résultats sont dans la fiche détection. Ils portent sur du texte général, pas sur des copies.

Le corpus de copies réelles n'est **pas encore construit** : les copies sont en attente du
tuteur.

## 6. Limites connues

- Les jeux sont **hors dépôt** et transmis sur demande par le pôle Données (taille, licence
  DUMAS, registre RGPD).
- **Jeu 9 à usage interne** : la licence DUMAS interdit sa redistribution.
- **Copies réelles manquantes** : tant qu'elles manquent, le taux de faux positifs sur de
  vraies copies (DET-06) n'est pas mesuré.
- **Texte d'IA retouché à la main par un étudiant** : aucun jeu ne le couvre. Le plus proche
  est le fichier MixSet du jeu 8 (3 600 textes mixtes).
- Les cours (`.pdf`, `.doc`) de `dataset4_course_qa/courses/` sont versionnés : leurs droits
  sont à vérifier (pôle Génération).

## 7. Questions à valider par le pôle

1. Les scripts de construction des jeux 5, 6, 7, 8 et 9 peuvent-ils être ajoutés au dépôt,
   sans les données ?
2. Date de réception prévue des copies réelles ?
