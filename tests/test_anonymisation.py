"""
J2-06 · Anonymisation des copies avant stockage (ENF-02).
Tous les textes sont inventés : aucune vraie copie dans le dépôt.
"""

import pytest

from src.data import anonymisation
from src.data.anonymisation import TYPES, anonymiser

CLASSE = ["Lucas Moreau", "Chloé Martin", "Jean-Pierre Dubois-Lefort"]


def _sans_ner(monkeypatch):
    """Isole les étapes à base de règles (la NER est testée à part, si spaCy est installé)."""
    monkeypatch.setattr(anonymisation, "_remplacer_noms_ner", lambda texte, langue: (texte, 0))


# ─── Règles : e-mail, téléphone, numéro d'étudiant ─────────────────────────────
@pytest.mark.parametrize("email", ["lucas.moreau@exemple.fr", "l.moreau+cours@univ-exemple.ac.fr"])
def test_email(monkeypatch, email):
    _sans_ner(monkeypatch)
    texte, rapport = anonymiser(f"Écrivez-moi à {email} pour la suite.")
    assert texte == "Écrivez-moi à [EMAIL] pour la suite."
    assert rapport["EMAIL"] == 1


@pytest.mark.parametrize("tel", ["06 12 34 56 78", "06.12.34.56.78", "0612345678",
                                 "+33 6 12 34 56 78", "0033 6 12 34 56 78", "01-23-45-67-89"])
def test_telephone_formats_francais(monkeypatch, tel):
    _sans_ner(monkeypatch)
    texte, rapport = anonymiser(f"Mon numéro : {tel}.")
    assert texte == "Mon numéro : [TEL]." and rapport["TEL"] == 1


@pytest.mark.parametrize("intro", ["n° étudiant : ", "Numéro d'étudiant ", "matricule ", "Student ID: "])
def test_numero_etudiant_annonce(monkeypatch, intro):
    _sans_ner(monkeypatch)
    texte, rapport = anonymiser(f"Copie rendue, {intro}E21904512.")
    assert texte == f"Copie rendue, {intro}[NUM_ETUDIANT]." and rapport["NUM_ETUDIANT"] == 1


@pytest.mark.parametrize("phrase", ["Mon numéro étudiant est 12345678.", "Matricule 2023A1234."])
def test_numero_etudiant_formes_relevees_en_relecture(monkeypatch, phrase):
    _sans_ner(monkeypatch)
    texte, rapport = anonymiser(phrase)
    assert "[NUM_ETUDIANT]" in texte and rapport["NUM_ETUDIANT"] == 1
    assert "12345678" not in texte and "2023A1234" not in texte


def test_nombres_d_une_copie_de_maths_conserves(monkeypatch):
    _sans_ner(monkeypatch)
    copie = ("On trouve 21904512 solutions, puis ∫₀¹ x² dx = 1/3 et 0612 ≠ 612,5 ; u(10) = 1024. "
             "Enfin x = 0612345678 et la matrice a 2023 lignes.")
    assert anonymiser(copie) == (copie, dict.fromkeys(TYPES, 0))


# ─── Noms connus (liste de la classe) ──────────────────────────────────────────
@pytest.mark.parametrize("ecrit", ["Lucas Moreau", "lucas moreau", "LUCAS MOREAU", "Moreau", "Lucas"])
def test_nom_connu_casse_quelconque(monkeypatch, ecrit):
    _sans_ner(monkeypatch)
    texte, rapport = anonymiser(f"Copie de {ecrit}, groupe B.", noms_connus=CLASSE)
    assert texte == "Copie de [NOM], groupe B." and rapport["NOM"] == 1


def test_nom_connu_sans_accent(monkeypatch):
    _sans_ner(monkeypatch)
    texte, rapport = anonymiser("Chloe a relu, puis chloé martin aussi.", noms_connus=CLASSE)
    assert texte == "[NOM] a relu, puis [NOM] aussi." and rapport["NOM"] == 2


