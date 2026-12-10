# Corpus de cours du dataset GEN-07

Liste : [`scripts/corpus_gen07.json`](../scripts/corpus_gen07.json), avec pour chaque cours le
titre, l'URL, le domaine, la langue, le niveau, la source et la licence.
Téléchargement : [`scripts/telecharger_corpus_gen07.py`](../scripts/telecharger_corpus_gen07.py),
dans `corpus/<domaine>/`, **hors Git**.

```bash
CORPUS_CONTACT=prenom.nom@univ.fr python scripts/telecharger_corpus_gen07.py
OLLAMA_MODEL=<enseignant> python scripts/dataset_gen07.py construire corpus/ --par-section 4 --sections-max 40
```

## Composition

**143 cours** :

- **Exo7** (université de Lille) : 27 cours de L1, 24 en maths et 3 en informatique
  (écriture binaire, cryptographie, calcul formel).
- **Wikipédia en français** : 96 articles sur les notions des programmes de lycée et de L1.
- **Wikipédia en anglais** : 20 articles. L'application accepte les cours anglais (ING-05) :
  le modèle ajusté ne doit pas perdre l'anglais.

Sections mesurées le 10/12/2026 avec le découpage de l'application
(`rag._sections_du_pdf`), sur les 143 PDF téléchargés (aucun échec) :

| Domaine | Cours FR | Cours EN | Sections (toutes) | Sections (plafond 40) | Part | Cours plafonnés |
|---|---|---|---|---|---|---|
| geographie | 10 | 0 | 560 | 354 | 8 % | 6 |
| histoire | 15 | 3 | 2 279 | 717 | 17 % | 15 |
| informatique | 14 | 3 | 460 | 410 | 10 % | 4 |
| maths | 24 | 4 | 702 | 687 | 16 % | 2 |
| philosophie | 11 | 0 | 579 | 346 | 8 % | 6 |
| physique_chimie | 20 | 4 | 776 | 678 | 16 % | 4 |
| ses | 12 | 2 | 614 | 421 | 10 % | 7 |
| svt | 17 | 4 | 1 066 | 679 | 16 % | 11 |
| **Total** | **123** | **20** | **7 036** | **4 292** | 100 % | 55 |

Médiane : 34 sections par cours. Le plus court en compte 7 (Exo7, fonctions usuelles), le
plus long 253 (Guerre d'Algérie).

## Pourquoi un plafond de 40 sections par cours

`dataset_gen07.py` interroge **toutes** les sections de chaque cours. Sans plafond :

- 7 036 sections, soit environ **39 h de GPU** à 20 s par appel, au lieu des 20 h prévues
  dans [`plan-gen08.md`](plan-gen08.md) ;
- l'histoire ferait **32 %** des sections, à cause de six articles de 150 à 250 sections
  (guerres mondiales, guerre froide, Shoah, guerre d'Algérie, révolution industrielle).

Avec `--sections-max 40` (valeur par défaut), un long cours est interrogé sur 40 sections
**réparties régulièrement sur tout le document**. On obtient 4 292 sections, proche des 4 000
du plan, et aucun domaine ne dépasse 17 %. L'application n'est pas concernée : elle ne passe
pas ce paramètre.

Volume attendu : 4 questions demandées par section, soit environ 17 000 questions. Le
dataset atteint 10 000 paires si **au moins 58 %** des questions passent les contrôles
(source vérifiée, schéma, doublons). Le taux réel sera dans `FICHE.md`. S'il est plus bas,
il faut relever `--par-section` ou ajouter des cours.

## Ce qui est exclu

- **Les cours du banc de mesure** (`scripts/cours_test.json`) : quatre cours Exo7 (intégrales,
  suites, dérivée, équations différentielles) et trois articles (photosynthèse, Révolution
  française, lois de Newton). GEN-08 compare le modèle ajusté au modèle de base sur des
  cours **absents de l'entraînement**. Les mêmes sujets en anglais (*Photosynthesis*,
  *French Revolution*) sont aussi écartés. Le script refuse une liste qui contient un cours
  du banc, et un test le vérifie.
- **Les pages d'homonymie et les articles trop courts** (moins de 15 ko de wikitexte),
  vérifiés avec l'API de Wikipédia au moment de constituer la liste.

## Licences

| Source | Licence | Conséquence |
|---|---|---|
| Exo7 | CC BY-NC-SA 3.0 FR | Usage non commercial ; partage dans les mêmes conditions |
| Wikipédia (FR, EN) | CC BY-SA 4.0 | Attribution ; partage dans les mêmes conditions |

Les PDF et le dataset qui en est tiré (`sortie_banc/dataset_gen07/`, qui contient des extraits
de cours) restent **hors du dépôt public**, comme les cours de test. Le manifeste garde la
source de chaque cours, et chaque paire garde son cours d'origine : l'attribution reste
possible.

Si le modèle ajusté est publié, ce sera sous des conditions compatibles avec ces licences
(non commercial, partage à l'identique). À trancher avec les tuteurs avant toute diffusion.

## Téléchargement

- **Wikipédia limite fortement les clients anonymes** : erreur 429 constatée pendant la
  vérification des titres. Il faut renseigner `CORPUS_CONTACT` (adresse ou page du projet),
  comme le demande la politique de Wikimedia. Le script attend 5 s entre deux fichiers
  (`--pause`) et respecte `Retry-After`.
- Un fichier déjà présent n'est pas retéléchargé : le script peut être interrompu et relancé.
- Essai du 10/12/2026 : **143/143 PDF**, 217 Mo, avec `--pause 6`, sans aucun 429.

## Avant de lancer sur le serveur GPU

1. Choisir le modèle enseignant avec le banc (`plan-gen08.md`).
2. Lancer `dataset_gen07.py construire` sur **un seul cours**, mesurer la durée par section
   et le taux de questions retenues, puis réserver le GPU en conséquence.
3. Ajouter les cours des enseignants volontaires, avec leur accord écrit, dans
   `corpus/<domaine>/`. Ils ne passent pas par ce manifeste.
