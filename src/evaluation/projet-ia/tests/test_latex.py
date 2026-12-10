"""Formules LaTeX dans la correction : réponses attendues générées (GEN-03) et saisies
des élèves avec l'éditeur de formules du site (n'a besoin ni de spaCy ni de torch)."""

import pytest

from projet_ia.verification.latex import convertir_formule, formules, latex_vers_texte
from projet_ia.verification.numerique import (
    comparer_numerique, est_reponse_purement_mathematique, vers_sympy)


@pytest.mark.parametrize("latex, attendu", [
    (r"\frac{2x}{1+x^2}", "((2x)/(1+x**(2)))"),
    (r"\sqrt{x+1}", "sqrt(x+1)"),
    (r"\sqrt[3]{x}", "root(x,3)"),
    (r"x^{2}\cdot y", "x**(2)* y"),
    (r"\left(x+1\right)^2", "(x+1)**(2)"),
    (r"\ln\left(1+x^2\right)", "log(1+x**(2))"),
    (r"x_{0}", "x_0"),
    (r"\mathrm{e}^{x}", "E**(x)"),
])
def test_conversion(latex, attendu):
    assert convertir_formule(latex) == attendu


def test_texte_avec_formules_et_texte_sans_latex():
    assert formules(r"On a $f(x)=x^2$ donc $f'(x)=2x$.") == ["f(x)=x**(2)", "f'(x)=2x"]
    assert latex_vers_texte(r"La moitié : $\frac{1}{2}$.") == "La moitié : ((1)/(2))."
    assert latex_vers_texte("Paris est la capitale") == "Paris est la capitale"
    assert latex_vers_texte(r"\frac{1}{2}") == "((1)/(2))"      # formule sans délimiteurs


# Sorties réelles de l'éditeur de formules (MathLive) pour les mêmes expressions
@pytest.mark.parametrize("reponse", [
    r"\frac{2x}{1+x^2}",
    r"$\frac{2\cdot x}{x^{2}+1}$",
    r"\frac{2x}{\left(1+x^2\right)}",
    "2x/(1+x²)",
    r"La dérivée est $\dfrac{2x}{1+x^2}$",
])
def test_formules_equivalentes_acceptees(reponse):
    r = comparer_numerique(reponse, r"$\frac{2x}{1+x^2}$")
    assert r["mode"] == "symbolique" and r["correct"], r


def test_meme_nombres_formule_fausse_refusee():
    """Mêmes nombres (2, 1, 2) : seule la comparaison symbolique voit l'erreur de signe."""
    r = comparer_numerique(r"\frac{2x}{1-x^2}", r"$\frac{2x}{1+x^2}$")
    assert r["mode"] == "symbolique" and not r["correct"]


def test_equation_et_racine():
    assert comparer_numerique(r"$y = \frac{1}{2}(x-1) + 1$", r"$y = \frac{x+1}{2}$")["correct"]
    assert comparer_numerique(r"\sqrt{16}", "4")["correct"]
    assert comparer_numerique(r"\frac{1}{2}", "0,5")["correct"]


def test_routage_vers_le_pipeline_numerique():
    assert est_reponse_purement_mathematique("x", r"$\frac{2x}{1+x^2}$")
    assert est_reponse_purement_mathematique("x", r"Elle vaut $\frac{2x}{1+x^2}$")
    assert not est_reponse_purement_mathematique(
        "x", r"La dérivée se calcule avec la règle des fonctions composées $u \circ v$")


def test_texte_libre_pas_une_expression():
    """Multiplication implicite : une phrase ne doit pas devenir un produit de symboles."""
    assert vers_sympy("Je ne sais pas") is None
    assert comparer_numerique("Paris est la capitale", "Paris est la capitale")["mode"] != "symbolique"
    assert comparer_numerique("Le résultat est 120", "120")["correct"]       # nombres, comme avant
    vers_sympy(r"\frac{1}{")                                                 # incomplet : pas d'exception
