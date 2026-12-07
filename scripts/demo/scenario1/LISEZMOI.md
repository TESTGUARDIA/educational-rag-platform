# Scénario 1 : un examen, 30 copies, une seule copie en partie écrite par une IA

Données figées du scénario 1 de la recette (document *Scénarios de test*, tableau
« Préparation »). Préparées par le pôle Web avec le pôle Évaluation.

## Contenu

| Fichier | Contenu |
|---|---|
| `donnees.json` | Le devoir (5 questions en anglais, réponse attendue, 4 points chacune) et les 30 copies |
| `verite_terrain.json` | L'origine de chaque réponse (humaine ou IA) et la note humaine du jeu source, sur 5 |
| `../charger_scenario1.py` | Charge le devoir et dépose les 30 copies par l'API |

## D'où viennent les réponses

- **Réponses humaines (148)** : jeu de réponses courtes de Mohler, Bunescu et Mihalcea (2011),
  devoir 3 (fonctions et récursivité en C++), questions 3.3 à 3.7. Ce sont des réponses
  d'étudiants de l'université de North Texas écrites en 2011, donc avant l'arrivée des
  assistants conversationnels (fin 2022). La copie *k* reprend la *k*-ième réponse de
  chaque question dans l'ordre du jeu d'origine. Le texte est repris tel quel (fautes
  comprises), seuls les espaces multiples sont réduits.
- **Réponses IA (2)** : les questions 4 et 5 de la copie 30 ont été remplacées par des
  réponses écrites par une IA (Claude, Anthropic, 7 décembre 2026), avec la consigne de
  répondre comme un étudiant. Pour aligner le scénario 1 sur les scénarios 2 et 3, le pôle
  Évaluation peut les régénérer avec le même modèle que ces scénarios : il suffit de
  remplacer les deux textes dans `donnees.json`.

Source : M. Mohler, R. Bunescu, R. Mihalcea, *Learning to Grade Short Answer Questions using
Semantic Similarity Measures and Dependency Graph Alignments*, ACL 2011. Jeu diffusé
publiquement pour la recherche ; il est cité ici et n'est utilisé que pour la démonstration.

## Résultat attendu

- La copie 30 est signalée par la détection IA ; ses questions 4 et 5 portent les phrases
  surlignées.
- Les 29 autres copies ne sont pas signalées.

Le résultat **obtenu** se note dans le tableau du document *Scénarios de test*, à côté du
résultat attendu. S'il diffère, on le présente tel quel le 10/12.

À noter pour lire le résultat : les copies sont courtes (environ 130 mots pour une copie
humaine, 210 pour la copie 30) et les réponses humaines contiennent des fautes de frappe,
alors que les réponses IA sont propres et plus longues. La longueur et l'orthographe
peuvent donc peser dans le score à côté du style.

## Lancer le scénario

Sur la machine de démo, plateforme lancée avec `DEMO_SEED=1` et `DEMO_PASSWORD` :

```bash
docker compose exec api python scripts/demo/charger_scenario1.py
```

Le script affiche le statut et le score de détection de chaque copie. Ensuite : se connecter
en `marie.dupont@testguard.ai`, ouvrir **Copies**, puis la copie 30.

Le script refuse de tourner deux fois sur la même base. Pour repartir de zéro :
`docker compose down -v` (supprime aussi les autres données de la base de démo).
