"""
verification/latex.py
=====================
Conversion des formules LaTeX en expressions lisibles par sympy.

Les réponses attendues générées sont en LaTeX (« $\\frac{2x}{1+x^2}$ », GEN-03) et
les élèves saisissent leurs formules avec l'éditeur du site, qui produit aussi du
LaTeX. Le pipeline numérique, lui, ne lit que du texte simple (« 2x/(1+x²) »).

    latex_vers_texte("La dérivée est $\\frac{2x}{1+x^2}$")
        → "La dérivée est ((2x)/(1+x**(2)))"

Sans dépendance : sympy.parsing.latex demande antlr4 ou lark, absents de l'image.
Les commandes inconnues sont gardées sans leur backslash : le texte reste lisible
et sympy échoue proprement (le pipeline numérique se rabat alors sur les nombres).
"""

import re

# Formules délimitées : $$…$$, \[…\], $…$, \(…\)
_FORMULE = re.compile(r"\$\$(.+?)\$\$|\\\[(.+?)\\\]|\$(.+?)\$|\\\((.+?)\\\)", re.S)

_SIMPLES = {
    "cdot": "*", "times": "*", "ast": "*", "div": "/",
    "pi": " pi ", "infty": " oo ", "exponentialE": "E", "imaginaryI": "I",
    "le": "<=", "leq": "<=", "ge": ">=", "geq": ">=", "neq": "!=", "ne": "!=",
    "approx": "≈", "to": "->", "rightarrow": "->", "mapsto": "->",
    "ln": "log", "lg": "log",
    # Espacements et décorations sans valeur mathématique
    "quad": " ", "qquad": " ", "displaystyle": "", "limits": "", "nolimits": "",
}
_FONCTIONS = {"sin", "cos", "tan", "exp", "log", "sinh", "cosh", "tanh",
              "arcsin", "arccos", "arctan"}
_FRACTIONS = {"frac", "dfrac", "tfrac", "cfrac"}
_TEXTE = {"text", "mathrm", "mathit", "mathbf", "mathsf", "operatorname", "textrm", "mbox"}
_DELIMITEURS = {"left", "right", "big", "Big", "bigg", "Bigg", "bigl", "bigr", "Bigl", "Bigr"}


def _groupe(s: str, i: int) -> tuple[str, int]:
    """Argument qui commence en s[i] : {…} équilibré, une commande, ou un caractère."""
    while i < len(s) and s[i] == " ":
        i += 1
    if i >= len(s):
        return "", i
    if s[i] == "{":
        niveau, j = 0, i
        while j < len(s):
            if s[j] == "{":
                niveau += 1
            elif s[j] == "}":
                niveau -= 1
                if niveau == 0:
                    return s[i + 1:j], j + 1
            j += 1
        return s[i + 1:], len(s)
    if s[i] == "\\":
        m = re.match(r"\\([A-Za-z]+|.)", s[i:])
        return m.group(0), i + len(m.group(0))
    return s[i], i + 1


def convertir_formule(s: str) -> str:
    """Une formule LaTeX (sans ses délimiteurs) → expression au format sympy."""
    out, i = [], 0
    while i < len(s):
        c = s[i]
        if c == "\\":
            m = re.match(r"\\([A-Za-z]+|.)", s[i:])
            nom, i = m.group(1), i + len(m.group(0))
            if nom in _FRACTIONS:
                num, i = _groupe(s, i)
                den, i = _groupe(s, i)
                out.append(f"(({convertir_formule(num)})/({convertir_formule(den)}))")
            elif nom == "sqrt":
                indice = None
                if s[i:i + 1] == "[":
                    fin = s.find("]", i)
                    indice, i = s[i + 1:fin], fin + 1
                arg, i = _groupe(s, i)
                arg = convertir_formule(arg)
                out.append(f"root({arg},{convertir_formule(indice)})" if indice else f"sqrt({arg})")
            elif nom in _TEXTE:
                arg, i = _groupe(s, i)
                arg = arg.strip()
                out.append("E" if arg == "e" else f" {convertir_formule(arg)} ")
            elif nom in _DELIMITEURS:
                if s[i:i + 1] == ".":            # \left. ou \right. : délimiteur invisible
                    i += 1
            elif nom in ("{", "}"):
                out.append("(" if nom == "{" else ")")
            elif nom in _SIMPLES:
                out.append(_SIMPLES[nom])
            elif nom in _FONCTIONS:
                out.append(f" {nom}")
            elif not nom.isalpha():               # \, \; \! \  : espaces
                out.append(" " if nom in (" ", ";", ":") else "")
            else:
                out.append(f" {nom} ")            # commande inconnue : gardée lisible
        elif c == "^":
            arg, i = _groupe(s, i + 1)
            out.append(f"**({convertir_formule(arg)})")
        elif c == "_":
            arg, i = _groupe(s, i + 1)
            out.append("_" + re.sub(r"\W", "", convertir_formule(arg)))
        elif c == "{":
            out.append("(")
            i += 1
        elif c == "}":
            out.append(")")
            i += 1
        else:
            out.append(c)
            i += 1
    return re.sub(r" {2,}", " ", "".join(out)).strip()


def formules(texte: str) -> list[str]:
    """Formules délimitées d'un texte, converties, dans l'ordre."""
    return [convertir_formule(next(g for g in m.groups() if g is not None))
            for m in _FORMULE.finditer(texte or "")]


def contient_latex(texte: str) -> bool:
    return bool(_FORMULE.search(texte or "")) or bool(re.search(r"\\[A-Za-z]+", texte or ""))


def latex_vers_texte(texte: str) -> str:
    """
    Remplace chaque formule LaTeX du texte par sa conversion. Un texte qui n'est
    qu'une formule sans délimiteurs (« \\frac{1}{2} ») est converti en entier.
    Un texte sans LaTeX est rendu tel quel.
    """
    if not texte or not contient_latex(texte):
        return texte
    if _FORMULE.search(texte):
        return _FORMULE.sub(
            lambda m: convertir_formule(next(g for g in m.groups() if g is not None)), texte)
    return convertir_formule(texte)