def test_partie_de_nom_en_minuscules_conservee(monkeypatch):
    """Une partie seule n'est masquée qu'avec une majuscule : « lucas » peut être un mot."""
    _sans_ner(monkeypatch)
    assert anonymiser("le lucas et la moreau", noms_connus=CLASSE)[1]["NOM"] == 0


# Relecture de la PR #23 : avec tous les comptes de la plateforme, des mots ordinaires
# devenaient [NOM] et faussaient la correction automatique.
@pytest.mark.parametrize("noms, phrase", [
    (["Marie Petit", "Paul Masse"], "Un petit angle et une grande masse."),
    (["Marie Petit", "Paul Masse"], "Petit à petit, la Masse volumique augmente."),
    (["Pascal Durand"], "Le triangle de Pascal donne les coefficients binomiaux."),
    (["Lucie Newton"], "La méthode de Newton converge vite."),
])
def test_mots_courants_et_savants_conserves(monkeypatch, noms, phrase):
    _sans_ner(monkeypatch)
    assert anonymiser(phrase, noms_connus=noms) == (phrase, dict.fromkeys(TYPES, 0))


def test_nom_complet_toujours_masque_meme_si_mot_courant(monkeypatch):
    _sans_ner(monkeypatch)
    texte, _ = anonymiser("Copie de marie petit : un petit angle.", noms_connus=["Marie Petit"])
    assert texte == "Copie de [NOM] : un petit angle."


def test_nom_compose(monkeypatch):
    _sans_ner(monkeypatch)
    texte, _ = anonymiser("Jean-Pierre Dubois-Lefort, dit Jean-Pierre, ou Dubois.", noms_connus=CLASSE)
    assert texte == "[NOM], dit [NOM], ou [NOM]."


def test_nom_connu_pas_dans_un_autre_mot(monkeypatch):
    _sans_ner(monkeypatch)
    texte, rapport = anonymiser("Les Lucasiens et la moreautine.", noms_connus=CLASSE)
    assert texte == "Les Lucasiens et la moreautine." and rapport["NOM"] == 0


# ─── Rapport et cas neutres ────────────────────────────────────────────────────
def test_rapport_ne_contient_que_des_nombres(monkeypatch):
    _sans_ner(monkeypatch)
    _, rapport = anonymiser("Lucas Moreau, lucas@exemple.fr, 06 12 34 56 78", noms_connus=CLASSE)
    assert set(rapport) == set(TYPES)
    assert all(isinstance(v, int) for v in rapport.values())
    assert rapport == {"NOM": 1, "EMAIL": 1, "TEL": 1, "NUM_ETUDIANT": 0}


def test_texte_sans_donnee_personnelle_inchange():
    """NER comprise (si installée) : rien à masquer dans un texte sans nom propre."""
    texte = "La dérivée de la fonction carré est la fonction qui double sa variable."
    assert anonymiser(texte, noms_connus=CLASSE) == (texte, dict.fromkeys(TYPES, 0))


def test_texte_vide():
    assert anonymiser("") == ("", dict.fromkeys(TYPES, 0))


# ─── NER spaCy (sautés si spaCy ou ses modèles sont absents, comme dans la CI) ──
def _exiger_modele(langue):
    if anonymisation._modele_spacy(langue) is None:
        pytest.skip(f"modèle spaCy {anonymisation.MODELES_SPACY[langue][0]} non installé")


def test_ner_francais_nom_inconnu():
    _exiger_modele("fr")
    texte, rapport = anonymiser("Hier, Sophie Lambert m'a expliqué la méthode des trapèzes.")
    assert "Sophie" not in texte and "Lambert" not in texte and "[NOM]" in texte
    assert rapport["NOM"] >= 1


@pytest.mark.parametrize("phrase", ["Par le théorème de Pythagore, AC² = AB² + BC².",
                                    "L'intégrale de Riemann est la limite des sommes de Riemann.",
                                    "On applique la méthode de Newton puis le procédé de Gram-Schmidt."])
def test_ner_noms_de_savants_conserves(phrase):
    _exiger_modele("fr")
    assert anonymiser(phrase) == (phrase, dict.fromkeys(TYPES, 0))


