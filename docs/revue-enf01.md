# Revue ENF-01 : aucune API d'IA externe

| | |
|---|---|
| **Date** | 30 novembre 2026 |
| **Version revue** | `develop` au commit `ba54a3f`, recherche refaite le 8 décembre 2026 sur `a8485a5` (après les fusions J2) : mêmes fichiers, aucun nouveau résultat |
| **Méthode** | Revue statique du code (recherche par motifs), puis classement manuel de chaque résultat |
| **Reste à faire** | Revue du trafic réseau en lançant la plateforme (à faire par l'équipe, voir § 5) |

## 1. Exigence

ENF-01 : aucun appel à une IA tierce. Génération, correction et détection tournent en local
(Ollama, modèles Hugging Face téléchargés).

## 2. Méthode

Recherche dans tout le dépôt (Python, JavaScript, HTML, Dockerfiles, `docker-compose.yml`,
`nginx.conf`, CI). Il n'y a aucun notebook. Les fichiers JSON de résultats, les journaux de
construction des datasets et la documentation Markdown sont exclus de la recherche.

```bash
# Appels réseau
git grep -n -i -E 'requests\.|import requests|httpx|urllib|fetch\(|axios|XMLHttpRequest|websocket' origin/develop
# Services d'IA et clés
git grep -n -i -E 'openai|anthropic|gemini|generativelanguage|googleapis|huggingface\.co|inference|api_key|cohere|mistral\.ai|replicate' origin/develop
# Toutes les URL, puis les téléchargements de modèles
git grep -n -i -E 'https?://' origin/develop
git grep -n -E 'from_pretrained|SentenceTransformer\(|pipeline\(|snapshot_download|hf_hub' origin/develop
# Télémétrie, traçage, e-mail et sockets (ajouté en relecture, 08/12) : aucun résultat dans le code
git grep -n -i -E 'telemetry|posthog|sentry|langsmith|LANGCHAIN_TRACING|smtplib|socket' origin/develop
```

Les motifs `cohere` (38 résultats) et `inference` sont des faux positifs : `use_coherence`,
`coherence_depuis_embeddings`… dans le code de détection.

## 3. Résultats

Classement : **local** (machine ou réseau Docker de la plateforme) · **téléchargement**
(fichiers publics récupérés, aucune donnée envoyée) · **externe avec données** (à supprimer).

| # | Où | Quoi | Classement |
|---|---|---|---|
| 1 | `src/web/index.html` (`apiFetch`, `/auth/login`) | Appels du frontend vers `/api` (proxy Nginx → `api:8000`) ou `localhost:8000` en développement | Local |
| 2 | `nginx.conf` | `proxy_pass http://api:8000/` | Local |
| 3 | `src/api/rag.py` | `ChatOllama`, `OLLAMA_BASE_URL` (par défaut `localhost:11434`, `host.docker.internal:11434` dans Docker) | Local, **sous réserve de configuration** (voir § 4) |
| 4 | `src/data/DatasetsClaude/generate_dataset2.py` | `requests.post` vers `http://localhost:11434/api/chat` (Ollama, `gemma4`). Outil hors plateforme. | Local |
| 5 | `projet_ia/common/models.py` | `from_pretrained` et `pipeline("zero-shot-classification")` : CamemBERT, RoBERTa, DeBERTa-v3, BART-MNLI, GPT-2, BLOOM-560m (`projet_ia/config.py`). L'inférence est locale. | Téléchargement au premier démarrage (cache `testguardai_hf_cache`) |
| 6 | `scripts/telecharger_modeles.py` | `urllib` : modèle de détection depuis la Release GitHub, avec vérification SHA-256 | Téléchargement |
| 7 | `Dockerfile.api` | `pip install torch` depuis `download.pytorch.org`, `spacy download` | Téléchargement, à la construction de l'image |
| 8 | `.github/workflows/ci.yml` | Téléchargement de gitleaks | Téléchargement, en CI uniquement |
| 9 | `src/web/index.html`, ligne 8 | **Google Fonts** (`fonts.googleapis.com`) : Montserrat et Bricolage Grotesque | **Externe, hors IA** : voir § 4 |
| 10 | `.gitleaksignore` | Mention des anciennes clés Gemini (historique Git) | Pas un appel. Clés révoquées, confirmé le 01/12/2026 ; **elles restent visibles dans l'historique Git public** (voir § 4) |

Aucun appel à OpenAI, Anthropic, Gemini, Cohere, Mistral, Replicate ni à une API
d'inférence hébergée n'a été trouvé dans le code.

## 4. Points d'attention

1. **Google Fonts** (n° 9). Ce n'est pas une IA, mais chaque visiteur envoie son adresse IP
   à Google, ce qui pose une question RGPD. **Proposition** : héberger Montserrat et
   Bricolage Grotesque dans `src/web/` (PR séparée `fix/polices-locales`). La même remarque
   vaut pour `src/web/react/` sur `feature/web-react`.
2. **`OLLAMA_BASE_URL` est configurable** (n° 3). Pointée vers un serveur Ollama distant,
   elle enverrait les cours à une machine tierce. **Proposition** : documenter dans
   `.env.example` qu'elle doit rester sur la machine de la plateforme.
3. **Hugging Face au démarrage** (n° 5). Les modèles sont seulement téléchargés : aucun texte
   n'est envoyé. Une fois le cache rempli, `transformers` peut encore contacter le Hub pour
   vérifier les versions. **Proposition** : définir `HF_HUB_OFFLINE=1` et
   `HF_HUB_DISABLE_TELEMETRY=1` dans l'image, une fois les modèles en cache.
4. **Jeux de données** (`src/data/DatasetsClaude/`). Texte du pôle Données (relecture du
   02/12) : les jeux 1 et 3 sont obsolètes et ne sont plus utilisés. Les jeux actuels (5, 6, 8
   et 9) sont construits par des scripts à partir de corpus publics déjà existants et de
   mémoires DUMAS : aucun texte n'a été produit en appelant une API d'IA externe. Le nom du
   dossier ne correspond pas à une génération par une IA externe.
5. **Anciennes clés Google** (n° 10). Elles ont été révoquées (confirmé le 01/12/2026) et ne
   donnent plus accès à rien, mais elles **restent dans l'historique Git**, qui est public :
   réécrire l'historique n'est pas prévu. Preuve de la révocation : capture de la console
   Google à déposer dans l'espace partagé du projet (jamais dans Git).

## 5. Conclusion

Selon cette revue statique, **ENF-01 est respectée par le code** : génération, correction et
détection s'exécutent localement. Les seuls échanges externes sont des téléchargements de
modèles et de dépendances, et le chargement de Google Fonts, qui n'est pas une IA (point RGPD
ouvert).

**Revue du trafic réseau en lançant la plateforme : à faire par l'équipe.** Lancer
`docker compose up`, faire un parcours complet (dépôt, génération, copie, correction,
détection), et relever les connexions sortantes du conteneur `api` et du navigateur (onglet
Réseau des outils de développement). Résultat attendu : uniquement `localhost`,
`host.docker.internal:11434`, Hugging Face au premier démarrage, et, tant que
`fix/polices-locales` n'est pas fusionnée, `fonts.googleapis.com` et `fonts.gstatic.com`
dans le navigateur (Google Fonts, point 1).

Le pôle Cybersécurité refera cette revue sur `develop` après les fusions J2, avant l'audit du
10/12.
