"""
WEB-02 / registre RGPD (T2) : un enseignant ne voit que les copies de SES devoirs.

Avant cette correction, GET /soumissions et GET /soumissions/{sid}/reponses montraient
les copies de tous les devoirs à n'importe quel enseignant.
Devoir 1 = devoir de démonstration de Marie Dupont (fixture `prof`).
"""

import pytest

from .conftest import PDF

AUTRE_PROF = {"nom": "Paul Martin", "email": "paul.martin@testguard.ai",
              "role": "teacher", "mot_de_passe": "mdp-autre-prof"}


@pytest.fixture()
def autre_prof(client, admin):
    r = client.post("/admin/utilisateurs", headers=admin, json=AUTRE_PROF)
    assert r.status_code == 201, r.text
    r = client.post("/auth/login", data={"username": AUTRE_PROF["email"], "password": AUTRE_PROF["mot_de_passe"]})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture()
def copie_autre_devoir(client, autre_prof, eleve, faux_modeles):
    """Un devoir de Paul Martin, et une copie de Lucas Moreau sur ce devoir."""
    did = client.post("/devoirs", headers=autre_prof, json={"titre": "Devoir de Paul"}).json()["id"]
    client.post(f"/devoirs/{did}/generer", headers=autre_prof, data={"nb_questions": "1"},
                files={"fichier": ("cours.pdf", PDF, "application/pdf")})
    assert client.post(f"/devoirs/{did}/publier", headers=autre_prof).status_code == 200
    r = client.post("/soumissions", headers=eleve, json={"devoir_id": did, "reponses": []})
    assert r.status_code == 200, r.text
    return did, r.json()["id"]


def _devoirs_vus(client, headers, **params):
    r = client.get("/soumissions", headers=headers, params=params)
    assert r.status_code == 200, r.text
    return {s["devoir_id"] for s in r.json()}, {s["id"] for s in r.json()}


def test_liste_limitee_aux_devoirs_de_l_enseignant(client, prof, autre_prof, copie_autre_devoir):
    did, sid = copie_autre_devoir
    devoirs_marie, copies_marie = _devoirs_vus(client, prof)
    assert devoirs_marie == {1} and sid not in copies_marie
    devoirs_paul, copies_paul = _devoirs_vus(client, autre_prof)
    assert devoirs_paul == {did} and copies_paul == {sid}


def test_filtre_sur_le_devoir_d_un_autre_enseignant_vide(client, autre_prof, copie_autre_devoir):
    assert _devoirs_vus(client, autre_prof, devoir_id=1) == (set(), set())


def test_reponses_refusees_pour_un_autre_enseignant(client, prof, autre_prof, copie_autre_devoir):
    _, sid = copie_autre_devoir
    assert client.get("/soumissions/1/reponses", headers=autre_prof).status_code == 403
    assert client.get(f"/soumissions/{sid}/reponses", headers=prof).status_code == 403
    assert client.get("/soumissions/1/reponses", headers=prof).status_code == 200
    assert client.get(f"/soumissions/{sid}/reponses", headers=autre_prof).status_code == 200


def test_etudiant_inchange(client, eleve, copie_autre_devoir):
    """L'étudiant voit toujours toutes SES copies, quel que soit l'enseignant du devoir."""
    _, sid = copie_autre_devoir
    r = client.get("/soumissions", headers=eleve).json()
    assert sid in {s["id"] for s in r} and all(s["etudiant_nom"] == "Lucas Moreau" for s in r)
    assert client.get(f"/soumissions/{sid}/reponses", headers=eleve).status_code == 200


# ─── Routes d'action sur une copie : 403 pour le devoir d'un autre enseignant ──
@pytest.mark.parametrize("route, corps", [
    ("corriger-auto", None),
    ("noter",         {"note": 12}),
    ("analyser-ia",   None),
], ids=["corriger-auto", "noter", "analyser-ia"])
def test_action_refusee_sur_la_copie_d_un_autre_enseignant(client, prof, autre_prof, copie_autre_devoir,
                                                          route, corps):
    _, sid = copie_autre_devoir
    kw = {"json": corps} if corps else {}
    assert client.post(f"/soumissions/1/{route}", headers=autre_prof, **kw).status_code == 403
    assert client.post(f"/soumissions/{sid}/{route}", headers=prof, **kw).status_code == 403
    # le propriétaire du devoir passe le contrôle (corriger-auto répond 400 : copie sans réponse)
    assert client.post(f"/soumissions/{sid}/{route}", headers=autre_prof, **kw).status_code not in (403, 404)


def test_noter_refuse_ne_modifie_pas_la_note(client, prof, autre_prof, copie_autre_devoir):
    client.post("/soumissions/1/noter", headers=autre_prof, json={"note": 0})
    copie = next(s for s in client.get("/soumissions", headers=prof).json() if s["id"] == 1)
    assert copie["note_finale_humaine"] != 0


def test_action_sur_copie_inexistante(client, prof):
    assert client.post("/soumissions/9999/noter", headers=prof, json={"note": 10}).status_code == 404


# ─── /stats : l'enseignant ne compte que ses devoirs, l'admin voit tout ────────
def test_stats_limitees_aux_devoirs_de_l_enseignant(client, prof, autre_prof, admin, copie_autre_devoir):
    _, sid = copie_autre_devoir
    client.post(f"/soumissions/{sid}/noter", headers=autre_prof, json={"note": 4})
    marie = client.get("/stats", headers=prof).json()
    paul = client.get("/stats", headers=autre_prof).json()
    tout = client.get("/stats", headers=admin).json()
    assert paul["total"] == 1 and paul["moyenne"] == 4.0 and paul["pending"] == 0
    assert tout["total"] == marie["total"] + paul["total"]
    assert tout["pending"] == marie["pending"] + paul["pending"]
