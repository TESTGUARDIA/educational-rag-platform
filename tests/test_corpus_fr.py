"""
J2-04 · Outils du corpus français (DET-02), sur un mini-corpus INVENTÉ.
"""

import datetime as dt
import json
import random

import pytest

from src.data.corpus_fr import construire as cf
from src.data.corpus_fr.preparation import neutraliser_marqueurs, preparer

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
    """Environ 45 mots : au-dessus des 30 mots exigés par prepare()."""
    return (f"{VERBES[(i + decalage) % 12].capitalize()} {SUJETS[i % 12]} {FINS[(i + 2 * decalage) % 12]}, "
            f"et la question {i} de la feuille est traitée dans la suite de ce texte. "
            f"Ensuite {VERBES[(i + 7 + decalage) % 12]} {SUJETS[(i + 4) % 12]} {FINS[(i + 9 + decalage) % 12]}.")


def _ecrire_sources(dossier):
    # Le cas réel : copies et textes d'IA n'ont pas les mêmes sujets (h* d'un côté, a* de l'autre)
    humains = [
        {"texte": _phrase(i), "label": "humain", "date": f"2021-03-0{1 + i % 9}", "source": "copies_lycee",
         "sujet": f"h{i}", "type": "copie", "licence": "accord écrit"} for i in range(9)
    ]
    humains += [
        {"texte": _phrase(9) + " Mon adresse est eleve.test@exemple.fr si besoin.", "label": "humain",
         "date": "2020-01-15", "source": "copies_lycee", "sujet": "h9", "type": "copie"},
        {"texte": _phrase(10), "label": "humain", "date": "15/03/2021", "source": "copies_lycee",
         "sujet": "h10", "type": "copie"},                                      # date JJ/MM/AAAA acceptée
        {"texte": _phrase(11), "label": "humain", "date": "2023-02-01", "source": "copies_lycee", "sujet": "h11"},
        {"texte": _phrase(12), "label": "humain", "source": "copies_lycee", "sujet": "h12"},
        {"texte": _phrase(13), "label": "humain", "date": "mars 2021", "source": "copies_lycee", "sujet": "h13"},
        {"texte": "This copy is written in English and must be rejected by the language filter of the corpus.",
         "label": "humain", "date": "2020-01-01", "source": "copies_lycee", "sujet": "h0"},
        {"texte": "Je pense que la suite est bien croissante.", "label": "humain", "date": "2020-01-01",
         "source": "copies_lycee", "sujet": "h0"},
        {"texte": "La suite est croissante. " * 6 + "Donc elle converge vers sa limite dans le cours.",
         "label": "humain", "date": "2020-01-01", "source": "copies_lycee", "sujet": "h0"},
        {"texte": "On calcule $x^2 + 1$ puis on dérive pour trouver le minimum de la fonction étudiée en classe.",
         "label": "humain", "date": "2020-01-01", "source": "copies_lycee", "sujet": "h0"},   # LaTeX
    ]
    # « source »: null (relecture #24 : TypeError au tri) -> nom du fichier
    ia = [{"texte": _phrase(i, decalage=5), "label": "ia", "source": None,
           "sujet": f"a{i}", "licence": "généré localement"} for i in range(12)]
    ia += [dict(ia[0]),                                                         # doublon exact
           dict(ia[1], texte=ia[1]["texte"].replace("ce texte.", "ce devoir."))]  # quasi-doublon (1 mot)
    (dossier / "humains.jsonl").write_text("\n".join(json.dumps(t, ensure_ascii=False) for t in humains),
                                           encoding="utf-8")
    (dossier / "ia.jsonl").write_text("\n".join(json.dumps(t, ensure_ascii=False) for t in ia), encoding="utf-8")


@pytest.fixture()
def avec_ner(monkeypatch):
    """La CI n'installe pas spaCy : on simule sa présence (les étapes à base de règles tournent)."""
    monkeypatch.setattr(cf, "ner_disponible", lambda langue="fr": True)


@pytest.fixture()
def corpus(tmp_path, avec_ner):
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
    assert r["preparation_impossible"] == 1                   # LaTeX : rejeté par prepare()
    assert r["qualite_insuffisante"] == 1                     # même phrase 6 fois (CDC §8 : ≤ 3)
    assert r["date_manquante"] == 1 and r["date_illisible"] == 1 and r["date_posterieure"] == 1
    assert r["doublon_exact"] == 1 and r["quasi_doublon"] == 1


def test_equilibre_humain_ia(corpus):
    stats, _ = corpus
    assert stats["par_classe"]["humain"] == stats["par_classe"]["ia"] == 11
    assert stats["copies_reelles"] == 11


def test_anonymisation_puis_marqueurs_retires(corpus):
    stats, sortie = corpus
    assert stats["anonymisation"]["EMAIL"] == 1
    tout = "".join((sortie / f"{p}.jsonl").read_text(encoding="utf-8") for p in cf.PARTS)
    assert "@exemple.fr" not in tout
    assert "[EMAIL]" not in tout and "[NOM]" not in tout      # le marqueur trahirait le label


