"""
J2-02 · Critères d'acceptation de WEB-02 (CDC v2) : authentification et rôles.

1. Un étudiant ne peut accéder à aucune fonction enseignant.
2. Un jeton expiré est rejeté avec HTTP 401.
3. Un jeton valide d'un rôle ne donne pas accès aux routes d'un autre rôle.
+ jeton signé avec une autre clé, refresh token utilisé comme access token,
  utilisateur supprimé.
"""

import datetime
import time

import pytest
from jose import jwt

from src.web.back import main

from .conftest import PDF, MDP_DEMO

# Soumission 1 = copie de Lucas Moreau (comptes de démo), document 1 inexistant : peu
# importe, le contrôle de rôle passe avant toute lecture en base.
ROUTES_ENSEIGNANT = [
    ("POST",   "/devoirs",                       {"json": {"titre": "Devoir"}}),
    ("POST",   "/devoirs/1/generer",             {"files": {"fichier": ("c.pdf", PDF, "application/pdf")},
                                                  "data": {"nb_questions": "1"}}),
    ("POST",   "/soumissions/1/corriger-auto",   {}),
    ("POST",   "/soumissions/1/noter",           {"json": {"note": 20}}),
    ("POST",   "/soumissions/1/analyser-ia",     {}),
    ("POST",   "/documents",                     {"files": {"files": ("c.pdf", PDF, "application/pdf")}}),
    ("GET",    "/documents",                     {}),
    ("DELETE", "/documents/1",                   {}),
]
# Enseignant (ses devoirs) et administrateur (vue globale)
ROUTES_ENSEIGNANT_ET_ADMIN = [
    ("GET",    "/stats",                         {}),
]
ROUTES_ETUDIANT = [
    ("POST", "/soumissions", {"json": {"devoir_id": 1, "reponses": []}}),
]
ROUTES_ADMIN = [
    ("GET",    "/admin/utilisateurs",           {}),
    ("POST",   "/admin/utilisateurs",           {"json": {"nom": "X", "email": "x@t.ai",
                                                          "role": "student", "mot_de_passe": "12345678"}}),
    ("PATCH",  "/admin/utilisateurs/2/role",    {"json": {"role": "teacher"}}),
    ("DELETE", "/admin/utilisateurs/2/donnees", {}),
    ("GET",    "/admin/stockage",               {}),
]


def _appel(client, methode, route, opts, headers):
    return client.request(methode, route, headers=headers, **opts)


def _jeton(uid, role, type_="access", minutes=15, cle=None):
    exp = datetime.datetime.utcnow() + datetime.timedelta(minutes=minutes)
    return jwt.encode({"sub": str(uid), "role": role, "type": type_, "exp": exp},
                      cle or main.SECRET, main.ALGO)


def _id(client, admin, email):
    return next(u["id"] for u in client.get("/admin/utilisateurs", headers=admin).json()
                if u["email"] == email)


# ─── Critère 1 : un étudiant n'accède à aucune fonction enseignant ─────────────
@pytest.mark.parametrize("methode,route,opts", ROUTES_ENSEIGNANT, ids=[f"{m} {r}" for m, r, _ in ROUTES_ENSEIGNANT])
def test_c1_etudiant_refuse_sur_routes_enseignant(client, eleve, methode, route, opts):
    assert _appel(client, methode, route, opts, eleve).status_code == 403


def test_c1_etudiant_ne_voit_pas_les_reponses_attendues(client, eleve):
    for d in client.get("/devoirs", headers=eleve).json():
        assert all("reponse_attendue" not in q for q in d["questions"])
    qs = client.get("/devoirs/1/questions", headers=eleve).json()
    assert qs and all("reponse_attendue" not in q for q in qs)


def test_c1_etudiant_ne_lit_que_sa_propre_copie(client, eleve):
    assert client.get("/soumissions/1/reponses", headers=eleve).status_code == 200   # la sienne
    assert client.get("/soumissions/2/reponses", headers=eleve).status_code == 403   # Emma


# ─── Critère 2 : un jeton expiré est rejeté avec HTTP 401 ──────────────────────
def test_c2_jeton_acces_expire(client, prof):
    uid = client.get("/me", headers=prof).json()["id"]
    expire = {"Authorization": f"Bearer {_jeton(uid, 'teacher', minutes=-1)}"}
    assert client.get("/me", headers=expire).status_code == 401
    assert client.get("/stats", headers=expire).status_code == 401


