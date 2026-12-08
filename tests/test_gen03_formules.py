"""GEN-03 : formules LaTeX des questions, de la sortie du modèle à l'affichage."""
import json
import shutil
from pathlib import Path

import pytest

from src.api import rag
from scripts import mesurer_formules

RACINE = Path(__file__).resolve().parent.parent
INDEX = (RACINE / "src" / "web" / "index.html").read_text(encoding="utf-8")


# ── Repérage des formules ────────────────────────────────────────────────────

def test_formules_tous_delimiteurs():
    texte = r"Soit $f(x)=x^2$, alors $$\int_0^1 f = \frac{1}{3}$$ et \(a\) puis \[b+c\]."
    assert rag.formules(texte) == ["f(x)=x^2", r"\int_0^1 f = \frac{1}{3}", "a", "b+c"]


def test_rien_a_signaler_si_tout_est_entre_dollars():
    assert rag.formules_non_rendues(r"La dérivée de $x^2$ est $2x$ et $\frac{1}{x}$.") == []
    assert rag.formules_non_rendues("Un texte sans aucune formule, à 5 € près.") == []


@pytest.mark.parametrize("texte, attendu", [
    (r"Calculer \frac{1}{2} + 1", r"\frac"),          # commande hors formule
    ("La dérivée de x^2 est 2x", "x^2"),              # exposant en texte
    ("Le terme u_{n+1} vaut", "u_{"),                 # indice en texte
    ("Le prix est $x^2 sans fin", "$ non fermé"),     # dollar orphelin
])
def test_formules_non_rendues(texte, attendu):
    assert attendu in rag.formules_non_rendues(texte)


# ── Corrections automatiques de la sortie du modèle ──────────────────────────

def test_le_champ_question_est_corrige():
    q = rag._fix_model_questions([{"question": r"Que vaut $\text{\langle} x \text{\rangle}$ ?",
                                   "reponse": "r"}])[0]
    assert q["question"] == r"Que vaut $\langle x \rangle$ ?"


def test_commande_sans_backslash_reparee_seulement_dans_une_formule():
    q = rag._fix_model_questions([{
        "question": "Why is it three times faster?",
        "reponse": "A partial answer: $a cdot b$ and $x times y$.",
    }])[0]
    # les mots anglais restent des mots…
    assert q["question"] == "Why is it three times faster?"
    assert q["reponse"].startswith("A partial answer")
    # … et les commandes à qui il manque le backslash sont réparées dans les formules
    assert r"$a \cdot b$" in q["reponse"] and r"$x \times y$" in q["reponse"]


def test_saut_de_ligne_json_hors_formule():
    """« \\n » gardé en texte par _escape_stray_backslashes : retour à la ligne, sauf
    dans une formule ou devant une commande (\\neq, \\nabla)."""
    brut = '{"questions": [{"question": "Ligne 1\\nLigne 2 : $a \\neq b$", "reponse": "r"}]}'
    q = rag._fix_model_questions(rag._parse_model_response(brut))[0]
    assert q["question"] == "Ligne 1\nLigne 2 : $a \\neq b$"


def test_latex_mal_echappe_par_le_modele():
    """Le modèle écrit \\frac au lieu de \\\\frac dans le JSON : la formule survit."""
    brut = r'{"questions": [{"question": "Que vaut $\frac{1}{2} \times \theta$ ?", "reponse": "r"}]}'
    q = rag._parse_model_response(brut)[0]
    assert rag.formules(q["question"]) == [r"\frac{1}{2} \times \theta"]


def test_rapport_compte_les_formules():
    m = rag.compter_formules([
        {"question": "Dériver $x^3$", "raisonnement": "", "reponse": "$3x^2$"},
        {"question": "Calculer \\frac{1}{2}", "reponse": "1/2"},
    ])
    assert m["formules"] == 2 and m["non_rendues"] == 1
    assert m["exemples"][0] == {"question": 1, "champ": "question", "extrait": r"\frac"}


def test_consigne_demande_le_latex_dans_la_question():
    prompt = rag._build_prompt("cours.pdf", 3, "texte")
    assert '(dans "question", "raisonnement" ET "reponse")' in prompt


# ── Mesure du critère (script) ───────────────────────────────────────────────

node = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js absent : KaTeX non vérifiable")


@node
def test_katex_embarque_compile_et_refuse():
    erreurs = mesurer_formules.erreurs_katex([
        {"tex": r"\int_0^1 x^2\,dx = \frac{1}{3}", "bloc": True},
        {"tex": r"\frac{1}{", "bloc": False},
        {"tex": r"\commandeinconnue x", "bloc": False},
    ])
    assert erreurs[0] is None
    assert erreurs[1] and erreurs[2]


@node
def test_mesure_sur_rapports(tmp_path):
    rapport = {"rapports": [{"fichier": "cours.pdf", "questions": [
        {"question": "Que vaut $\\frac{1}{2}+\\frac{1}{2}$ ?", "reponse": "$1$"},
        {"question": "Et $\\frac{1}{$ ?", "reponse": "x^2"},
    ]}]}
    f = tmp_path / "r.json"
    f.write_text(json.dumps(rapport), encoding="utf-8")
    m = mesurer_formules.mesurer(mesurer_formules._questions_des_rapports([f]))
    assert m["katex_verifie"]
    assert m["formules"] == 3
    assert m["non_rendues"] == 2                     # \frac{1}{ refusé, x^2 hors formule
    assert m["par_cours"]["cours.pdf"] == {"questions": 2, "formules": 3, "non_rendues": 2}


# ── Affichage sur le site ────────────────────────────────────────────────────

def test_katex_embarque_dans_le_site():
    for fichier in ("katex.min.js", "katex.min.css", "contrib/auto-render.min.js", "LICENSE"):
        assert (RACINE / "src/web/vendor/katex" / fichier).exists(), fichier
    assert 'href="vendor/katex/katex.min.css"' in INDEX
    assert 'src="vendor/katex/contrib/auto-render.min.js"' in INDEX
    # aucune dépendance à un CDN pour les formules (serveur sans Internet)
    assert "cdn.jsdelivr" not in INDEX and "cdnjs" not in INDEX
    assert "COPY src/web/vendor" in (RACINE / "Dockerfile.frontend").read_text(encoding="utf-8")


def test_formules_rendues_partout_ou_s_affiche_une_question():
    assert "formules(document.getElementById('evalBody'))" in INDEX        # élève
    assert "body.querySelectorAll('.enonce').forEach(formules)" in INDEX   # copie
    assert "out.querySelectorAll('textarea').forEach(apercu)" in INDEX     # relecture
    assert 'oninput="apercu(this)"' in INDEX
