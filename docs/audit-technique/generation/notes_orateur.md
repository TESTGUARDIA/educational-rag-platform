# Notes de l'orateur : schémas B, C, D1 à D8, E et F (pôle Génération)

Préparé pour l'audit technique du 17/12. Chaque diapositive a un fichier HTML (source) et
une capture PNG de 1600 × 900 (échelle ×2) dans ce dossier. Les chiffres viennent du code,
des mesures du 08/12 ou de `docs/donnees.md` ; ce qui n'est pas mesuré est écrit « à mesurer ».

Branches lues :

- `feature/generation-arriere-plan` (PR #101), qui contient aussi les PR précédentes du pôle ;
- `feature/robustesse-deploiement` (PR #102) ;
- `feature/gen-03` (PR #94) ;
- `feature/generation-problemes`.

## Place des schémas dans la présentation

Numérotation de la présentation au 16/12, après la réorganisation du plan (65 diapositives).
La grille d'audit (diapo 41) renvoie à ces numéros.

| Schéma | Titre affiché sur la diapo | Diapo | Partie |
|---|---|---|---|
| A · Pipeline de génération | Pôle Génération : du cours aux questions | 15 | corps |
| B · Entonnoir des contrôles | Pôle Génération : les contrôles | 16 | corps |
| D1 · Architecture de déploiement | Pôle Génération : le déploiement | 52 | annexe |
| D2 · Séquence « Générer » | Pôle Génération : le clic « Générer » | 53 | annexe |
| D3 · Le moteur de génération | Pôle Génération : le moteur | 54 | annexe |
| D4 · Lire le cours PDF | Pôle Génération : lire le cours PDF | 55 | annexe |
| D5 · Le modèle de données | Pôle Génération : le modèle de données | 56 | annexe |
| D6 · Les choix techniques | Pôle Génération : les briques choisies | 57 | annexe |
| D7 · Qualité et robustesse | Pôle Génération : la qualité | 58 | annexe |
| D8 · Prototype de problèmes de maths | Pôle Génération : les problèmes de maths | 59 | annexe |
| C · GEN-07 et GEN-08 | Pôle Génération : GEN-07 et GEN-08 | 60 | annexe |
| E · Démarche itérative | Pôle Génération : essayer, mesurer, corriger | 61 | annexe |
| F · Compromis qualité / temps | Pôle Génération : qualité contre temps | 62 | annexe |

Les notes de A (diapo 15) sont celles de la présentation, écrites avant ces schémas. B et C
ont leurs notes juste après ; D1 à D8 suivent. Les mêmes textes sont dans les notes de
l'orateur de la présentation.

---

## B : Ce que les contrôles automatiques arrêtent, diapo 16 (`B_entonnoir_controles`)

**Notes de l'orateur**

Mesure du 8 décembre sur 3 cours (la dérivée, les lois de Newton, la photosynthèse),
5 questions demandées par cours. Le modèle a proposé 29 questions. 13 ont été écartées (45 %)
parce que le passage cité est introuvable dans le cours, puis 3 au-delà du nombre demandé.
Restent 13 questions gardées sur 15 demandées (87 %), avec 11 sources exactes et 2 approchées.
Le schéma JSON imposé donne 17 réponses valides sur 17 du premier coup, 8 thèmes sur 9 sont
couverts et 44 formules LaTeX sur 44 sont rendues. Il faut environ 2 minutes par question
gardée, sur processeur.

Ce qu'on en tire : sans le contrôle GEN-02, près d'une question sur deux citerait un passage
absent du cours.

Mesure faite avec llama3.2:3b sur un portable sans GPU : ce sont des ordres de grandeur.
qwen2.5:7b, puis le modèle ajusté, seront mesurés de la même façon sur GPU.

## C : GEN-07 et GEN-08, diapo 60 (`C_distillation_gen07_gen08`)

**Notes de l'orateur**

Feuille de route GEN-07 et GEN-08, état au 16 décembre.

GEN-07 : un grand modèle « enseignant », qwen3:30b-a3b, génère questions, réponses et passages
cités à partir d'un corpus de 143 cours libres de droits (8 domaines, 4 292 sections). Les
mêmes contrôles que le site filtrent le résultat. Objectif : au moins 10 000 paires, 5 % relus
à la main, découpage 80/10/10 par cours. Le corpus est prêt et les filtres sont codés ; le
modèle enseignant attend le GPU, et le lancement prend environ 20 h.

GEN-08 : ajustement QLoRA de Qwen2.5-7B-Instruct, poids en 4 bits, adaptateurs r = 16, ce qui
tient dans 8 Go de mémoire GPU. Le modèle est ensuite importé dans Ollama sous le nom
testguard-gen08, utilisable par le site sans changer le code, puis comparé à l'aveugle à
qwen2.5:7b sur au moins 50 productions.

Calcul : le serveur indi de CRIStAL n'a pas de GPU ; l'entraînement se fera sur la RTX 5060
d'un membre, avec Kaggle en secours.

---

## D1 : Architecture de déploiement, diapo 52 (`D1_architecture_deploiement`)

**Notes de l'orateur**

Le site tourne dans deux conteneurs Docker : Nginx, qui sert la page et relaie les appels
`/api/`, et l'API FastAPI, qui n'est pas exposée directement. Le modèle de langage tourne
dans Ollama, sur la machine hôte, avec qwen2.5:7b ; aucun cours ni aucune copie ne part vers
un service extérieur (ENF-01). Les données vivent dans trois volumes : la base SQLite, les
PDF déposés et le cache des modèles Hugging Face (≈ 3 Go), donc un redémarrage ne perd rien.
La PR #102 ajoute un conteneur Ollama optionnel (profil « ollama ») pour une machine qui
n'a pas Ollama installé.

**Fichiers du code**

| Élément | Fichier |
|---|---|
| Conteneurs, volumes, ports | `docker-compose.yml` |
| Image de l'API (Tesseract, PyTorch CPU, modèles spaCy) | `Dockerfile.api` |
| Image du site | `Dockerfile.frontend` |
| Relais `/api/`, 25 Mo, 600 s, résolution DNS | `nginx.conf` |
| Modèle et adresse d'Ollama | `.env.example` (`OLLAMA_MODEL`, `OLLAMA_BASE_URL`) |
| Conteneur Ollama optionnel (PR #102) | `docker-compose.yml` (profil `ollama`), `docker-compose.gpu.yml` |
| Téléchargement et empreinte SHA-256 des poids | `scripts/telecharger_modeles.py`, `scripts/modeles.json` |

## D2 : Séquence « Générer », diapo 53 (`D2_sequence_generer`)

**Notes de l'orateur**

Quand l'enseignant clique « Générer », l'API contrôle le PDF et le devoir, enregistre le
document et une ligne `Generation` « en_attente », puis répond tout de suite par un `202` avec
l'identifiant de la génération. La génération tourne ensuite en tâche de fond. Elle appelle
le modèle section par section, ce qui prend plusieurs minutes. Pendant ce temps, le navigateur
demande l'état toutes les 3 secondes. Si Ollama est injoignable, la génération passe
en « erreur » avec un message clair, sans erreur 500. Si le serveur redémarre, une génération
restée « en_cours » passe en « erreur » et l'enseignant peut la relancer.

**Fichiers du code**

| Élément | Fichier |
|---|---|
| Route `POST /devoirs/{id}/generer`, paramètre `arriere_plan` | `src/web/back/main.py` |
| Tâche de fond, table `Generation`, `GET /generations/{gid}` | `src/web/back/main.py` |
| Historique `GET /devoirs/{id}/generations` | `src/web/back/main.py` |
| Interrogation toutes les 3 s, affichage pour relecture | `src/web/index.html` |
| Génération elle-même | `src/api/rag.py` |
| Tests | `tests/test_generation_arriere_plan.py` (10 tests) |

## D3 : Le moteur de génération, diapo 54 (`D3_moteur_generation`)

**Notes de l'orateur**

Le moteur ne fait pas de recherche dans le cours : il couvre tout le cours, section par
section, en sections de 1 800 caractères au plus qui suivent les titres. BERTopic repère les
thèmes du cours (8 au plus), et chaque thème reçoit au moins une question, placée dans la
section où il pèse le plus. Pour chaque section, le modèle reçoit une consigne dans la langue
du cours et doit répondre selon un schéma JSON imposé, à température 0,2. Ensuite viennent
les contrôles automatiques : la source doit être une citation retrouvée dans la section, et
les doublons (similarité ≥ 0,85) sont retirés. Si la réponse est illisible, le modèle est
relancé une fois, à température 0,7.

**Fichiers du code**

| Élément | Fichier |
|---|---|
| Découpage (`decouper_sections`), consigne (`_build_prompt`) | `src/api/rag.py` |
| Appel (`_demander`, `_llm`, `schema_questions`), lecture (`_parse_model_response`) | `src/api/rag.py` |
| Contrôles (`_valider`, `verifier_source`), doublons (`_sans_doublons`) | `src/api/rag.py` |
| Bloom et difficulté (repli sur le verbe) | `src/api/rag.py` (`BLOOM`, `DIFFICULTES`, `_VERBES_BLOOM`) |
| Thèmes (`detecter_themes`) et répartition | `src/api/themes.py`, `rag.repartir_par_themes` |
| Réglages | `.env.example` (`SECTION_CHAR_SIZE`, `OLLAMA_NUM_CTX`, `NUM_QUESTIONS`) |
| Tests | `tests/test_generation_controles.py` (18), `tests/test_generation_parsing.py` (13), `tests/test_gen05_niveaux.py` (20), `tests/test_gen06_themes.py` (14) |

## D4 : Lire le cours PDF, diapo 55 (`D4_extraction_pdf`)

**Notes de l'orateur**

Le modèle ne voit jamais le PDF : il reçoit un texte nettoyé et structuré en Markdown. À
l'import, le fichier passe six contrôles : vraie signature PDF, 20 Mo et 300 pages au plus,
pas de mot de passe, et un PDF tout en image est refusé si l'OCR n'est pas installé. Chaque
page est lue avec la taille de police de chaque ligne, ce qui permet de retrouver les titres.
Une page numérisée passe par Tesseract, en français et en anglais. La langue est détectée en
comptant les mots-outils : 100 % de réussite sur 500 extraits, pour une cible de 98 %. La
limite connue concerne les formules des cours rédigés sous Word ; elle est traitée par le
prototype du schéma D8 (diapo 59).

**Fichiers du code**

| Élément | Fichier |
|---|---|
| Contrôles à l'import (`verifier_pdf`) | `src/api/extraction.py` |
| Extraction, OCR, titres, nettoyage (`extraire_texte`) | `src/api/extraction.py` |
| Langue (`detecter_langue`) et lemmes (`lemmes`) | `src/api/nlp.py` |
| Installation de Tesseract et des modèles spaCy | `Dockerfile.api` |
| Mesure de la langue | `scripts/mesurer_langue.py` |
| Tests | `tests/test_extraction_pdf.py` (12), `tests/test_ing04_05.py` (29) |

## D5 : Le modèle de données, diapo 56 (`D5_modele_donnees`)

**Notes de l'orateur**

Les données sont dans SQLite, sans ORM : les tables sont créées au démarrage de l'API et les
colonnes nouvelles sont ajoutées par migration, sans perdre les bases existantes. Un devoir a
plusieurs questions ; chaque question garde sa source dans le cours, son niveau de Bloom et
sa difficulté. La table `Generation`, ajoutée par la PR #101, suit chaque demande : statut,
nombre demandé et obtenu, message d'erreur et trois dates, donc la durée réelle. Un devoir
reste en brouillon (`publie = 0`) tant que l'enseignant n'a pas relu et publié ses questions
(GEN-04).

**Fichiers du code**

| Élément | Fichier |
|---|---|
| Création des tables et migrations (`init_db`) | `src/web/back/main.py` |
| Écriture des questions générées (numérotées à la suite des existantes) | `src/web/back/main.py` |
| Colonne `publie` et relecture (GEN-04, PR #89) | `src/web/back/main.py`, `src/web/index.html` |

## D6 : Les choix techniques, diapo 57 (`D6_choix_techniques`)

**Notes de l'orateur**

Chaque brique a été choisie pour tourner sur le serveur de l'école, sans GPU et sans service
extérieur. Ollama permet de changer de modèle avec une seule variable. Le schéma JSON imposé
au modèle a donné 17 réponses lisibles sur 17 du premier coup lors de la mesure du 08/12.
Pour les thèmes, on garde BERTopic mais avec un k-moyennes, parce qu'un cours n'a que
quelques dizaines de paragraphes et qu'UMAP et HDBSCAN y sont instables. Point de vigilance :
le modèle par défaut écrit dans le code est llama3.1:8b, et c'est `.env.example` qui choisit
qwen2.5:7b. qwen2.5:7b n'a pas encore été mesuré.

**Fichiers du code**

| Élément | Fichier |
|---|---|
| Dépendances Python et leurs raisons | `requirements.txt` |
| Ollama, LangChain, découpage | `src/api/rag.py` |
| BERTopic, k-moyennes, modèle de phrases | `src/api/themes.py` |
| spaCy | `src/api/nlp.py` |
| PyMuPDF, Tesseract | `src/api/extraction.py`, `Dockerfile.api` |
| FastAPI, SQLite, JWT, bcrypt | `src/web/back/main.py` |
| KaTeX 0.16.47 embarqué | `src/web/index.html` (PR #94) |
| PyTorch CPU, images | `Dockerfile.api`, `Dockerfile.frontend`, `docker-compose.yml` |

## D7 : Qualité et robustesse, diapo 58 (`D7_qualite_robustesse`)

**Notes de l'orateur**

La branche de la PR #101 compte 208 tests automatiques, dont 116 pour la génération et la
lecture du cours. À chaque envoi de code, GitHub lance les tests et gitleaks, qui cherche des
secrets dans tout l'historique. Lancés le 16/12 sur un poste sans GPU, les tests donnent
198 réussis, 9 sautés parce que des dépendances lourdes manquent, et 1 échec : un test de
lemme qui doit être sauté quand spaCy n'a pas son modèle. Le correctif est déjà poussé
(PR #103, branche `fix/test-lemmes-sans-spacy`). La branche robustesse
(PR #102) passe ses 119 tests. Elle ajoute `/sante`, les healthchecks Docker et des journaux
bornés. Ainsi, le site reste disponible même quand le modèle est arrêté.

**Fichiers du code**

| Élément | Fichier |
|---|---|
| Intégration continue (pytest, gitleaks) | `.github/workflows/ci.yml`, `.gitleaksignore` |
| Tests | `tests/` (12 fichiers sur la PR #101) |
| Test en échec, corrigé par la PR #103 (`fix/test-lemmes-sans-spacy`) | `tests/test_gen06_themes.py::test_lemmes_des_mots_de_trois_lettres_au_moins` |
| Scripts de mesure | `scripts/mesurer_generation.py`, `scripts/mesurer_langue.py`, `scripts/accord_gen05.py`, `scripts/mesurer_formules.py` (PR #94) |
| `GET /sante` (PR #102) | `src/web/back/main.py` (`sante`) |
| Healthchecks, journaux, profil Ollama (PR #102) | `docker-compose.yml`, `docker-compose.gpu.yml` |
| Résolution DNS toutes les 10 s (PR #102) | `nginx.conf` |

## D8 : Prototype de problèmes de maths, diapo 59 (`D8_prototype_problemes`)

**Notes de l'orateur**

Au-delà des questions de cours, le pôle prépare la génération d'un problème en plusieurs
questions, avec corrigé et barème. Ce n'est pas encore branché au site : c'est un banc
d'essai. Le cours est lu page par page en image par un modèle de vision, parce que la couche
texte des cours Word abîme les formules. Le modèle rédige le problème en déclarant chaque
résultat du corrigé sous forme d'expression ; SymPy et mpmath recalculent ces résultats pour
plusieurs valeurs de n, et aucun code venant du modèle n'est exécuté. Le banc compare
5 configurations sur 8 cas de test, notées à l'aveugle par un enseignant. Ses résultats sont
encore à mesurer : il faut une carte graphique.

**Fichiers du code**

| Élément | Fichier (branche `feature/generation-problemes`) |
|---|---|
| Lecture par vision, cache par page | `src/generation/problemes/extraction.py`, `ollama.py` |
| Fiches de notions | `src/generation/problemes/analyse.py` |
| Plan, rédaction, résolution indépendante, correction, relecture | `src/generation/problemes/generation.py` |
| Vérification numérique (liste blanche, 30 chiffres) | `src/generation/problemes/verification.py` |
| Ligne de commande | `src/generation/problemes/__main__.py`, `README.md` |
| Banc de mesure (cas, configurations, grille) | `src/generation/banc/` (`cas.json`, `configs.json`, `GRILLE.md`, `LANCER_SUR_PC_GPU.md`) |

---

## E : Essayer, mesurer, corriger, diapo 61 (`E_demarche_iterative`)

Notre démarche est itérative : on essaie un réglage sur les mêmes cours, on le mesure, puis on
le garde ou on le défait.

1. En mars, la génération appelait gpt-4o-mini, puis Gemini, avec une recherche par
   similarité (Chroma, 4 extraits). Le cours partait chez un tiers, ce que le cahier des
   charges interdit (ENF-01). En juin, tout passe en local avec Ollama, au prix d'un modèle
   plus petit et plus lent.
2. Le modèle ne recevait que les 10 premiers extraits de 1 000 caractères : une partie du
   cours n'était jamais interrogée. On l'a remplacé par une requête par section de
   1 800 caractères, sur tout le cours, sans recherche par similarité.
3. En novembre, pour itérer vite, on a développé avec llama3.2:3b sur le processeur d'un
   portable. Il recopiait l'exemple du prompt (une intégration par parties dans un cours de
   photosynthèse), renvoyait du JSON mal formé et générait 4 questions pour 2 demandées ;
   une génération a bouclé 30 minutes. Exemple retiré, sorties bornées, nombre de questions
   limité par section.
4. En décembre : schéma JSON imposé, température de 0,7 à 0,2, source comparée au texte du
   cours. Résultat : 17 JSON valides sur 17, mais 13 questions sur 29 écartées parce que le
   passage cité est introuvable. On demande donc une question de plus par section.
5. La consigne plus longue du niveau de Bloom (GEN-05) a fait boucler une section : 800 et
   870 s au lieu de 115 et 259 s. Relancée à la même température, elle rebouclait à
   l'identique : la relance se fait maintenant à 0,7, et la longueur de chaque champ est
   bornée par le schéma.

Prochaine étape : refaire la même mesure avec qwen2.5:7b sur GPU, puis avec le modèle ajusté.

Méthodes de raisonnement (à dire à l'oral, plus affichées sur la diapo) : l'ensemble suit une démarche
expérimentale, sur les mêmes cours et avec le même script de mesure. Étapes 1 et 2 :
déduction, à partir d'une exigence (ENF-01 exclut tout service en ligne) ou d'un calcul
simple (10 extraits de 1 000 caractères, c'est 10 000 caractères au plus, moins qu'un cours
entier). Étape 3 : essai-erreur, un petit modèle rapide fait apparaître les défauts tôt.
Étape 4 : hypothético-déductif, l'hypothèse « un LLM peut inventer une source » est testée en
comparant chaque source au texte du cours (13 questions sur 29 écartées). Étape 5 :
abduction, on remonte du symptôme (un JSON tronqué après 800 s) à la cause la plus probable
(une boucle dans le champ « raisonnement »), puis on la vérifie en relançant à 0,7.

| Étape | Source |
|---|---|
| 1 | commits `71c572e` (OpenAI, Chroma, k = 4), `03caa33` (Gemini), `11918db` et `6aff86d` (Ollama, Chroma retiré) |
| 2 | `11918db^:src/api/rag.py` (`chunks[:10]`, 1 000 caractères), puis `11918db` (sections de 1 800) |
| 3 | commits `fee2bbe` (exemple recopié), `16eded1` (JSON mal formé), `db5988d` (4 pour 2), `5285041` (boucle de 30 min) |
| 4 | commit `96f9fad` ; mesure du 08/12 (`scripts/mesurer_generation.py`, diapo 16) |
| 5 | commits `9dce842` (800 et 870 s, relance à 0,7) et `671c232` (champs bornés) |

## F : Qualité contre temps, diapo 62 (`F_compromis_qualite_temps`)

Chaque réglage a un prix. Notre règle : la fidélité au cours passe avant le nombre de
questions et avant la vitesse. Le modèle local de 7 milliards protège les cours, mais il
demande un GPU : avec le 3 B sur processeur, il faut environ 2 minutes par question gardée,
et le 7 B reste à mesurer. Une requête par section couvre tout le cours, mais multiplie les
appels. Le contrôle des sources écarte toute question inventée, au prix de questions jetées
(13 sur 29 avec le 3 B) : on demande donc une question de plus par section. Le schéma JSON
rend les réponses lisibles du premier coup, mais un format strict peut gêner le raisonnement
(Tam et al., 2024) ; c'est pourquoi le champ « raisonnement » vient avant la réponse, et le
LaTeX abîmé par la grammaire est réparé. Une température basse donne moins d'inventions,
mais aussi moins de variété. Les sorties bornées évitent les boucles, mais couperaient une
réponse très longue. La tâche de fond rend la main tout de suite, mais il faut suivre l'état
de la génération. Enfin, QLoRA en 4 bits fait tenir l'ajustement dans les 8 Go de la
RTX 5060, avec des poids moins précis qu'en 16 bits.

Méthode : arbitrage coût / bénéfice avec une priorité fixe (fidélité au cours, puis nombre de
questions, puis vitesse). La colonne « Fondé sur » dit d'où vient chaque décision : une
exigence du cahier des charges (ENF-01, ING-02, ENF-04), une mesure (08/12), la littérature
(Tam et al., 2024), une expérience (boucle de 800 et 870 s), un diagnostic (génération de
30 min) ou une contrainte matérielle (8 Go de mémoire GPU).

| Ligne | Source |
|---|---|
| Modèle local, ≈ 2 min par question | ENF-01 ; mesure du 08/12 (diapo 16) |
| Requête par section, 8 thèmes sur 9 | `src/api/rag.py` (`decouper_sections`) ; mesure du 08/12 |
| Source vérifiée, une question de plus | commit `96f9fad` ; mesure du 08/12 (13 sur 29 écartées) |
| Schéma JSON, LaTeX réparé | commits `96f9fad`, `5285041` ; Tam et al. (2024), `docs/etat-de-l-art-generation.md` |
| Température 0,2, relance à 0,7 | `rag.py` (`OLLAMA_TEMPERATURE`, `TEMPERATURE_RELANCE`) ; commit `9dce842` |
| Sorties bornées | `rag.py` (`num_predict = 600 × n + 400`) ; commit `5285041` |
| Tâche de fond | commit `21b8309` (PR #101) |
| QLoRA 4 bits, r = 16, ≈ 20 h | `docs/plan-gen08.md` (branche `feature/gen-07`) ; diapo 60 |