def test_decoupage_par_groupe_sans_fuite_et_equilibre(corpus):
    _, sortie = corpus
    lus = {p: _lire(sortie, p) for p in cf.PARTS}
    groupes = {p: {t["sujet"] for t in v} for p, v in lus.items()}
    for a in cf.PARTS:
        for b in cf.PARTS:
            if a < b:
                assert not groupes[a] & groupes[b], f"sujet partagé entre {a} et {b}"
    for p, v in lus.items():
        humains = sum(t["label"] == "humain" for t in v)
        assert v and humains == len(v) - humains, f"{p} déséquilibré"


def test_source_nulle_remplacee_par_le_fichier(corpus):
    stats, _ = corpus
    assert set(stats["par_source"]) == {"copies_lycee", "ia"}


def test_fichiers_et_fiche(corpus):
    stats, sortie = corpus
    for f in ("train.jsonl", "validation.jsonl", "test.jsonl", "stats.json", "build_log.txt", "fiche_descriptive.md"):
        assert (sortie / f).exists(), f
    fiche = (sortie / "fiche_descriptive.md").read_text(encoding="utf-8")
    assert "copies_lycee" in fiche and "date_posterieure" in fiche and "≥ 300" in fiche
    journal = (sortie / "build_log.txt").read_text(encoding="utf-8")
    assert "@" not in journal and "suite est croissante" not in journal     # aucun texte dans le journal


# ─── Relecture de la PR #24 : refus plutôt que corpus faux ─────────────────────
def test_refus_sans_ner(tmp_path, monkeypatch):
    monkeypatch.setattr(cf, "ner_disponible", lambda langue="fr": False)
    with pytest.raises(cf.ErreurCorpus, match="spaCy"):
        cf.construire(tmp_path, tmp_path / "sortie")
    assert not (tmp_path / "sortie").exists()


def _t(label, sujet):
    return {"texte": "x", "label": label, "source": "s", "sujet": sujet}


def test_decoupage_sujets_differents_par_label_reste_equilibre():
    """Le cas relevé en relecture : avant, validation 10 humains / 0 IA et test 0 / 10."""
    textes = [_t("humain", f"h{i}") for i in range(100)] + [_t("ia", f"a{i}") for i in range(100)]
    parts = cf.decouper_par_groupe(textes, random.Random(0))
    for p, v in parts.items():
        assert sum(t["label"] == "humain" for t in v) == sum(t["label"] == "ia" for t in v) > 0, p
    cf.verifier_equilibre(parts)


def test_decoupage_desequilibre_refuse():
    textes = [_t("humain", "un_seul_sujet") for _ in range(50)] + [_t("ia", f"a{i}") for i in range(50)]
    parts = cf.decouper_par_groupe(textes, random.Random(0))
    with pytest.raises(cf.ErreurCorpus, match="déséquilibré"):
        cf.verifier_equilibre(parts)


def test_classe_vide_refusee():
    with pytest.raises(cf.ErreurCorpus, match="Classe vide"):
        cf.equilibrer([_t("humain", "h")], random.Random(0))


def test_lecture_source_et_sujet_nuls(tmp_path):
    (tmp_path / "lot.jsonl").write_text(json.dumps({"texte": "x", "label": "ia", "source": None, "sujet": None}),
                                        encoding="utf-8")
    (t,) = cf.lire_sources(tmp_path)
    assert t["source"] == "lot" and cf._groupe(t) == "lot"


@pytest.mark.parametrize("valeur, attendu", [
    ("2021-03-15", dt.date(2021, 3, 15)), ("2021-03-15T10:00:00", dt.date(2021, 3, 15)),
    ("15/03/2021", dt.date(2021, 3, 15)), ("15-03-2021", dt.date(2021, 3, 15)),
    ("mars 2021", None), (None, None),
])
def test_formats_de_date(valeur, attendu):
    assert cf._date(valeur) == attendu


# ─── Préparation (réutilisée à l'inférence) ────────────────────────────────────
def test_marqueurs_neutralises():
    assert neutraliser_marqueurs("Copie de [NOM], joignable au [TEL].") == "Copie de, joignable au."


def test_preparation_identique_avec_ou_sans_nom():
    """Deux copies qui ne diffèrent que par le nom masqué deviennent identiques (déduplication)."""
    base = _phrase(3)
    assert preparer("Copie de [NOM]. " + base) == preparer("Copie de. " + base)


def test_preparation_retire_les_indices_de_forme():
    texte = "**Bien sûr !** Voici la réponse. " + _phrase(4) + " N'hésitez pas à me poser d'autres questions."
    prepare = preparer(texte)
    assert "**" not in prepare and "N'hésitez" not in prepare


# ─── Filtres et garde-fou Git ──────────────────────────────────────────────────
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
