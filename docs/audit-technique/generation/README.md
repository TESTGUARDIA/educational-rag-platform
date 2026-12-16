# Suite de l'audit technique : partie Génération (TestGuard AI)

Consignes de reprise, préparées par Anisse (pôle Génération) le 16 décembre 2026.
Fichier écrit pour toi **et** pour ton Claude Code : donne-lui ce fichier en premier
(« lis docs/audit-technique/generation/README.md et fais ce qu'il demande »).

**Récupérer le travail** : `git fetch origin` puis `git switch docs/audit-technique-generation`.
Travaille sur cette branche et pousse-la ; ne la fusionne pas sans l'accord d'Anisse.

---

## 1. Le contexte en 5 lignes

- **Projet** : TestGuard AI (projet G1G2, Centrale Lille, client : laboratoire CRIStAL, Pr Slim Hammadi).
- **Dépôt** : https://github.com/TESTGUARDIA/educational-rag-platform (public).
- **Notre partie** (pôle Génération) : à partir d'un cours PDF, le site génère des questions avec
  réponse, passage source, niveau de Bloom et difficulté, que l'enseignant relit avant publication.
- **Présentation de l'audit** (Google Slides) : lien envoyé par Anisse (pas recopié ici, le dépôt est public).
- **Grille d'évaluation** : `AUDIT expertise technique (2) (1).xlsx` (Anisse te l'envoie). Résumé
  en section 4.

## 2. Ce qui est déjà fait (dans ce dossier `docs/audit-technique/generation/`)

| Fichier | Contenu | Critère de la grille visé |
|---|---|---|
| `A_pipeline_generation.png` | Les 6 étapes, du dépôt du PDF à la relecture, avec exigences et PR | Hypothèses / modèles |
| `B_entonnoir_controles.png` | Chiffres réels de la mesure du 08/12 : 29 → 16 → 13 questions, 5 tuiles | Résultats, exploitation et analyse |
| `C_distillation_gen07_gen08.png` | Feuille de route GEN-07 → GEN-08, état de chaque étape, matériel | Complexité, écarts modèle / réalité |

Chaque PNG vient du `.html` du même nom (960 × 540, rendu ×2 = 1920 × 1080). Le style commun est dans `commun.css`, à la DA de la présentation (section 6).
**Pour modifier une image** : modifier le HTML, puis refaire la capture (méthode en section 6).

## 3. TA MISSION : les slides « fonctionnement technique » de notre partie

On veut **une série de slides qui explique comment notre partie fonctionne techniquement** :
l'architecture et tout le « bric-à-brac » derrière. Le jury doit pouvoir comprendre, slide après
slide, ce qui se passe entre le clic « Générer » et l'affichage des questions.

### Slides à produire (une image par slide, même DA que la présentation, section 6)

