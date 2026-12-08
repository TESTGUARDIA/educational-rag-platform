# Fiche algorithme — Détection de l'usage d'une IA (pôle Évaluation)

> Premier jet rédigé à partir du code et du rapport d'entraînement de `develop` (commit
> `ba54a3f`), pour l'audit blanc du 10/12. **À relire et corriger par le pôle Évaluation.**

## 1. Rôle

Estimer, pour chaque copie, la probabilité qu'elle ait été écrite par une IA, et signaler les
phrases suspectes. Le résultat est une **alerte pour l'enseignant**, jamais une sanction
automatique.
Exigences : DET-01 à DET-08 (DET-05 branchée en J1, DET-04 modèle français en J3).

## 2. Entrée → méthode → sortie

```mermaid
flowchart TD
    A[Réponses de la copie] --> L{Langue ?}
    L -- inconnue ou sans modèle --> NA[statut non_analysé]
    L -- en --> P[Découpage en phrases<br/>≤ 30 par paragraphe]
    P --> E[Encodeur RoBERTa<br/>1 embedding par phrase]
    P --> G[Perplexité GPT-2<br/>jamais entraîné]
    P --> S[Style, grammaire,<br/>cohérence]
    E & G & S --> M1[MLP paragraphe]
    E & G & S --> M2[MLP phrase]
    E & G & S --> M3[MLP interphrases]
    M1 & M2 & M3 --> F[Fusion : somme pondérée<br/>de log-odds]
    F --> D{p ≥ seuil 0,798 ?}
    D --> R[score, seuil,<br/>phrases suspectes]
```

## 3. Méthode pas à pas

Code : `projet_ia/detection/`. Prédiction : `prediction.py`, `predire_textes`.
Appel : `services.detecter_ia`, en tâche de fond après `POST /soumissions`, ou à la demande
avec `POST /soumissions/{id}/analyser-ia`.

