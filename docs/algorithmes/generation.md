# Fiche algorithme — Génération de questions (pôle Génération)

> Premier jet rédigé à partir du code de `develop` (commit `ba54a3f`), pour l'audit blanc du
> 10/12. **À relire et corriger par le pôle Génération.**

## 1. Rôle

À partir d'un cours PDF déposé par l'enseignant, produire des couples question / réponse
attendue pour une évaluation.
Exigences : GEN-01 à GEN-04, GEN-07 et GEN-08 (prototype en cours), WEB-01 (appel par l'API).

## 2. Entrée → méthode → sortie

```mermaid
flowchart LR
    A[PDF du cours] --> B[Extraction du texte<br/>PyPDFLoader]
    B --> C[Nettoyage<br/>artefacts, NFKC]
    C --> D[Découpage en sections<br/>1 800 caractères]
    D --> E[Répartition des<br/>N questions]
    E --> F[Prompt par section<br/>Ollama, sortie JSON]
    F --> G[Analyse du JSON<br/>+ correction LaTeX]
    G --> H[Questions + réponses<br/>enregistrées en base]
```

## 3. Méthode pas à pas

Code : `src/api/rag.py`, fonction `ingest_and_generate_questions(file_bytes, filename, nb_questions)`.
Appelée par `src/web/back/services.py:generer_questions`, route `POST /devoirs/{id}/generer`.

1. **Extraction** : le PDF est écrit dans un fichier temporaire (supprimé aussitôt), puis lu
   page par page par `PyPDFLoader` (LangChain).
2. **Nettoyage** (`_clean_pdf_text`) : suppression des caractères de remplacement et des
   boîtes `□ ■`, normalisation Unicode NFKC.
3. **Découpage** : `RecursiveCharacterTextSplitter` en sections de `SECTION_CHAR_SIZE`
   caractères, sans chevauchement. Il n'y a **pas de recherche par similarité** (pas de
   « retrieval ») : le but est de couvrir tout le document.
4. **Répartition** (`_distribute_questions`) : s'il y a plus de sections que de questions,
   une question par section, choisies uniformément dans le document. Sinon, au prorata de la
   longueur des sections, au moins 1 par section.
5. **Génération** : pour chaque section, un prompt (`_build_prompt`) demande exactement *n*
   questions, au format JSON `{"questions": [{"question", "raisonnement", "reponse", "source"}]}`.
   Les règles imposent : uniquement le contenu du texte, aucun exercice inventé, une `source`
   qui soit une **citation exacte**, et les formules en `$…$`.
6. **Analyse** (`_parse_model_response`) : les antislashs LaTeX non échappés sont doublés avant
   `json.loads`, les formats voisins (liste seule, objet seul) sont acceptés, les éléments sans
   question sont écartés. Une section dont le JSON est invalide est ignorée.
7. **Corrections LaTeX** (`_fix_model_questions`) : `\text{\rangle}` → `\rangle`,
   `cdot` → `\cdot`… Si le modèle renvoie trop de questions, la liste est tronquée.
8. **Enregistrement** (API) : chaque question devient une ligne `Question` avec
   `reponse_attendue`, à 1 point par défaut.

## 4. Paramètres importants

| Paramètre | Valeur dans le code | Où |
|---|---|---|
| Modèle | `OLLAMA_MODEL`, `qwen2.5:7b` dans `.env.example` (`llama3.1:8b` par défaut dans le code) | `.env`, `rag.py` |
| Serveur | `OLLAMA_BASE_URL`, Ollama sur la machine hôte | `.env` |
| Taille d'une section | `SECTION_CHAR_SIZE` = 1 800 caractères | `.env` |
| Contexte du modèle | `OLLAMA_NUM_CTX` = 8 192 tokens | `.env` |
| Température | 0,7 | `rag.py` |
| Format de sortie | `format="json"` (grammaire JSON d'Ollama) | `rag.py` |
| Nombre de questions | `NUM_QUESTIONS` = 5 par défaut, de 1 à 20 par appel (`NB_QUESTIONS_MAX`, comme le demande GEN-01 ; 30 dans `develop` avant la PR #28) | `.env`, `main.py` |

## 5. Résultats mesurés

Non mesuré dans `develop` : taux d'acceptation des questions, part de citations `source`
réellement présentes dans le PDF, temps par question.
Tests présents : `tests/test_generation_parsing.py` (analyse du JSON, répartition) et
`tests/test_j1_integration.py` (câblage dans l'API, avec un modèle simulé).

## 6. Limites connues

- Pas de vérification que la `source` est vraiment une citation du texte.
- Les formules des PDF issus de Word sont souvent illisibles dans la couche texte
  (constat du prototype) : les questions de maths en pâtissent.
- Route synchrone : la génération bloque la requête de quelques secondes à plusieurs minutes.
- `rag.py` journalise au niveau `ERROR` le contexte envoyé et la réponse brute du modèle
  (utile au débogage, mais bruyant et volumineux).
- Pas de relecture ni de modification des questions avant publication (GEN-04, prévu en J4).

## 7. Travaux en cours (hors `develop`)

Sur la branche `feature/generation-problemes`, qui n'est pas encore intégrée (PR #20 ouverte
pour le renommage `src/api` → `src/generation`) :
- **extraction par un modèle de vision** (`qwen2.5vl:7b`) : chaque page est rendue en image
  puis transcrite en Markdown + LaTeX ;
- **génération de problèmes** en plusieurs questions, avec corrigé et barème ;
- **vérification numérique SymPy / mpmath** des résultats déclarés par le modèle, à partir
  d'expressions passées par une liste blanche, jamais de code exécutable ;
- **banc de mesure** (`src/generation/banc/`) pour GEN-07 (taux d'acceptation et de rejet)
  et GEN-08.

**Plan d'ajustement QLoRA (GEN-08)** : aucun document dans le dépôt. Il est seulement
mentionné dans `docs/avancement.md` (« LoRA / QLoRA sur le GPU CRIStAL »).

## 8. Questions à valider par le pôle

1. Quel modèle Ollama est retenu pour la démonstration et la recette : `qwen2.5:7b` ou un
   autre issu du banc ?
2. La vision et la vérification SymPy remplaceront-elles le circuit de `rag.py`, ou s'y
   ajouteront-elles ?
3. Plan QLoRA : modèle de base, taille du dataset GEN-07, métrique d'acceptation, ressources
   GPU CRIStAL réservées ?
4. Faut-il vérifier automatiquement que la `source` figure dans le texte du cours ?