1. **D1 – Architecture d'ensemble (déploiement)**
   - Navigateur → **Nginx** (conteneur frontend, sert `index.html` et relaie `/api`) → **API FastAPI**
     (conteneur api) → **SQLite** (`testguard.db`, volume Docker) et **Ollama** (sur la machine hôte,
     `host.docker.internal:11434`, ou en conteneur avec le profil `ollama` après la PR #102).
   - Écrire sur le schéma : **tout est local**, aucune API d'IA externe (ENF-01).
   - Sources : `docker-compose.yml`, `nginx.conf`, `Dockerfile.api`, `Dockerfile.frontend`, `README.md`.

2. **D2 – Ce qui se passe quand l'enseignant clique « Générer »** (diagramme de séquence)
   - `POST /devoirs/{did}/generer` avec `arriere_plan` → réponse **202** + identifiant de génération.
   - La tâche part en `BackgroundTasks` FastAPI ; une ligne est créée dans la table `Generation`
     (en cours / terminée / erreur).
   - Le navigateur interroge `GET /generations/{gid}` **toutes les 3 s** jusqu'à la fin.
   - Mode dégradé : si Ollama ne répond pas, message clair au lieu d'une erreur 500. Au redémarrage,
     les générations interrompues passent en erreur.
   - Source : PR #101 (branche `feature/generation-arriere-plan`), `src/web/back/main.py`, `src/web/index.html`.

3. **D3 – L'intérieur du moteur de génération** (`src/api/rag.py`, environ 600 lignes)
   - Texte du PDF → `decouper_sections` (sections d'environ 1 800 caractères, calées sur les titres)
     → répartition des questions par thème (`repartir_par_themes`, BERTopic dans `src/api/themes.py`)
     → prompt (`_build_prompt`, langue du cours) → appel Ollama avec **schéma JSON imposé**
     (`schema_questions`) → `_parse_model_response` → `_valider` : source retrouvée
     (`verifier_source`, seuil 0,8, 4 mots minimum), doublons (`_sans_doublons`, similarité 0,85),
     longueurs maximales → niveaux de Bloom et difficulté (`annoter_niveaux`).
   - Relances : un thème resté sans question est relancé sur ses 2 meilleures sections, avec une
     température plus haute (0,7 au lieu de 0,2).
   - Mettre les **paramètres clés** sur la slide : ce sont des choix de modélisation que le jury aime voir.

4. **D4 – L'extraction du PDF** (`src/api/extraction.py`)
   - Contrôles : 20 Mo et 300 pages au maximum, PDF protégé refusé avec un message clair.
   - Titres et listes conservés, nettoyage des caractères parasites, numéros de page et en-têtes
     répétés retirés.
   - OCR (Tesseract, `fra+eng`, 300 dpi) seulement pour les pages numérisées (moins de 20 caractères de texte).
   - Langue du cours détectée (ING-05), lemmes (`src/api/nlp.py`).

5. **D5 – Modèle de données** : les tables SQLite créées dans `src/web/back/main.py`
   (`Devoir`, `Question`, `Generation`, `Document`, `Soumission`…), avec les liens entre elles.
   **Ne montrer que les colonnes utiles à la génération.**

6. **D6 – Pile technique et pourquoi ces choix** (un tableau suffit)
   - FastAPI, SQLite, Docker Compose, Nginx, Ollama, qwen2.5:7b (variable `OLLAMA_MODEL`),
     LangChain (`ChatOllama`), BERTopic + sentence-transformers multilingue, spaCy (lemmes, ING-05), PyMuPDF, Tesseract,
     KaTeX (formules, GEN-03), authentification JWT (`python-jose`) et bcrypt.
   - Pour chaque choix, une raison en une ligne : local / gratuit / tourne sans GPU / etc.
   - Vérifier chaque élément dans `requirements.txt` et dans le code avant de l'écrire.

7. **D7 – Qualité et robustesse**
   - Tests automatiques : dossier `tests/`. **Compter les tests toi-même** avec `pytest --collect-only -q`,
     ne pas recopier un ancien chiffre.
   - Robustesse du site (PR #102) : route `/sante`, healthchecks Docker, journaux limités,
     Nginx qui retrouve l'API après un redémarrage.
   - Sauvegarde et purge (ENF-12/13) : **pas encore poussé**, à mentionner comme « en cours »
     seulement si Anisse confirme.

8. **D8 (facultatif) – Prototype « problèmes de maths »** : branche `feature/generation-problemes`,
   `src/generation/problemes/README.md` (extraction par modèle de vision, vérification numérique
   SymPy du corrigé, résolution indépendante). Le présenter comme un **banc d'essai, non branché au site**.

### Pour chaque slide, livrer
- l'image PNG (fichier HTML source + capture, voir section 6) ;
- **3 à 5 phrases pour les notes de l'orateur** (ce qu'on dit à l'oral), dans un fichier
  `notes_orateur.md` à côté ;
- la liste des fichiers du code où se trouve chaque élément, pour pouvoir répondre aux questions du jury.

## 4. La grille de l'audit (ce que le jury note)

Six items notés de « non présenté » à « validé » :

| Item | Détails notés | Ce que notre partie apporte |
|---|---|---|
| Cahier des charges | pitch, objectifs, attentes du partenaire, analyse fonctionnelle, chiffrage, CdCF | Exigences ING-xx, GEN-xx, ENF-xx du CDC v2 |
| Hypothèses / modèles | hypothèses domaine 1 et 2, pertinence des modèles, complexité | A, C, D3, D4 + tableau « hypothèses » (à taper dans Slides) |
| Résultats / outils | outils, pertinence des résultats, exploitation et analyse | B, D7 |
| Suivi consultant | besoin de formation, formations, contacts, validation | Pas notre partie |
| Documentation technique | suivi des documents, qualité, **tout est reproductible à partir de la doc** | D1, D6, README, `docs/` |
| Démonstrateur | réalisation, **analyse des écarts modèle / réalité**, démo réussie | D2 + tableau « écarts » (à taper dans Slides) |

Les slides D1 à D7 visent surtout **Hypothèses / modèles** et **Documentation technique**.

## 5. Corrections à faire dans la présentation existante

La relecture du 16/12 a trouvé ces points (numéros de diapositive au 16/12) :

- **Diapo 41** : « dataset hybride de 100 002 » = jeu 3, **obsolète**. Le remplacer par les jeux
  actuels (voir `docs/donnees.md` du dépôt, qui fait foi).
- **Diapo 34** : « la détection FR attend les données » est faux, **le jeu 9 (français) est prêt**.
- **Diapos 32 et 35** : risque GPU. Le serveur indi de CRIStAL **n'a pas de GPU** (48 cœurs,
  128 Go de RAM). Le calcul est prévu sur la RTX 5060 d'un membre, avec Kaggle en secours.
- **Diapo 18** : le pipeline de la génération est dépassé, le remplacer par `A_pipeline_generation.png`.
- **Diapos 11 et 20** : préciser que ces chiffres portent sur du **texte général (jeu 5)**.
- À vérifier : diapo 7 (DET-04 « en » ou « hors » distribution ?), et ajouter les diapos 43–44 au
  sommaire (diapo 39).

## 6. Règles de fabrication des images

- **DA de la présentation** (relevée sur les diapos 13 à 24 de l'audit) : chaque image est une
  diapo entière, à poser par-dessus la diapo Google Slides.
  - toile de 960 × 540 (capture ×2 = 1920 × 1080), fond ivoire `#FAF7F1` ;
  - titre Montserrat gras 32 à gauche (« Pôle Génération : … »), étiquette du pôle en haut à droite :
    **Génération = orange `#F28C28`** (Données `#E3AE16`, Évaluation `#1FA463`, Web `#2A6FDB`,
    Cybersécurité `#4F6375`) ;
  - sous-titre gris `#55535E` en 14, texte des blocs en 12 (13 pour les titres de bloc) ;
  - blocs `#FFFDF8` à barre gauche de couleur (orange du pôle, violet `#6D4AE0`, noir `#1C1B22`),
    bloc sombre `#1C1B22`, encadré lavande `#ECE6FC`, grands chiffres en violet ;
  - **coin bas droit libre** : Google Slides y affiche le numéro de diapo ;
  - aucune ombre, aucun dégradé, aucun emoji.
- **Partir de `commun.css`** : classes `.diapo`, `h1`, `.pole.generation`, `.sous`, `.corps`,
  `.carte`, `.barre` (+ `.violet`, `.noir`), `.sombre`, `.lavande`, `.etiq`, `.code`, `.grand`,
  `.num`, `.etat` (+ `.fait`, `.pret`, `.bloque`).
- **Capture** : Playwright bloque `file://`. Servir le dossier avec
  `python -m http.server 8765 --bind 127.0.0.1`, ouvrir `http://127.0.0.1:8765/<fichier>.html`
  dans une fenêtre de 960 × 540, capturer avec `scale: device`. **Regarder chaque PNG** :
  pas de texte qui déborde, rien sous y = 475 (zone du numéro), pas de mot seul sur une ligne.
  Arrêter le serveur à la fin.
- **Langue** : français simple, phrases courtes, pas d'anglicismes inutiles.

## 7. Règles à ne pas enfreindre

- **N'inventer aucun chiffre.** Chaque nombre d'une slide vient du code, d'un fichier de mesure ou
  de `docs/donnees.md`. Si un chiffre manque, écrire « à mesurer » plutôt que d'estimer.
- **Mesures existantes** :
  - mesure de génération du 08/12, réalisée avec llama3.2:3b sur un portable sans GPU ;
    **3 cours** (dérivée, Newton, photosynthèse), 5 questions demandées par cours, soit 15 au total ;
  - mesure des formules du même jour : 44 formules, toutes rendues.

  Le modèle cible qwen2.5:7b n'a pas encore été mesuré : toujours le préciser.
- **Les jeux 1 et 3 sont obsolètes** : ne plus les citer.
- **Aucune donnée d'étudiant ni aucun jeu de données dans Git** : le dépôt est public.
- **Ne rien fusionner** sans l'accord d'Anisse ; pousser seulement sur `docs/audit-technique-generation`. Les PR #86 à #102 sont en relecture :
  pour lire le code, partir des branches de ces PR (`git fetch` puis `git switch <branche>`),
  car `develop` ne contient pas encore tout.
  - Branches utiles : `feature/generation-arriere-plan` (#101, la plus récente pour la génération),
    `feature/robustesse-deploiement` (#102), `feature/gen-07-corpus` (#100), `feature/generation-problemes`.

## 8. Quand tu as fini

Envoie à Anisse :
- les PNG D1 à D8 et leurs HTML ;
- `notes_orateur.md` ;
- la liste des points de la section 5 que tu as corrigés dans la présentation, et ceux qui restent ;
- toute incohérence trouvée entre le code et la présentation.