1. **Langue** (`langue.py`) : comptage de mots-outils français et anglais. Si la langue n'est
   pas identifiée, ou s'il n'y a pas de modèle pour elle (le français pour l'instant), le
   statut est `non_analysé`.
2. **Découpage** en phrases, au plus 30 par paragraphe (`MAX_PHRASES`).
3. **Caractéristiques** :
   - **embeddings** de chaque phrase par l'encodeur de la langue (`roberta-base` en anglais),
     calculés une seule fois (`cache.py`) ;
   - **perplexité** (`perplexite.py`) : un modèle de langue causal (`gpt2` en anglais,
     `bloom-560m` prévu en français), jamais entraîné, mesure la prévisibilité de chaque token.
     On en tire la log-probabilité moyenne et son écart-type, la part de tokens « choix n°1 »,
     l'entropie, le rapport surprise / entropie et l'écart entre phrases ;
   - **style, grammaire et relations syntaxiques** (`style.py`, `grammaire.py`, `relations.py`) ;
   - **cohérence** entre phrases successives.
4. **Trois analyses, un MLP chacune** (`composants.py`, `mlp.py`) : `paragraphe` (vue
   d'ensemble), `phrase` (chaque phrase seule), `interphrases` (régularité d'une phrase à
   l'autre : longueur, ponctuation, vocabulaire, perplexité).
5. **Algorithme génétique** (`evolution.py`) : pour chaque analyse, il cherche l'architecture
   du MLP (1 à 4 couches, largeur 32 à 1 024, forme, régularisation, taux d'apprentissage,
   taille de lot) et les blocs de caractéristiques utilisés (`emb`, `style`, `coh`, `ppl`).
   Il garde une élite, puis croise et mute les génomes (taux de mutation 0,2). Il ne lit que
   `train` et `val`.
6. **Fusion** (`fusion.py`) : score = biais + Σ poids_IA·z⁺ + Σ poids_humain·z⁻. Les z sont
   les log-odds du paragraphe, de l'interphrases, et de la moyenne, du maximum et du minimum
   des phrases. Les poids « IA » et « humain » sont distincts et appris par descente de
   gradient sur `val`. p(IA) = sigmoïde(score).
7. **Seuil** : le plus bas seuil qui classe « IA » au plus **1 %** des textes humains de
   `val` (`FPR_CIBLE_DETECTION`). Raison : accuser un élève à tort coûte plus cher que de
   laisser passer un texte IA.
8. **Copie entière** (`services.py`) : chaque réponse est un paragraphe. Le score de la copie
   est la moyenne des probabilités, pondérée par le nombre de phrases. Les phrases au-dessus du
   seuil sont renvoyées et surlignées dans l'interface.

## 4. Paramètres importants

| Paramètre | Valeur | Où |
|---|---|---|
| Encodeur (anglais) | `roberta-base`, moyenne des tokens, 128 tokens par phrase | `config.py`, rapport |
| Modèle de perplexité (anglais) | `gpt2`, 256 tokens par paragraphe | `config.py`, rapport |
| Phrases par paragraphe | ≤ 30 | `config.py` |
| Faux positifs visés | 1 % (`FPR_CIBLE_DETECTION = 0.01`) | `config.py` |
| **Seuil appris** | **0,798** | `models/en/rapport_entrainement.json` |
| Génome du MLP paragraphe | 2 couches en pyramide (512 → 256), ReLU, 4 blocs de caractéristiques activés | `models/en/genome_paragraphe.json` |
| Poids de fusion (biais) | 0,39 | rapport |
| Modèle publié | Release `modele-detection-en-v1`, SHA-256 vérifié | `scripts/modeles.json` |

## 5. Résultats mesurés (modèle anglais, `models/en/rapport_entrainement.json`)

Jeu 5 (anglais, texte général, 1 356 182 textes) : 1 220 055 en entraînement, 68 224 en
validation, 67 903 en test. Le test n'a été ouvert qu'une fois. Ces textes ne sont pas des copies.

| Au seuil 0,798 | Validation (68 224) | Test (67 903) |
|---|---|---|
| Faux positifs (humains classés IA) | 1,00 % | **0,99 %** |
| Rappel (IA détectées) | 91,5 % | **91,3 %** |
| Précision | 98,9 % | 98,9 % |
| Accuracy | 95,2 % | 95,2 % |
| AUC | 0,994 | 0,994 |

Matrice de confusion du test : 33 460 vrais négatifs, 334 faux positifs, 2 960 faux négatifs,
31 149 vrais positifs. Au seuil de 0,5, l'accuracy est de 96,2 %, mais avec plus de faux positifs.

**Français : non mesuré.** Il n'existe pas encore de modèle français (DET-04, J3). Le corpus
français existe : jeux 6 (général, 600 000 textes) et 9 (écrits étudiants, 145 884 textes),
voir `docs/donnees.md`. Les copies réelles qui serviront de test des faux positifs (DET-06)
sont en attente.

## 6. Limites connues

- **Anglais uniquement** : une copie française reçoit `non_analysé`. C'est le cas de la
  plupart des copies attendues.
- Un texte de moins de 3 phrases déclenche un avertissement de fiabilité.
- Générateurs moins bien détectés d'après le README du pôle : Dolly, FLAN-T5, davinci (67 à 76 %).
- Le score de la copie (moyenne pondérée) peut diluer une seule réponse générée parmi d'autres.
- `config.py` attend `fr_core_news_sm` pour le français, alors que `Dockerfile.api` installe
  `fr_core_news_md` : écart à vérifier avant le modèle français.

## 7. Questions à valider par le pôle

1. Le score de copie doit-il être la moyenne pondérée, ou le maximum des réponses ?
2. Pour le français : `camembert-base` + `bloom-560m`, avec la même cible de 1 % de faux positifs ?
3. Quels paramètres de l'algorithme génétique ont été utilisés pour le modèle anglais
   (population, élite, générations) ?
4. *(réglée par le pôle Données : tous les découpages sont faits par groupe.)*
