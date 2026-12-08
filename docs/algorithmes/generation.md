# Fiche algorithme — Génération de questions (pôle Génération)

> Relue et mise à jour par le pôle Génération pour l'audit blanc du 10/12.
> Décrit le circuit des PR en revue #86 (GEN-01, GEN-02), #87 (ING-01 à ING-03) et
> `feature/gen-05` (GEN-05), empilées dans cet ordre. Tant qu'elles ne sont pas fusionnées,
> `develop` garde l'ancien circuit (PyPDFLoader, température 0,7, `format="json"` sans schéma,
> aucune vérification de la source) : voir §7.

## 1. Rôle

À partir d'un cours PDF déposé par l'enseignant, produire des questions avec leur réponse
attendue, la citation du cours qui la justifie, un niveau de Bloom et une difficulté.
Exigences : ING-01 à ING-03, GEN-01, GEN-02, GEN-05 ; GEN-04, GEN-07 et GEN-08 à venir.

## 2. Entrée → méthode → sortie

```mermaid
flowchart LR
    A[PDF du cours] --> B[Contrôle<br/>signature, taille,<br/>pages, mot de passe]
    B --> C[Extraction structurée<br/>PyMuPDF : titres,<br/>listes, paragraphes]
    C --> D[Sections calées<br/>sur les titres<br/>≈ 1 800 caractères]
    D --> E[Répartition des<br/>N questions]
    E --> F[Ollama, sortie<br/>contrainte par un<br/>schéma JSON]
    F --> G[Contrôles<br/>source citée,<br/>doublons, niveaux]
    G --> H[Questions enregistrées<br/>+ rapport de mesure]
```

## 3. Méthode pas à pas

Code : `src/api/extraction.py` et `src/api/rag.py` (`generer_questions_pdf`), appelés par
`src/web/back/services.py`, routes `POST /devoirs/{id}/generer` et `POST /documents`.

1. **Contrôle du fichier (ING-01)** : `verifier_pdf` refuse ce qui ne commence pas par
   `%PDF-` (un .docx renommé est refusé), un fichier de plus de 20 Mo, illisible, protégé par
   mot de passe, vide ou de plus de 300 pages. Le message d'erreur est renvoyé à l'enseignant
   (400). Le fichier est stocké sous un nom aléatoire, jamais sous le nom fourni.
2. **Extraction structurée (ING-02, ING-03)** : `extraire_texte` lit chaque ligne avec sa
   taille de police et sa graisse (PyMuPDF). Une ligne nettement plus grande que le corps du
   texte (≥ 1,15 ×) devient un titre `#`, `##` ou `###` ; un intertitre en gras devient `###` ;
   les puces deviennent `- `. Les lignes d'un paragraphe sont recollées et les césures de fin
   de ligne réparées. Les numéros de page et les lignes répétées dans les marges haute et
   basse d'au moins 3 pages (en-têtes, pieds de page) sont retirés. Le texte est normalisé
   (NFKC, ligatures, caractères de contrôle).
3. **Découpage** (`decouper_sections`) : blocs regroupés jusqu'à `SECTION_CHAR_SIZE`
   caractères ; une nouvelle section commence à un titre `#` ou `##` dès que la section en
   cours est à moitié pleine. Une section coupée en deux rappelle son titre (« (suite) »). Pas
   de recherche par similarité : le but est de couvrir tout le document.
4. **Répartition** (`_distribute_questions`) : s'il y a plus de sections que de questions,
   une question par section, sections choisies uniformément dans le document ; sinon au
   prorata de leur longueur.
5. **Génération (GEN-01)** : pour chaque section, le modèle reçoit le prompt et un **schéma
   JSON** que la grammaire d'Ollama impose jeton par jeton : `question`, `raisonnement`,
   `reponse`, `source`, `bloom`, `difficulte` obligatoires, `maxItems` = questions demandées,
   longueur de chaque champ bornée, valeurs de `bloom` et `difficulte` prises dans une liste
   fermée. On demande une question de plus que nécessaire, car les contrôles en écartent.
   Température 0,2. Si le JSON est invalide malgré tout, l'appel est relancé une fois.