def test_eleve_portant_un_nom_de_savant(monkeypatch):
    """Le nom complet est masqué ; « loi de Pascal » seul reste lisible pour la correction."""
    _sans_ner(monkeypatch)
    texte, _ = anonymiser("Copie de Blaise Pascal : la loi de Pascal s'applique.",
                          noms_connus=["Blaise Pascal"])
    assert texte == "Copie de [NOM] : la loi de Pascal s'applique."


@pytest.mark.parametrize("phrase", ["Le cogito de Descartes est une certitude.",
                                    "La loi de Snell-Descartes relie les angles.",
                                    "Le lemme de Zorn et la conjecture de Collatz."])
def test_ner_faux_positifs_releves_en_relecture(phrase):
    _exiger_modele("fr")
    assert anonymiser(phrase) == (phrase, dict.fromkeys(TYPES, 0))


def test_ner_anglais_nom_inconnu():
    _exiger_modele("en")
    texte, rapport = anonymiser("Yesterday, John Carter explained the trapezoidal rule to me.", langue="en")
    assert "John" not in texte and "Carter" not in texte and rapport["NOM"] >= 1


# ─── Script de mesure du rappel (preuve ENF-02) ────────────────────────────────
def test_script_mesure_sur_exemple_invente():
    import importlib.util
    from pathlib import Path
    racine = Path(__file__).resolve().parent.parent
    spec = importlib.util.spec_from_file_location("mesurer", racine / "scripts" / "mesurer_anonymisation.py")
    mesurer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mesurer)
    r = mesurer.mesurer(racine / "tests" / "donnees" / "anonymisation_exemple")
    assert r["par_type"]["NOM"]["annotees"] == 3
    assert r["rappel_total"] == 1.0 and r["manquees"] == []


# ─── Branchement : la route POST /soumissions ne stocke que le texte anonymisé ─
def test_soumission_stockee_anonymisee(client, prof, eleve, faux_modeles):
    qs = client.get("/devoirs/1/questions", headers=eleve).json()
    brut = "Je suis Lucas Moreau (lucas.moreau@exemple.fr, 06 12 34 56 78)."
    r = client.post("/soumissions", headers=eleve,
                    json={"devoir_id": 1, "reponses": [{"question_id": qs[0]["id"], "texte": brut}]})
    assert r.status_code == 200, r.text
    stocke = client.get(f"/soumissions/{r.json()['id']}/reponses", headers=prof).json()[0]["texte_etudiant"]
    assert "Lucas" not in stocke and "Moreau" not in stocke and "@" not in stocke and "06 12" not in stocke
    assert "[NOM]" in stocke and "[EMAIL]" in stocke and "[TEL]" in stocke
    # la détection IA (tâche de fond) n'a reçu que la version anonymisée
    assert faux_modeles["detecter"] == [[stocke]]


def test_liste_de_la_classe_limitee_au_devoir(client, prof, eleve, faux_modeles, monkeypatch):
    """Relecture PR #23 : l'auteur et les étudiants du devoir, pas tous les comptes."""
    from src.web.back import main
    vus = []
    monkeypatch.setattr(main, "anonymiser",
                        lambda texte, langue, noms_connus: (vus.append(noms_connus), (texte, {}))[1])
    qs = client.get("/devoirs/1/questions", headers=eleve).json()
    r = client.post("/soumissions", headers=eleve,
                    json={"devoir_id": 1, "reponses": [{"question_id": qs[0]["id"], "texte": "Réponse."}]})
    assert r.status_code == 200, r.text
    import sqlite3
    from contextlib import closing
    with closing(sqlite3.connect(main.DB)) as con:
        du_devoir = {n for (n,) in con.execute(
            "SELECT DISTINCT u.nom FROM Soumission s JOIN Utilisateur u ON u.id = s.etudiant_id "
            "WHERE s.devoir_id = 1 AND u.role = 'student'")}
        enseignants = {n for (n,) in con.execute("SELECT nom FROM Utilisateur WHERE role = 'teacher'")}
    (noms,) = vus
    assert noms[0] == "Lucas Moreau" and set(noms) == du_devoir
    assert enseignants and not enseignants & set(noms)