def test_c2_refresh_token_expire(client, prof):
    uid = client.get("/me", headers=prof).json()["id"]
    r = client.post("/auth/refresh", json={"refresh_token": _jeton(uid, "teacher", "refresh", minutes=-1)})
    assert r.status_code == 401


def test_c2_duree_du_jeton_acces_15_minutes(client):
    r = client.post("/auth/login", data={"username": "marie.dupont@testguard.ai", "password": MDP_DEMO})
    claims = jwt.get_unverified_claims(r.json()["access_token"])
    restant = claims["exp"] - time.time()
    assert 14 * 60 < restant <= 15 * 60


# ─── Critère 3 : un rôle n'ouvre pas les routes d'un autre rôle ────────────────
MATRICE_REFUS = (
    [("student", m, r, o) for m, r, o in ROUTES_ENSEIGNANT + ROUTES_ENSEIGNANT_ET_ADMIN + ROUTES_ADMIN]
    + [("teacher", m, r, o) for m, r, o in ROUTES_ETUDIANT + ROUTES_ADMIN]
    + [("admin",   m, r, o) for m, r, o in ROUTES_ENSEIGNANT + ROUTES_ETUDIANT]
)


@pytest.mark.parametrize("role,methode,route,opts", MATRICE_REFUS,
                         ids=[f"{role}-{m} {r}" for role, m, r, _ in MATRICE_REFUS])
def test_c3_matrice_role_route(client, eleve, prof, admin, role, methode, route, opts):
    headers = {"student": eleve, "teacher": prof, "admin": admin}[role]
    assert _appel(client, methode, route, opts, headers).status_code == 403


@pytest.mark.parametrize("methode,route,opts", [r for r in ROUTES_ADMIN if r[0] == "GET"],
                         ids=lambda v: v if isinstance(v, str) else "")
def test_c3_admin_autorise_sur_routes_admin(client, admin, methode, route, opts):
    assert _appel(client, methode, route, opts, admin).status_code == 200


@pytest.mark.parametrize("methode,route,opts", ROUTES_ENSEIGNANT_ET_ADMIN,
                         ids=[f"{m} {r}" for m, r, _ in ROUTES_ENSEIGNANT_ET_ADMIN])
def test_c3_enseignant_et_admin_autorises(client, prof, admin, methode, route, opts):
    assert _appel(client, methode, route, opts, prof).status_code == 200
    assert _appel(client, methode, route, opts, admin).status_code == 200


def test_c3_refresh_token_refuse_comme_access_token(client):
    r = client.post("/auth/login", data={"username": "marie.dupont@testguard.ai", "password": MDP_DEMO})
    faux = {"Authorization": f"Bearer {r.json()['refresh_token']}"}
    assert client.get("/me", headers=faux).status_code == 401
    assert client.get("/stats", headers=faux).status_code == 401


def test_c3_role_relu_en_base_et_non_dans_le_jeton(client, eleve, admin):
    """Un jeton étudiant modifié pour se dire 'teacher' ne doit rien ouvrir."""
    uid = client.get("/me", headers=eleve).json()["id"]
    usurpe = {"Authorization": f"Bearer {_jeton(uid, 'teacher')}"}
    assert client.get("/stats", headers=usurpe).status_code == 403


# ─── Compléments ───────────────────────────────────────────────────────────────
def test_jeton_signe_avec_une_autre_cle(client, prof):
    uid = client.get("/me", headers=prof).json()["id"]
    pirate = {"Authorization": f"Bearer {_jeton(uid, 'teacher', cle='une-autre-cle')}"}
    assert client.get("/me", headers=pirate).status_code == 401


def test_utilisateur_supprime_ne_peut_plus_se_connecter(client, admin):
    email = "emma.lefebvre@testguard.ai"
    r = client.post("/auth/login", data={"username": email, "password": MDP_DEMO})
    jetons = r.json()
    assert client.delete(f"/admin/utilisateurs/{_id(client, admin, email)}/donnees",
                         headers=admin).status_code == 200
    assert client.post("/auth/login", data={"username": email, "password": MDP_DEMO}).status_code == 401
    assert client.get("/me", headers={"Authorization": f"Bearer {jetons['access_token']}"}).status_code == 401
    assert client.post("/auth/refresh", json={"refresh_token": jetons["refresh_token"]}).status_code == 401
