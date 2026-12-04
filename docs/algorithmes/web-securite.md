# Fiche algorithme — Plateforme web et sécurité (pôle Web)

> Premier jet rédigé à partir du code de `develop` (commit `ba54a3f`), pour l'audit blanc du
> 10/12. Les éléments de J2 encore en relecture (PR ouvertes) sont signalés.
> **À relire et corriger par le pôle Web.**

## 1. Rôle

Relier les trois briques IA (génération, correction, détection) dans une application
utilisable par les enseignants et les étudiants, avec authentification, rôles et protection
des données.
Exigences : WEB-01 à WEB-05, ENF-01 à ENF-13.

## 2. Architecture

```mermaid
flowchart LR
    N[Navigateur<br/>index.html] -- HTTP :80 --> X[Nginx<br/>conteneur frontend]
    X -- /api/ --> A[FastAPI<br/>conteneur api :8000]
    A --> DB[(SQLite<br/>volume testguardai_db)]
    A --> U[(PDF déposés<br/>volume testguardai_uploads)]
    A -- services.py --> G[Génération<br/>src/api/rag.py]
    A -- services.py --> E[Correction et détection<br/>projet_ia]
    G -- HTTP local --> O[Ollama<br/>machine hôte :11434]
    E --> HF[(Modèles Hugging Face<br/>volume testguardai_hf_cache)]
```

## 3. Fonctionnement pas à pas

**Orchestration** (`docker-compose.yml`) : 2 conteneurs.
- `frontend` : Nginx sert `src/web/index.html` et relaie `/api/` vers `api:8000`.
- `api` : n'est pas exposé à l'extérieur. Il démarre après un contrôle de santé (`/docs`).

Ollama tourne sur la machine hôte (GPU), joint par `host.docker.internal`.

**Branchements** (`src/web/back/services.py`) : le backend n'appelle les pôles que par trois
fonctions, `generer_questions`, `corriger_reponse` et `detecter_ia`. Les imports lourds
(PyTorch, transformers, spaCy) se font au premier appel. Un verrou empêche que deux analyses
chargent les modèles en même temps. Avec `PRECHARGER_MODELES=1`, ils sont chargés dès le
démarrage, dans un thread.

**Parcours** :
1. L'enseignant dépose un PDF. La génération crée les questions (`POST /devoirs/{id}/generer`).
2. L'étudiant rend sa copie (`POST /soumissions`). La détection IA est lancée **en tâche de
   fond** (`BackgroundTasks`) : l'étudiant n'attend pas le modèle, et le rapport passe de
   `en_cours` à `analysé`, `non_analysé` ou `erreur`.
3. L'enseignant lance la correction (`/corriger-auto`), consulte le score IA comparé au
   **seuil du modèle**, et valide la note (`/noter`).

**Authentification** (`main.py`) :
- login par e-mail et mot de passe (`OAuth2PasswordRequestForm`), mots de passe **hachés bcrypt** ;
- **jeton d'accès JWT HS256 de 15 min** et **refresh token de 7 jours**, renvoyés en JSON.
  Le type de jeton (`access` / `refresh`) est vérifié : un refresh token ne vaut pas jeton d'accès ;
- `JWT_SECRET` obligatoire au démarrage ; CORS limité à `ALLOWED_ORIGINS` (`http://localhost:3000` par défaut).

**Rôles** : `teacher` et `student` dans `develop`. **En relecture (PR `feature/role-admin`)** :
- rôle `admin` (comptes, rôles, suppression des données sur demande, supervision du stockage) ;
- dépendance `exiger_role()` sur chaque route, avec le rôle relu en base à chaque requête ;
- 50 tests d'acceptation de WEB-02.

**Données** :
- dépôt de PDF : vérification des octets d'en-tête `%PDF` (pas seulement l'extension),
  20 Mo maximum, nom de fichier aléatoire (`uuid4`) ;
- **en relecture (PR `feature/anonymisation`)** : copies anonymisées avant stockage (ENF-02),
  voir `docs/anonymisation.md`.

**Poids des modèles** : ils ne sont pas dans Git. `scripts/telecharger_modeles.py` les
télécharge depuis la Release GitHub et **vérifie leur SHA-256** avant de remplacer le
fichier (`scripts/modeles.json`).

**Chaîne de contrôle** : CI GitHub avec gitleaks (historique complet) et pytest à chaque push
et chaque PR. Relecture des PR par un autre pôle (CODEOWNERS).

## 4. Paramètres importants

| Paramètre | Valeur | Où |
|---|---|---|
| Jeton d'accès / refresh | 15 min / 7 jours, HS256 | `main.py` |
| Taille maximale d'un PDF | 20 Mo, 10 fichiers par envoi | `main.py` |
| Questions par génération | 1 à 30 | `main.py` |
| Seuil IA par défaut (anciens rapports sans seuil) | 0,5 | `main.py` |
| Base | SQLite, `DB_PATH` | `.env` |
| Comptes de démo | aujourd'hui créés d'office avec un mot de passe fixe ; **en relecture** : seulement avec `DEMO_SEED=1` et `DEMO_PASSWORD` (ENF-03) | `main.py` |

## 5. Résultats mesurés

- Tests du backend : `tests/` (28 tests dans `develop`, 125 avec les PR de J2 en relecture),
  tous verts, avec des modèles simulés.
- `docker compose up` sur une machine vierge (ENF-10) : **non vérifié** (réserve de J1).
- Revue ENF-01 : statique, conforme (`docs/revue-enf01.md`) ; trafic réseau non mesuré.
- Accessibilité (ENF-05), navigateurs (ENF-06), test utilisateurs (WEB-04) : non mesurés (J4).

## 6. Limites connues

- Les refresh tokens ne sont ni stockés ni révocables (pas de liste noire) : un refresh volé
  reste valable 7 jours, sauf si le compte est supprimé (pris en compte dans la PR admin).
- Les jetons sont conservés en mémoire JavaScript : pas de cookie `HttpOnly` (variante proposée,
  à coordonner avec la migration React).
- Pas de limitation du nombre d'essais de connexion.
- La génération et la correction sont synchrones : une requête peut durer plusieurs minutes.
- SQLite convient à une démonstration, pas à un usage simultané par de nombreux utilisateurs.
- Un enseignant peut noter ou analyser n'importe quelle copie, même hors de ses devoirs.
- Google Fonts est chargé depuis Google (question RGPD, voir `docs/revue-enf01.md`).

## 7. Questions à valider par le pôle

1. Faut-il limiter les essais de connexion avant la recette ?
2. Faut-il restreindre chaque enseignant à ses propres devoirs ?
3. Faut-il passer les refresh tokens en cookie `HttpOnly`, maintenant ou avec React ?
4. Quelle machine et quelle procédure pour le test sur machine vierge (ENF-10) ?
