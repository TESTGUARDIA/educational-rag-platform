"""GEN-07 : liste du corpus (scripts/corpus_gen07.json) et téléchargement, sans réseau."""

import io
import sys
import urllib.error
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import telecharger_corpus_gen07 as tc  # noqa: E402

ENTREES = tc.charger()


def test_liste_valide():
    assert tc.verifier(ENTREES) == []


def test_taille_et_repartition():
    """Plan GEN-08 : 100 à 150 cours, répartis sur les domaines de l'application."""
    assert 100 <= len(ENTREES) <= 150
    par_domaine = Counter(e["domaine"] for e in ENTREES)
    assert set(par_domaine) == tc.DOMAINES
    assert min(par_domaine.values()) >= 10
    assert Counter(e["langue"] for e in ENTREES)["en"] >= 10        # ING-05 : l'anglais reste couvert


def test_aucun_cours_du_banc():
    """GEN-08 mesure le gain sur des cours absents de l'entraînement."""
    urls = {e["url"] for e in ENTREES}
    assert not urls & tc.EXCLUS
    titres = {e["titre"].lower() for e in ENTREES}
    assert not titres & {"photosynthèse", "photosynthesis", "révolution française", "french revolution",
                         "lois du mouvement de newton"}


def test_verifier_signale_les_erreurs():
    bonne = dict(ENTREES[0])
    erreurs = tc.verifier([
        bonne, dict(bonne),                                                   # doublon
        {**bonne, "fichier": "svt/x.pdf", "url": "https://exemple/x"},        # dossier ≠ domaine
        {**bonne, "fichier": "maths/y.pdf", "url": next(iter(tc.EXCLUS))},    # cours du banc
        {**bonne, "fichier": "maths/z.pdf", "url": "https://exemple/z", "licence": ""},
    ])
    assert any("double" in e for e in erreurs)
    assert any("<domaine>/<nom>.pdf" in e for e in erreurs)
    assert any("banc" in e for e in erreurs)
    assert any("licence" in e for e in erreurs)


class _Reponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


def _erreur(code, retry_after=None):
    entetes = {"Retry-After": retry_after} if retry_after else {}
    return urllib.error.HTTPError("https://exemple", code, "refus", entetes, None)


def test_telecharge_apres_429_en_respectant_retry_after(tmp_path):
    reponses = [_erreur(429, "7"), _Reponse(b"%PDF-1.7 cours")]
    attentes = []

    def ouvrir(req, timeout):
        r = reponses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r
    etat = tc.telecharger(ENTREES[0], tmp_path, ouvrir=ouvrir, dormir=attentes.append)
    assert etat == "ok" and attentes == [7.0]
    assert (tmp_path / ENTREES[0]["fichier"]).read_bytes().startswith(b"%PDF")

    # Relance : le fichier présent n'est pas retéléchargé
    assert tc.telecharger(ENTREES[0], tmp_path, ouvrir=None) == "present"


def test_refus_definitif_et_reponse_qui_n_est_pas_un_pdf(tmp_path):
    def toujours_429(req, timeout):
        raise _erreur(429)
    attentes = []
    assert tc.telecharger(ENTREES[1], tmp_path, ouvrir=toujours_429, dormir=attentes.append) == "erreur"
    assert attentes == [tc.ATTENTE_DEFAUT] * (tc.ESSAIS - 1)

    assert tc.telecharger(ENTREES[2], tmp_path, ouvrir=lambda r, timeout: _Reponse(b"<html>")) == "erreur"
    assert not (tmp_path / ENTREES[2]["fichier"]).exists()


def test_contact_dans_le_user_agent(monkeypatch):
    monkeypatch.setenv("CORPUS_CONTACT", "contact@exemple.org")
    assert "contact@exemple.org" in tc.entetes()["User-Agent"]
    monkeypatch.delenv("CORPUS_CONTACT")
    assert tc.entetes()["User-Agent"].endswith(")")
