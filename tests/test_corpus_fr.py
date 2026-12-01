"""
J2-04 · Outils du corpus français (DET-02), sur un mini-corpus INVENTÉ.
"""

import json

import pytest

from src.data.corpus_fr import construire as cf

# Textes français inventés et tous différents (sinon le filtre de quasi-doublons les fusionne)
SUJETS = ["la suite de Fibonacci", "le théorème des valeurs intermédiaires", "la loi binomiale",
          "les nombres complexes", "la dérivée du logarithme", "les vecteurs du plan",
          "le calcul des probabilités conditionnelles", "la fonction exponentielle", "les équations du second degré",
          "la géométrie dans l'espace", "les intégrales et les aires", "les matrices et leurs produits"]
VERBES = ["j'ai d'abord relu", "nous avons étudié", "le professeur a expliqué", "on peut démontrer",
          "il faut retenir", "je pense que", "pour commencer on pose", "il est utile de revoir",
          "en classe nous avons vu", "dans ce devoir je traite", "ma méthode consiste à étudier", "on observe"]
FINS = ["avec un exemple chiffré au tableau", "en partant de la définition du cours",
        "grâce à un dessin fait à la main", "puis en vérifiant le résultat obtenu",
        "et la conclusion reste valable pour tout entier", "sans utiliser la calculatrice cette fois",
        "comme dans l'exercice précédent du manuel", "en reprenant les notations de la leçon",
        "et cela suffit pour répondre à la question", "avant de passer à la partie suivante",
        "ce qui donne une valeur positive", "en justifiant chaque étape du raisonnement"]


def _phrase(i, decalage=0):
    return (f"{VERBES[(i + decalage) % 12].capitalize()} {SUJETS[i % 12]} {FINS[(i + 2 * decalage) % 12]}, "
            f"et la question {i} de la feuille est traitée dans la suite de ce texte.")


def _ecrire_sources(dossier):
    humains = [
        {"texte": _phrase(i), "label": "humain", "date": f"2021-03-0{1 + i % 9}", "source": "copies_lycee",
         "sujet": f"sujet{i % 4}", "type": "copie", "licence": "accord écrit"} for i in range(8)
    ]
    humains += [
        {"texte": _phrase(8) + " Mon adresse est eleve.test@exemple.fr si besoin.", "label": "humain",
         "date": "2020-01-15", "source": "copies_lycee", "sujet": "sujet1", "type": "copie"},
        {"texte": _phrase(9), "label": "humain", "date": "2023-02-01", "source": "copies_lycee", "sujet": "sujet2"},
        {"texte": _phrase(10), "label": "humain", "source": "copies_lycee", "sujet": "sujet3"},
        {"texte": "This copy is written in English and must be rejected by the language filter of the corpus.",
         "label": "humain", "date": "2020-01-01", "source": "copies_lycee", "sujet": "sujet0"},
        {"texte": "Je pense que la suite est bien croissante.", "label": "humain", "date": "2020-01-01",
         "source": "copies_lycee", "sujet": "sujet0"},
        {"texte": "La suite est croissante. " * 5 + "Donc elle converge vers sa limite dans le cours.",
         "label": "humain", "date": "2020-01-01", "source": "copies_lycee", "sujet": "sujet0"},
    ]
    ia = [{"texte": _phrase(i, decalage=5), "label": "ia", "source": "generation_locale",
           "sujet": f"sujet{i % 4}", "licence": "généré localement"} for i in range(12)]
    ia += [dict(ia[0]),                                                         # doublon exact
           dict(ia[1], texte=ia[1]["texte"].replace("ce texte.", "ce devoir."))]  # quasi-doublon (1 mot)
    (dossier / "humains.jsonl").write_text("\n".join(json.dumps(t, ensure_ascii=False) for t in humains),
                                           encoding="utf-8")
    (dossier / "ia.jsonl").write_text("\n".join(json.dumps(t, ensure_ascii=False) for t in ia), encoding="utf-8")


@pytest.fixture()
def corpus(tmp_path):
    source, sortie = tmp_path / "sources", tmp_path / "sortie"
    source.mkdir()
    _ecrire_sources(source)
    stats = cf.construire(source, sortie, noms_connus=["Camille Durand"], min_mots=12, max_mots=200)
    return stats, sortie


def _lire(sortie, partie):
    return [json.loads(l) for l in (sortie / f"{partie}.jsonl").read_text(encoding="utf-8").splitlines()]


def test_filtres_et_rejets_comptes(corpus):
    stats, _ = corpus
    r = stats["rejets"]
    assert r["langue_non_francaise"] == 1
    assert r["longueur_hors_bornes"] == 1
    assert r["qualite_insuffisante"] == 1                     # même phrase 5 fois (CDC §8 : ≤ 3)
    assert r["date_manquante"] == 1 and r["date_posterieure"] == 1
    assert r["doublon_exact"] == 1 and r["quasi_doublon"] == 1


def test_equilibre_humain_ia(corpus):
    stats, _ = corpus
    assert stats["par_classe"]["humain"] == stats["par_classe"]["ia"] == 9      # 8 + la copie à l'e-mail
    assert stats["copies_reelles"] == 9


def test_anonymisation_avant_stockage(corpus):
    stats, sortie = corpus
    assert stats["anonymisation"]["EMAIL"] == 1
    tout = "".join((sortie / f"{p}.jsonl").read_text(encoding="utf-8") for p in cf.PARTS)
    assert "@exemple.fr" not in tout and "[EMAIL]" in tout


def test_decoupage_par_groupe_sans_fuite(corpus):
    _, sortie = corpus
    groupes = {p: {t["sujet"] for t in _lire(sortie, p)} for p in cf.PARTS}
    assert groupes["train"] and groupes["validation"]       # 4 sujets seulement : test peut rester vide
    for a in cf.PARTS:
        for b in cf.PARTS:
            if a < b:
                assert not groupes[a] & groupes[b], f"sujet partagé entre {a} et {b}"


def test_fichiers_et_fiche(corpus):
    stats, sortie = corpus
    for f in ("train.jsonl", "validation.jsonl", "test.jsonl", "stats.json", "build_log.txt", "fiche_descriptive.md"):
        assert (sortie / f).exists(), f
    fiche = (sortie / "fiche_descriptive.md").read_text(encoding="utf-8")
    assert "copies_lycee" in fiche and "date_posterieure" in fiche and "≥ 300" in fiche
    journal = (sortie / "build_log.txt").read_text(encoding="utf-8")
    assert "@" not in journal and "suite est croissante" not in journal     # aucun texte dans le journal


@pytest.mark.parametrize("texte,attendu", [
    ("Une phrase variée sur les intégrales, puis une autre sur les suites et leurs limites.", True),
    ("Phrase répétée. " * 4 + "Fin du texte avec quelques mots différents ici.", False),   # > 3 fois
    ("le " * 30 + "chat dort sur le canapé du salon", False),                                # mot dominant
])
def test_filtres_de_qualite_du_cdc(texte, attendu):
    assert cf.qualite_ok(texte) is attendu


def test_sortie_dans_le_depot_refusee(tmp_path):
    # *.jsonl est ignoré partout, mais stats.json / fiche_descriptive.md ne le seraient pas ici
    with pytest.raises(SystemExit):
        cf.verifier_hors_git(cf.RACINE / "src" / "data" / "corpus_fr" / "sortie")
    cf.verifier_hors_git(tmp_path / "hors_depot")                         # accepté
    cf.verifier_hors_git(cf.RACINE / "data" / "corpus_fr")                # data/ est ignoré : accepté
