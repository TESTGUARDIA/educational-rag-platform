# Avancement par jalon

Source : *TestGuardAI — Plan d'action par jalon* (30 oct. 2026). Mettre ce fichier à
jour dans la PR qui fait changer une exigence de statut (voir le modèle de PR).

Statuts : ⬜ à faire · 🟨 en cours · ✅ fait · ⛔ bloqué

Chaque exigence du CDC v2 a son issue GitHub (`ID : intitulé`, label du pôle, milestone du
jalon). Les PR y renvoient par « Refs #… », jamais par « Closes » : une issue n'est fermée,
à la main, que lorsque sa case « Preuve d'acceptation » est cochée avec le lien vers la
preuve. Les issues de J1 restent ouvertes jusqu'au test sur machine vierge (ENF-10) et à la
fusion de `develop` dans `main`.

## Sécuriser et organiser (30 oct. – 6 nov.)

| Tâche | Statut | Remarque |
|---|---|---|
| Révoquer les clés Google vues dans `main` et la branche génération | 🟨 | À confirmer : 2 clés (`AIzaSyCV…`, `AIzaSyBO…`) restent dans l'historique public, ignorées par gitleaks via `.gitleaksignore` |
| Renommer les branches en `feature/web-vanilla`, `feature/generation`, `feature/evaluation` | ✅ | Sauvegardes : tags `backup-*`, `archive/*` |
| Créer `develop`, protéger `main`, taguer `archive/netlify-v0` | 🟨 | Protections de branche à activer (étape 7) |
| Nettoyer le dépôt | ✅ | |
| CODEOWNERS, modèle de PR, CI pytest + gitleaks | ✅ | gitleaks en CLI (l'action exige une licence pour une organisation) |
| Milestones J1 à J5, une issue par exigence | ✅ | 03/12/2026 : 5 milestones, 5 labels `pôle:*`, 50 issues (#30 à #79, ENF-08 en deux issues) |
| `docs/` : CDC, état de l'art, avancement, traçabilité | 🟨 | CDC et état de l'art à déposer |
| Point tuteurs : J1 avec réserve, renégociations, Virna au §9, ENF-02 | ⬜ | |
| Demander les copies antérieures au 30/11/2022, réserver le GPU CRIStAL | ⬜ | |
| Trancher le versionnement des modèles (§8) | ✅ | Voir « Décisions » ci-dessous |

## J1 — Rattrapage (avant le 13 novembre) — ✅ atteint dans `develop`

Preuve attendue : un parcours complet upload, génération, réponse, puis note et score IA.

Génération via `src/api/rag.py`, correction et détection via `src/evaluation/projet-ia`,
branchées dans `src/web/back/services.py` (WEB-01, COR-01, DET-05).

| Tâche | Statut | Remarque |
|---|---|---|
| Fusionner `projet-ia` et le code de génération dans `develop` | ✅ | `feature/j1-integration` fusionnée puis supprimée |
| `POST /devoirs/{id}/generer` et `POST /soumissions/{sid}/corriger-auto` | ✅ | |
| Brancher `predire_depuis_fichier` dans `/soumissions` et `/analyser-ia` (seuil du modèle, `non_analysé`) | ✅ | |
| Brancher `evaluer_reponse` et `ingest_and_generate_questions` (+ `nb_questions`) | ✅ | |
| Aligner `/stats` et les badges sur le seuil du modèle | ✅ | |
| `Dockerfile.api`, `requirements.txt`, `.env.example`, retirer `random` | ✅ | |
| `docker compose up` sur une machine vierge (ENF-10) | ⬜ | |

## J2 — Sécurité et données (30 novembre)

| Tâche | Statut |
|---|---|
| Collecte des copies et génération IA appariée en français (chemin critique) | 🟨 Corpus français prêt : jeu 9, 145 884 textes (72 942 humains d'avant 2022, 72 942 IA de 128 modèles), voir `docs/donnees.md`. Copies réelles (≥ 300) : en attente du tuteur |
| WEB-02 : rôle administrateur (comptes, rôles, suppression sur demande, stockage) | 🟨 PR `feature/role-admin` |
| WEB-02 : tests pytest des trois critères d'acceptation | 🟨 `tests/test_web02_roles.py`, 50 tests verts |
| WEB-02 : httpOnly et PKCE, ou retirer l'affirmation | ⬜ |
| DET-02 : corpus français, filtres §8, splits par groupe, fiche descriptive | 🟨 Outils prêts (PR `feature/corpus-fr-outils`, `src/data/corpus_fr/construire.py`) ; données à collecter (≥ 10 000 textes ; dont ≥ 300 copies réelles avant le 30/11/2022, objectif validé par le client le 17/11 à la place des 1 000 du CDC §8) |
| Jeu annoté de correction : ≥ 300 réponses sur 30 questions, double notation 20 % | ⬜ Lancement semaine du 1/12 (Juliette Bros, avec Nina Schlienger et Raphaël Johnson) |
| ENF-02 : anonymisation (NER spaCy) avant stockage | 🟨 PR `feature/anonymisation` : branchée dans `POST /soumissions`, voir `docs/anonymisation.md`. Rappel à mesurer sur de vraies copies annotées |
| ENF-03 : mots de passe de démonstration, gitleaks vert | 🟨 PR `fix/mots-de-passe-demo` : comptes de démo seulement avec `DEMO_SEED=1` + `DEMO_PASSWORD` |

## J3 — Modèles (18 décembre)

| Tâche | Statut |
|---|---|
| GEN-07, GEN-08 : prototype de génération de problèmes sur `feature/generation-problemes`, intégration prévue en J3 | 🟨 |
| GEN-07 : dataset Q/R, taux de rejet, ≥ 5 % relus à la main | ⬜ |
| GEN-08 : LoRA / QLoRA sur le GPU CRIStAL, acceptation vs modèle de base | ⬜ |
| DET-04, DET-06, DET-07 : modèle français, AUROC hors distribution, FP ≤ 1 %, branché dans l'API | ⬜ |
| COR-05 : `poids_calibres.json` calibré et versionné, QWK ≥ 0,70 | ⬜ |
| Exigences sans jalon (ING-02/03/05, GEN-01/02/03, COR-02/03/04/06/07, DET-01/03/08) : mesurer | ⬜ |
| Rapport technique (en parallèle) | ⬜ |

## J4 — Interface complète (8 janvier)

| Tâche | Statut |
|---|---|
| GEN-04 : relire, modifier, supprimer, régénérer une question avant publication | ⬜ |
| WEB-03 : parcours bout en bout avec de vraies données | ⬜ |
| WEB-05, ENF-07, DET-05 : filtre par alerte, sous-scores, phrases suspectes surlignées | ⬜ |
| ENF-05 : accessibilité (skip link, focus, contrastes, Lighthouse, clavier) | ⬜ |
| WEB-04 : test avec 5 personnes chronométrées | ⬜ |
| ENF-06 : Chrome, Firefox, Safari, Edge, 360 px | ⬜ |
| Gel des fonctionnalités | ⬜ |

## J5 — Recette et soutenance (fin janvier)

| Tâche | Statut |
|---|---|
| ENF-04, 08, 09, 11, 12, 13 | ⬜ |
| Recette critère par critère, procès-verbal signé | ⬜ |
| Livrables §12 : rapport, OpenAPI, guide utilisateur, état de l'art, fiches datasets, démo | ⬜ |
| Répétition de soutenance | ⬜ |
| Fusion `develop` → `main`, tag `J5-recette` | ⬜ |

## Décisions

### Versionnement des modèles (CDC §8) — 7 nov. 2026

Les poids des modèles (`.pkl`, poids LoRA…) ne sont plus suivis par Git. Ils sont publiés
en **Release GitHub** (une release par modèle et par version, ex. `modele-detection-en-v1`,
`modele-detection-fr-v1`) et téléchargés à l'installation par
`scripts/telecharger_modeles.py`, qui vérifie leur empreinte SHA-256 (liste dans
`scripts/modeles.json`). Les petits fichiers lisibles (génomes, rapports d'entraînement,
`poids_calibres.json`) restent dans Git.

Pour publier un nouveau modèle : créer la release, y joindre le fichier, puis mettre à jour
`scripts/modeles.json` (URL + SHA-256) dans une PR.
