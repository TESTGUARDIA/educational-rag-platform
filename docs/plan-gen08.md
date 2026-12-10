# Plan GEN-07 / GEN-08 — dataset et ajustement QLoRA (pôle Génération)

Jalon J3 (18 décembre). Les deux exigences sont « Indispensables » (CDC v2 §5.2).

| Exigence | Critère d'acceptation (CDC v2) |
|---|---|
| GEN-07 | ≥ 10 000 paires question-réponse annotées par domaine, difficulté et type, générées par un modèle enseignant exécuté localement. Dataset livré avec fiche descriptive ; taux de rejet documenté. |
| GEN-08 | Ajustement LoRA / QLoRA d'un modèle open source de 7 à 8 B. Amélioration mesurée et documentée du taux d'acceptation enseignant par rapport au modèle de base ; écart difficulté visée / observée ≤ 1,1 point. |

## 1. Principe : distillation d'un modèle enseignant

Un modèle **enseignant** plus gros, exécuté sur le serveur GPU avec Ollama, produit les
questions. Les contrôles de l'application ne gardent que les bonnes : JSON valide, source
citée mot pour mot, pas de doublon. Le modèle **élève** de 7 à 8 B apprend à produire
directement ces sorties filtrées, avec la consigne exacte de l'application. C'est lui que
l'application utilisera, parce qu'il tient sur un GPU modeste.

| Rôle | Proposition | À confirmer par |
|---|---|---|
| Enseignant | `gpt-oss:20b` ou `qwen3:30b-a3b` (MoE : rapides sur 24 Go) | banc (`src/generation/banc`) |
| Élève (base) | `Qwen/Qwen2.5-7B-Instruct` (Apache 2.0 ; `qwen2.5:7b` est le modèle de démonstration) | banc ; alternatives : `meta-llama/Llama-3.1-8B-Instruct`, `mistralai/Mistral-7B-Instruct-v0.3` |

## 2. GEN-07 : le dataset

Outil : `scripts/dataset_gen07.py` (testé avec un modèle simulé : `tests/test_dataset_gen07.py`).

1. **Corpus** : `corpus/<domaine>/<cours>.pdf`, hors dépôt. Il faut environ 4 000 sections
   interrogées, soit **100 à 150 cours** (Exo7, Wikipédia, cours des enseignants
   volontaires), répartis sur les domaines de l'application. La licence de chaque cours est
   notée : le dataset contient des extraits et n'est pas diffusé.
   **Liste prête** : 143 cours, 4 292 sections avec le plafond de 40 par cours, voir
   [`corpus-gen07.md`](corpus-gen07.md).
2. **Lancement** sur le serveur :
   `OLLAMA_MODEL=<enseignant> python scripts/dataset_gen07.py construire corpus/ --par-section 4 --sections-max 40`.
   La construction reprend là où elle s'est arrêtée.
3. **Annotations** : domaine (dossier) ; difficulté et niveau de Bloom (GEN-05) ; type de
   question (définition, énoncé, calcul, explication, comparaison, justification) par règles
   fixes sur la consigne.
4. **Taux de rejet** : `FICHE.md` le donne par motif (source introuvable, sans réponse,
   doublon dans le cours ou entre cours, JSON invalide). **5 % des paires** sont tirées dans
   `relecture.csv` et relues avec la grille du banc (oui / modif / non) ; la fiche intègre
   le résultat.
5. **Découpage par cours** (80 / 10 / 10) : aucun cours n'est à la fois dans
   l'entraînement et dans le test.

## 3. GEN-08 : l'ajustement

Outil : `scripts/entrainer_gen08.py` (`requirements-gen08.txt`, machine GPU seulement).

| Réglage | Valeur de départ | Pourquoi |
|---|---|---|
| Quantification | 4 bits NF4, double quantification | QLoRA : 7-8 B sur 16-24 Go |
| LoRA | r = 16, alpha = 32, dropout 0,05, toutes les couches linéaires | valeurs usuelles |
| Apprentissage | 2 époques, taux 2e-4 cosinus, échauffement 3 %, lot effectif 16 | idem |
| Longueur | 3 072 jetons | consigne ~1 400 + section ~500 + réponse |
| Perte | sur la réponse JSON seulement | le modèle n'apprend pas à recopier la consigne |
| Arrêt | meilleur point sur la perte de validation | contre le surapprentissage |

Chaque lancement enregistre ses réglages, le commit, le GPU et la courbe de perte
(`lancement.json`).

**Passage dans Ollama**, pour que l'application l'utilise sans changer de code :

```bash
python scripts/entrainer_gen08.py fusionner sortie_banc/gen08/<lancement>
python llama.cpp/convert_hf_to_gguf.py sortie_banc/gen08/<lancement>/fusionne --outfile gen08.gguf
llama.cpp/llama-quantize gen08.gguf gen08-q4_k_m.gguf Q4_K_M
# Modelfile : FROM ./gen08-q4_k_m.gguf, avec le gabarit de conversation du modèle de base
ollama create testguard-gen08 -f Modelfile
```

Puis `OLLAMA_MODEL=testguard-gen08` dans `.env`.

## 4. Mesure de l'amélioration

Banc du pôle (`src/generation/banc`), deux configurations sur les **mêmes cours, absents de
l'entraînement** :
- le modèle de base (`qwen2.5:7b`) ;
- le modèle ajusté (`testguard-gen08`).

1. **Taux d'acceptation enseignant** : au moins 50 productions par configuration, notées à
   l'aveugle avec la grille (`GRILLE.md`). Acceptation = oui + modif. L'écart est donné avec
   son intervalle de confiance à 95 % (bootstrap sur les questions).
2. **Écart de difficulté** : chaque question est générée avec une difficulté **visée**
   (`generer_questions_pdf(..., difficulte_visee=...)`, un tiers par niveau). L'enseignant
   donne la difficulté **observée** sans voir la visée. Écart moyen |visée − observée| sur
   l'échelle 1 (facile) à 3 (difficile) : **≤ 1,1 point**.
3. **Mesures automatiques**, pour expliquer le résultat : JSON valide du premier coup,
   sources exactes, taux de rejet (`scripts/mesurer_generation.py`), durée par question.

## 5. Budget GPU (serveur CRIStAL)

| Étape | Estimation | Hypothèse |
|---|---|---|
| Banc enseignant + élève | 6 h | 4 configurations sur 8 cours |
| Dataset GEN-07 | **≈ 20 h** | ~4 000 appels à ~20 s (à mesurer sur 1 cours d'abord) |
| QLoRA | 2 à 4 h par lancement, 3 lancements | ~2 600 exemples × 2 époques × ~2 500 jetons sur 24 Go |
| Conversion + banc final | 3 h | |

Soit **≈ 40 h** de GPU, à réserver dès que possible. Le dataset est l'étape la plus longue :
elle peut tourner la nuit et reprendre si elle est interrompue.

## 6. Risques

- **GPU pas disponible à temps** : J3 glisse. Le dataset peut commencer sur un poste RTX
  (enseignant plus petit), en le signalant dans la fiche.
- **Enseignant trop faible** : beaucoup de rejets, donc il faut plus de cours. Le banc
  tranche avant de lancer les 20 h.
- **Surapprentissage du style de l'enseignant** : on le surveille avec la perte de
  validation et les cours de test séparés.
- **Licences du corpus** : Exo7 est sous CC BY-NC-SA, Wikipédia sous CC BY-SA. Usage
  interne seulement ; ni le dataset ni le modèle ajusté ne sont diffusés.
