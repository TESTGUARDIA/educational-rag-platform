"""
J2-07 · Comptes de démonstration (ENF-03) : jamais créés par défaut, jamais de
mot de passe dans le code.
"""

import logging
import sqlite3

from src.web.back import main


def _init(monkeypatch, tmp_path, **env):
    monkeypatch.setattr(main, "DB", str(tmp_path / "demo.db"))
    for cle in ("DEMO_SEED", "DEMO_PASSWORD", "ADMIN_EMAIL", "ADMIN_PASSWORD"):
        monkeypatch.delenv(cle, raising=False)
    for cle, valeur in env.items():
        monkeypatch.setenv(cle, valeur)
    main.init_db()
    con = sqlite3.connect(main.DB)
    try:
        return con.execute("SELECT COUNT(*) FROM Utilisateur WHERE role != 'admin'").fetchone()[0]
    finally:
        con.close()


def test_aucun_compte_sans_demo_seed(monkeypatch, tmp_path):
    assert _init(monkeypatch, tmp_path, DEMO_PASSWORD="x") == 0


def test_aucun_compte_sans_mot_de_passe(monkeypatch, tmp_path, caplog):
    with caplog.at_level(logging.WARNING, logger="testguardai.api"):
        assert _init(monkeypatch, tmp_path, DEMO_SEED="1") == 0
    assert "DEMO_PASSWORD" in caplog.text


def test_comptes_crees_une_seule_fois(monkeypatch, tmp_path):
    env = {"DEMO_SEED": "1", "DEMO_PASSWORD": "mdp-demo"}
    assert _init(monkeypatch, tmp_path, **env) == len(main.COMPTES_DEMO)
    assert _init(monkeypatch, tmp_path, **env) == len(main.COMPTES_DEMO)   # redémarrage


def test_mot_de_passe_de_demo_utilise(client):
    ok = client.post("/auth/login", data={"username": "marie.dupont@testguard.ai",
                                          "password": "mdp-de-test"})
    assert ok.status_code == 200
    ancien = client.post("/auth/login", data={"username": "marie.dupont@testguard.ai",
                                              "password": "pass" + "word"})
    assert ancien.status_code == 401
