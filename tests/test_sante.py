"""
Route de santé GET /sante : utilisée par le healthcheck Docker et la surveillance.
Ollama arrêté ne doit pas rendre l'API « malade » (le site reste utilisable) ;
une base inaccessible, si.
"""

from src.web.back import main


def test_tout_va_bien(client, monkeypatch):
    monkeypatch.setattr(main, "_ollama_joignable", lambda *a, **k: True)
    r = client.get("/sante")
    assert r.status_code == 200
    assert r.json() == {"api": "ok", "base": "ok", "generation": "ok"}


def test_ollama_arrete_le_site_reste_sain(client, monkeypatch):
    monkeypatch.setattr(main, "_ollama_joignable", lambda *a, **k: False)
    r = client.get("/sante")
    assert r.status_code == 200
    assert r.json()["generation"] == "indisponible"


def test_base_inaccessible(client, monkeypatch, tmp_path):
    monkeypatch.setattr(main, "_ollama_joignable", lambda *a, **k: True)
    monkeypatch.setattr(main, "DB", str(tmp_path / "absent" / "base.db"))
    r = client.get("/sante")
    assert r.status_code == 503
    assert r.json()["base"] == "indisponible"


def test_sans_authentification_ni_donnee_personnelle(client, monkeypatch):
    monkeypatch.setattr(main, "_ollama_joignable", lambda *a, **k: False)
    r = client.get("/sante")
    assert r.status_code == 200
    assert set(r.json()) == {"api", "base", "generation"}


def test_ollama_joignable_sans_serveur(monkeypatch):
    """Aucun serveur sur ce port : réponse False rapide, sans exception."""
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://127.0.0.1:9")
    assert main._ollama_joignable(delai=0.5) is False