6. **Contrôles (GEN-01, GEN-02)** :
   - question sans réponse : écartée ;
   - **source** : `verifier_source` compare les mots de la citation (casse, accents,
     apostrophes, césures et commandes LaTeX neutralisés) au texte de la section. « exacte »
     si tous ses mots s'y suivent, « approchée » si une suite d'au moins 80 % de ses mots s'y
     trouve (artefacts d'extraction), sinon la question est **écartée**. Une citation de
     moins de 4 mots ne prouve rien et est écartée ;
   - **doublons** : deux questions dont les mots se ressemblent à 85 % ou plus
     (SequenceMatcher) : la seconde est écartée, sur l'ensemble du test.
7. **Niveaux (GEN-05)** : `annoter_niveaux` normalise le niveau de Bloom (mémoriser,
   comprendre, appliquer, analyser, évaluer, créer) et la difficulté (facile, moyen,
   difficile) donnés par le modèle. S'il manque, le niveau est déduit du verbe de la consigne
   (« définir » → mémoriser, « calculer » → appliquer, « justifier » → évaluer…). Le niveau
   suggéré par le verbe est gardé à côté, pour comparer les deux méthodes à un enseignant.
8. **Enregistrement** : chaque question devient une ligne `Question` (énoncé, réponse
   attendue, source, Bloom, difficulté, 1 point). L'étudiant ne reçoit ni la réponse
   attendue ni la source, qui la contient souvent.
9. **Rapport** : chaque génération écrit dans les journaux (niveau INFO) un rapport chiffré :
   JSON valide du premier coup, questions reçues, écartées et pourquoi, sources exactes ou
   approchées, répartition des niveaux, durée.

## 4. Paramètres importants

| Paramètre | Valeur | Où |
|---|---|---|
| Modèle | `OLLAMA_MODEL` ; choisi d'après le banc de mesure sur GPU (`src/generation/banc`). Développement : `llama3.2:3b` sur CPU | `.env` |
| Serveur | `OLLAMA_BASE_URL`, Ollama sur la machine hôte, aucune API externe (ENF-01) | `.env` |
| Taille d'une section | `SECTION_CHAR_SIZE` = 1 800 caractères | `.env` |
| Contexte du modèle | `OLLAMA_NUM_CTX` = 8 192 jetons | `.env` |
| Température | `OLLAMA_TEMPERATURE` = 0,2 (0,7 avant : plus d'inventions) | `.env` |
| Sortie | schéma JSON imposé (`schema_questions`), plafond de 600 jetons par question + 400 | `rag.py` |
| Nombre de questions | 5 par défaut, de 1 à 20 (GEN-01) | `.env`, `main.py` |
| Citation acceptée | ≥ 4 mots, suite exacte ou ≥ 80 % des mots à la suite | `rag.py` |
| Doublon | similarité ≥ 0,85 | `rag.py` |
| PDF acceptés | ≤ 20 Mo, ≤ 300 pages, ≤ 10 fichiers, sans mot de passe | `extraction.py` |

## 5. Résultats mesurés

Mesures avec `scripts/mesurer_generation.py` (rapport JSON dans `sortie_banc/`, hors dépôt).
Modèle de développement `llama3.2:3b` sur CPU, cours de dérivées (Exo7) et Révolution
française (Wikipédia), 3 questions par cours, 4 à 5 générations par version du circuit.
**Ce n'est pas le modèle cible** : la mesure sur le serveur est à faire.

| Critère | Cible | Mesure (`llama3.2:3b`) |
|---|---|---|
| GEN-01 JSON valide du premier coup | ≥ 95 % | 9/9 appels sur la version actuelle ; une boucle du modèle a fait perdre 1 section sur 6 lors de 2 essais antérieurs (§6) |
| GEN-01 doublons dans un test | 0 | 0 |
| GEN-02 sources exactes parmi les questions livrées | 100 % | 100 % |
| Questions livrées / demandées | — | de 0/3 à 3/3 selon le cours : le petit modèle paraphrase souvent au lieu de citer, et ces questions sont écartées |
| GEN-05 accord avec un enseignant | ≥ 70 % sur 50 questions | à mesurer : export à l'aveugle et calcul par `scripts/accord_gen05.py` (accord, kappa de Cohen, et comparaison avec la règle sur le verbe) |
| ING-01 à ING-03 | refus, texte propre, structure | 12 tests sur des PDF fabriqués (faux PDF, protégé, trop gros, en-têtes, césures, titres, listes) |

Tests : `tests/test_generation_controles.py`, `tests/test_extraction_pdf.py`,
`tests/test_gen05_niveaux.py`, `tests/test_generation_parsing.py`, plus le câblage de l'API
avec un modèle simulé.

## 6. Limites connues

- **Petit modèle qui boucle** : `llama3.2:3b` répète parfois la même ligne dans
  `raisonnement` jusqu'au plafond de jetons ; le JSON est alors tronqué et la section perdue
  (plusieurs minutes sur CPU). C'est aléatoire, plus fréquent avec la consigne plus longue de
  GEN-05. Parades : champs bornés dans le schéma, relance à température 0,7 (à 0,2, le modèle
  rebouclait à l'identique). À vérifier sur le modèle cible.
- **Peu de questions livrées** avec un petit modèle : le contrôle de la source est strict
  par choix (GEN-02 : aucune question inventée). Avec un modèle plus grand, la part écartée
  doit baisser ; sinon, relancer la section.
- **Formules** : les PDF issus de Word ou à polices de symboles sortent mal de la couche
  texte (« η » pour ℝ). La vision (§7) vise ce cas. Pas d'OCR des PDF scannés (ING-04).
- **Niveaux de Bloom** : le petit modèle se trompe sur des cas simples. Il a classé ses
  4 questions « Quelle est la formule… » en « analyser », alors que la règle sur le verbe dit
  « mémoriser ». On mesurera, face à un enseignant, si le modèle cible fait mieux que la
  règle ; la meilleure des deux sera retenue.
- **Route synchrone** : la génération bloque la requête de quelques secondes à plusieurs
  minutes, une génération à la fois.

## 7. Travaux en cours

- **Fusion** : #86 → #87 → GEN-05 attendent la revue d'un autre pôle (CDC §9). La PR #20
  renomme ensuite `src/api` en `src/generation`.
- **GEN-04** (PR `feature/gen-04`) : un devoir est créé en brouillon, invisible des
  étudiants. L'enseignant y modifie, supprime ou régénère chaque question (même partie du
  cours, sans reprendre les autres questions), puis publie. Le devoir est ensuite figé.
- **`feature/generation-problemes`** (prototype) : extraction par un modèle de vision
  (`qwen2.5vl:7b`, page rendue en image puis transcrite en Markdown + LaTeX), génération de
  problèmes en plusieurs questions avec corrigé et barème, vérification numérique SymPy /
  mpmath des résultats à partir d'expressions sur liste blanche (jamais de code exécuté).
  Ces étapes s'ajoutent au circuit ci-dessus pour les mathématiques ; elles ne le remplacent
  pas pour les questions de cours.
- **Banc de mesure** (`src/generation/banc/`) : comparer les modèles candidats sur GPU
  (taux d'acceptation, durée) avant de fixer `OLLAMA_MODEL`.
- **GEN-07, GEN-08** (PR `feature/gen-07`, plan dans `docs/plan-gen08.md`) : un modèle
  enseignant local plus gros produit le dataset, filtré par les contrôles ci-dessus
  (`scripts/dataset_gen07.py` : 10 000 paires visées, fiche et taux de rejet automatiques).
  Un modèle de 7 à 8 B est ensuite ajusté par QLoRA sur le GPU de CRIStAL
  (`scripts/entrainer_gen08.py`), converti pour Ollama, et comparé au modèle de base à
  l'aveugle : taux d'acceptation et écart de difficulté visée / observée. Budget estimé :
  ≈ 40 h de GPU.

## 8. Réponses aux questions du premier jet

1. **Modèle** : fixé d'après le banc sur GPU ; `qwen2.5:7b` pour la démonstration d'ici là.
2. **Vision et SymPy** : ils s'ajoutent à `rag.py` pour les mathématiques (§7).
3. **Plan QLoRA** : `docs/plan-gen08.md` (PR `feature/gen-07`).
4. **Vérification de la source** : faite (§3, étape 6).
