# Fiche algorithme — Données (pôle Données)

> Premier jet rédigé à partir des journaux de construction (`build_log.txt`, `stats.json`)
> présents dans `develop` (commit `ba54a3f`), pour l'audit blanc du 10/12.
> **À relire et corriger par le pôle Données.**

## 1. Rôle

Fournir les jeux de données d'entraînement et d'évaluation des modèles : détection IA
(datasets 1 et 3, corpus français), correction (dataset 2), questions de cours (dataset 4).
Exigences : DET-02 (corpus français, J2), GEN-07, ENF-02 (anonymisation), ENF-08.

## 2. Entrée → méthode → sortie

```mermaid
flowchart LR
    S1[Sources publiques<br/>HC3, RAID, MAGE, arXiv,<br/>Gutenberg] --> F[Filtres de qualité]
    S2[Copies réelles<br/>et textes FR] --> AN[Anonymisation] --> F
    F --> DD[Doublons et<br/>quasi-doublons]
    DD --> EQ[Équilibrage<br/>des classes]
    EQ --> SP[Découpage<br/>par groupe]
    SP --> O[Parquet / JSONL<br/>+ build_log + fiche]
```

## 3. Méthode pas à pas

### Dataset 1 — détection IA (`src/data/DatasetsClaude/dataset1_ai_detection/`)

D'après `build_log.txt` et `stats.json` :
1. Chargement de jeux Hugging Face. HC3, RAID et M4GT ont échoué au premier essai (journal),
   puis apparaissent dans les sources finales.
2. Textes humains ajoutés : résumés **arXiv** (15 thèmes, 2 967 textes) et passages du
   **Project Gutenberg** (environ 150 par œuvre, 2 920 textes).
3. Filtres de qualité : `unique_word_ratio ≥ 0.25`, `max_sentence_repeat ≤ 3`,
   `single_token_dominance < 0.40`.
4. Équilibrage humain / IA à parts égales.

### Dataset 3 — détection hybride (`dataset3_hybrid_detection/`)

1. Trois classes : `human`, `ai_full` (entièrement généré) et `ai_reformulated` (texte humain
   réécrit par une IA). Sources : MAGE, RAID (paraphrases), HC3, arXiv, Gutenberg.
2. **Filtre de Jaccard** sur `ai_reformulated` : similarité avec le texte humain d'origine
   comprise entre **0,10 et 0,80**. En dessous, ce n'est plus une reformulation ; au-dessus,
   c'est presque une copie.
3. Mêmes filtres de qualité, plus l'équilibrage à 33 334 textes par classe.

### Dataset 2 — couples question / réponse (`generate_dataset2.py`)

Génération locale de 10 000 couples avec **Ollama** (`gemma4`, `localhost`), par lots de 5,
sur 14 domaines, 3 niveaux de difficulté et 5 types de question. Les échecs sont journalisés
dans `errors_log.txt`.

### Corpus français (DET-02, outils en cours de relecture)

`src/data/corpus_fr/construire.py`, PR `feature/corpus-fr-outils`. Les étapes, dans l'ordre :
anonymisation, langue française, longueur, date des textes humains avant le 30/11/2022,
doublons exacts et quasi-doublons (MinHash + Jaccard ≥ 0,8 sur des 3-grammes de mots),
équilibrage, puis découpage train / validation / test **par sujet**, pour qu'un même sujet ne
soit jamais des deux côtés. Le script produit `build_log.txt` et `fiche_descriptive.md`.

## 4. Paramètres importants

| Paramètre | Valeur | Où |
|---|---|---|
| Filtres de qualité | ratio de mots uniques ≥ 0,25 ; répétition de phrase ≤ 3 ; dominance d'un token < 0,40 | `stats.json` des datasets 1 et 3 |
| Jaccard des reformulations (dataset 3) | 0,10 ≤ sim ≤ 0,80 | `dataset3/stats.json` |
| Cible du corpus français | ≥ 10 000 textes équilibrés, dont ≥ 300 copies réelles avant le 30/11/2022 (validé le 17/11) | `construire.py` |
| Quasi-doublons du corpus français | Jaccard ≥ 0,8 (réglable) | `construire.py` |

## 5. Résultats mesurés

| Dataset | Volume final | Répartition | Longueur moyenne |
|---|---|---|---|
| 1 | 94 896 textes | 47 448 humains / 47 448 IA ; sources hc3 46 585, raid 42 803, arxiv 2 793, gutenberg 2 715 | 187 mots |
| 3 | 100 002 textes | 33 334 par classe ; sources mage 48 884, raid 33 334, hc3 15 745, arxiv 1 029, gutenberg 1 010 | 180 mots |
| 2 | 10 000 visés | `errors_log.txt` : 1 171 lignes d'échec (lots épuisés après 7 essais) | — |
| Corpus français | **non construit** (données à collecter) | — | — |

Le modèle anglais de détection a été entraîné sur un `dataset5.parquet` de 1,22 M de textes
(RAID, MAGE, M4GT, HC3…), d'après le README du pôle Évaluation. **Il n'y a pas de journal de
construction pour ce dataset 5 dans le dépôt.**

## 6. Limites connues

- Les **scripts de construction des datasets 1 et 3 ne sont pas dans le dépôt** : seuls leurs
  journaux et statistiques y sont, et le traitement ne peut pas être refait.
- **Incohérence à expliquer** : le journal du dataset 1 annonce « 209 378 entries » à
  l'assemblage, alors que `stats.json` en compte 94 896 (filtres appliqués après ?).
- Aucun découpage par groupe n'est documenté pour les datasets 1 et 3.
- Le dossier s'appelle `DatasetsClaude` : il faut confirmer qu'aucune IA externe n'a servi à
  générer des données (voir `docs/revue-enf01.md`, § 4).
- Des cours (`.pdf`, `.doc`) sont versionnés dans `dataset4_course_qa/courses/` : leurs droits
  sont à vérifier.

## 7. Questions à valider par le pôle

1. Où sont les scripts des datasets 1, 3 et 5 ? Peut-on les ajouter au dépôt ?
2. Pourquoi l'écart entre 209 378 et 94 896 textes dans le dataset 1 ?
3. Les textes IA ont-ils été générés uniquement avec des modèles locaux ?
4. Quelles sources pour le corpus français, et quelles licences ?
5. Quel est le statut de diffusion des cours du dataset 4 ?
