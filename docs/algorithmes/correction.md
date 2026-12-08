# Fiche algorithme — Correction automatique (pôle Évaluation)

> Premier jet rédigé à partir du code de `develop` (commit `ba54a3f`), pour l'audit blanc du
> 10/12. **À relire et corriger par le pôle Évaluation.**

## 1. Rôle

Proposer une note à l'enseignant en comparant chaque réponse d'élève à la réponse attendue.
La note reste une **suggestion** : l'enseignant la valide avec `POST /soumissions/{id}/noter`.
Exigences : COR-01 (branchée en J1), COR-02 à COR-07, COR-05 (calibration, J3).

## 2. Entrée → méthode → sortie

```mermaid
flowchart TD
    A[question, réponse, correction] --> B{Plusieurs<br/>sous-questions ?}
    B -- oui --> M[Évaluation de chaque partie<br/>score = moyenne]
    B -- non --> C{Type de la correction}
    C -- purement mathématique --> N[Pipeline numérique<br/>SymPy]
    C -- texte + nombres --> H[Hybride :<br/>sémantique + numérique]
    C -- texte --> S[Pipeline sémantique<br/>NLI + CamemBERT + pénalités]
    S --> K[Moyenne avec le<br/>score calibré]
    N & H & K & M --> V[score 0-1, correct si ≥ 0,6]
    V --> API[API : Σ score × points<br/>ramené sur 20, au demi-point]
```

## 3. Méthode pas à pas

Point d'entrée : `projet_ia/verification/evaluateur.py`, `evaluer_reponse(question, reponse, correction)`.
Appelée réponse par réponse par `services.corriger_reponse`, route `POST /soumissions/{id}/corriger-auto`.

1. **Question composite** (`question.py`, `detecter_sous_questions`) : la question est
   découpée, chaque partie est évaluée séparément, puis le score est la moyenne.
2. **Correction purement mathématique** (`numerique.py`, `comparer_numerique`) : extraction
   des nombres et expressions (virgule française, `e²`, `√`, `ln`…), puis comparaison exacte,
   approchée ou symbolique avec **SymPy**.
3. **Correction hybride** (texte et nombres) : les deux pipelines tournent.
   - Nombres justes (score numérique ≥ 0,95) : les pénalités sémantiques sont neutralisées,
     score = max(sémantique, 0,20·NLI + 0,70·(0,55·sens + 0,45·similarité)).
   - Nombres faux : score = 0,80·sémantique + 0,20·numérique.
4. **Correction textuelle** (`semantique.py`, `comparer_semantique`) :
   - **implication de sens (NLI)** : un modèle DeBERTa-v3 estime si la réponse découle de la correction ;
   - **similarité d'embeddings CamemBERT** pondérée par catégorie grammaticale (spaCy) : les mots
     grammaticaux sont ignorés, les mots importants pèsent plus ;
   - **pénalités** : négation inversée, entités de la correction absentes, concept hors sujet ;
   - le score est ensuite **moyenné avec le score calibré** (`poids.py`, `score_calibre`), une
     régression logistique sur ces mêmes sous-scores et sur le type de question.
5. **Verdict** : « Correct » si score ≥ 0,60.
6. **Note proposée** (API, `main.py`) : Σ (score × points de la question) / Σ points × 20,
   arrondie au demi-point. Les questions sans réponse attendue ne sont pas corrigées.

**Calibration** (`projet_ia/calibration/`) : régression logistique écrite à la main
(descente de gradient, log-loss, régularisation L2), entraînée sur `data/meta_dataset.csv`
(colonnes `label`, `nli`, `similarite_ponderee`, `sens_global`, `penalite_*`,
`caractere_question`). Elle produit `models/poids_calibres.json`.

## 4. Paramètres importants

| Paramètre | Valeur | Où |
|---|---|---|
| Modèle NLI | `MoritzLaurer/deberta-v3-large-zeroshot-v2.0` | `config.py` |
| Encodeur | `camembert-base` | `config.py` |
| spaCy | `fr_core_news_md` | `config.py` |
| Seuil « correct » | 0,60 | `evaluateur.py` |
| Seuil « nombres justes » (hybride) | 0,95 | `evaluateur.py` |
| Poids de secours (si `poids_calibres.json` est absent) | nli +20,74 ; similarité +5,31 ; sens +8,93 ; négation −10,35 ; entités −6,00 ; concept +11,27 ; biais −22,67 | `poids.py` |
| Calibration | 5 000 époques, taux 0,1, L2 = 0,01 par défaut | `calibration/regression.py` |

## 5. Résultats mesurés

- **QWK : non mesuré** dans le dépôt. Il n'y a pas encore de jeu annoté de copies (≥ 300
  réponses sur 30 questions, prévu en J2).
- **`models/poids_calibres.json` absent du dépôt** : la correction utilise les poids de
  secours (un message l'indique au chargement).
- Tests : `src/evaluation/projet-ia/tests/` (numérique, calibration…) et
  `tests/test_j1_integration.py` (calcul de la note dans l'API, modèle simulé).

## 6. Limites connues

- Les poids de secours ne sont pas calibrés sur des copies réelles (COR-05, J3).
- Le pipeline sémantique est conçu pour le français (CamemBERT, spaCy français).
- La correction tourne réponse par réponse, de façon synchrone et derrière un verrou : elle
  peut être lente sur une longue copie.
- Les seuils 0,60 et 0,95 et les pondérations de l'hybride sont fixés à la main.
- L'anonymisation (ENF-02, en cours de relecture) remplace les noms par `[NOM]` : sans effet
  attendu, sauf si une réponse cite un nom propre absent de la liste des savants protégés.

## 7. Questions à valider par le pôle

1. Les poids de secours sont-ils issus d'une calibration réelle ? Sur quelles données ?
2. Quel protocole pour le QWK : questions, nombre de copies, double notation ?
3. Le seuil de 0,60 est-il justifié par une mesure ?
4. Faut-il versionner `poids_calibres.json` dès maintenant, comme le recommande le README du pôle ?
