"""
Génération de questions de cours à partir d'un PDF (pôle Génération).

Circuit : extraction du texte → nettoyage → sections couvrant tout le document →
une requête par section, sortie contrainte par un schéma JSON (GEN-01) → contrôles :
  - la `source` doit être une citation du texte de la section (GEN-02) ;
  - pas de question en double dans le test (GEN-01) ;
  - une section dont le JSON est invalide est redemandée une fois.
Chaque appel produit un rapport chiffré (JSON valide du premier coup, questions
écartées et pourquoi) : voir `generer_questions_pdf` et scripts/mesurer_generation.py.
"""

import os
import re
import json
import logging
import time
import unicodedata
from collections import Counter
from difflib import SequenceMatcher

from dotenv import load_dotenv
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_ollama import ChatOllama
from langchain_core.messages import HumanMessage
from ollama import ResponseError

from .extraction import extraire_texte
from .nlp import detecter_langue
from .themes import Theme, detecter_themes, theme_de_la_source

load_dotenv()

logger = logging.getLogger(__name__)

OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.1:8b")
NUM_QUESTIONS = int(os.getenv("NUM_QUESTIONS", "10"))
SECTION_CHAR_SIZE = int(os.getenv("SECTION_CHAR_SIZE", "1800"))
OLLAMA_NUM_CTX = int(os.getenv("OLLAMA_NUM_CTX", "8192"))
# Basse température : des questions fidèles au cours plutôt que créatives (l'ancienne
# valeur 0,7 favorisait les reformulations et les sources inventées).
OLLAMA_TEMPERATURE = float(os.getenv("OLLAMA_TEMPERATURE", "0.2"))

# Contrôle des citations (GEN-02) : part minimale des mots de la source retrouvés à la
# suite dans le texte. 1,0 = citation exacte ; un peu moins tolère les artefacts
# d'extraction (formules, césures) sans accepter une paraphrase.
SEUIL_CITATION = 0.8
MOTS_MIN_CITATION = 4        # une « source » de 2 mots se retrouve partout : pas une preuve
SEUIL_DOUBLON = 0.85         # similarité de deux questions au-delà de laquelle on garde la 1re
RELANCES_THEME = 2            # GEN-06 : sections essayées pour un thème resté sans question
# Longueur maximale de chaque champ, imposée par la grammaire d'Ollama : un petit modèle qui
# boucle (« g(f(x)) \n g(f(x)) \n … » jusqu'à num_predict) rend sinon un JSON tronqué après
# plusieurs minutes. Coupé à cette longueur, le JSON reste valide.
LONGUEUR_MAX = {"question": 500, "raisonnement": 1200, "reponse": 1200, "source": 800}


# GEN-05 : taxonomie de Bloom révisée (Anderson et Krathwohl, 2001), du plus simple au plus exigeant
BLOOM = ["memoriser", "comprendre", "appliquer", "analyser", "evaluer", "creer"]
DIFFICULTES = ["facile", "moyen", "difficile"]

# Verbes d'action typiques de chaque niveau : niveau de repli quand le modèle n'en donne pas
# un valide, et indice de cohérence dans le rapport (accord modèle / verbe de la question).
_VERBES_BLOOM = {   # français, puis anglais (ING-05 : un cours en anglais donne des questions en anglais)
    "memoriser": r"d[ée]finir|d[ée]finition|citer|nommer|[ée]noncer|rappeler|quel(le)?s? (est|sont)|qu'est-ce que|donner la d[ée]finition|lister|identifier"
                 r"|\bdefine\b|\bstate\b|\brecall\b|\bname\b|\blist\b|what (is|are)\b",
    "comprendre": r"expliquer|pourquoi|d[ée]crire|interpr[ée]ter|reformuler|illustrer|r[ée]sumer|que signifie"
                  r"|\bexplain|\bwhy\b|\bdescribe|\binterpret|\bsummari[sz]e",
    "appliquer": r"calculer|d[ée]terminer|r[ée]soudre|appliquer|utiliser|montrer que|d[ée]river|tracer|construire le tableau"
                 r"|\bcalculate|\bcompute|\bdetermine|\bsolve|\bapply|\buse\b|\bshow that",
    "analyser": r"comparer|distinguer|analyser|diff[ée]rence|relation entre|lien entre|classer|d[ée]composer"
                r"|\bcompare|\bdistinguish|\banaly[sz]e|\bdifference|relationship between|\bclassify",
    "evaluer": r"justifier|[ée]valuer|critiquer|discuter|argumenter|est-il (vrai|correct)|valider|d[ée]montrer"
               r"|\bjustify|\bevaluate|\bassess|\bcriti(que|cize)|\bargue|\bprove\b|is it (true|correct)",
    "creer": r"proposer|concevoir|imaginer|inventer|[ée]laborer|cr[ée]er|formuler une hypoth[èe]se"
             r"|\bpropose|\bdesign\b|\bdevise (a|an)\b|\bcreate|formulate a hypothesis",
}


def bloom_par_verbe(question: str) -> str | None:
    """Niveau de Bloom suggéré par le verbe d'action de la question (le plus exigeant trouvé)."""
    q = (question or "").lower()
    trouves = [niveau for niveau, motif in _VERBES_BLOOM.items() if re.search(motif, q)]
    return max(trouves, key=BLOOM.index) if trouves else None


def _normaliser(valeur, permis: list[str]) -> str | None:
    """« Mémoriser », « EVALUER », « Évaluer » → valeur du vocabulaire, None si inconnue."""
    v = unicodedata.normalize("NFKD", str(valeur or "")).encode("ascii", "ignore").decode().lower().strip()
    v = {"se souvenir": "memoriser", "connaitre": "memoriser", "connaissance": "memoriser",
         "comprehension": "comprendre", "application": "appliquer", "analyse": "analyser",
         "evaluation": "evaluer", "creation": "creer", "moyenne": "moyen"}.get(v, v)
    return v if v in permis else None


def annoter_niveaux(q: dict) -> dict:
    """
    GEN-05 : bloom et difficulte valides sur chaque question ; bloom_origine dit d'où vient
    le niveau. bloom_verbe garde l'avis de la règle sur le verbe, pour comparer les deux
    méthodes à l'annotation d'un enseignant (scripts/accord_gen05.py).
    """
    bloom = _normaliser(q.get("bloom"), BLOOM)
    q["bloom_verbe"] = bloom_par_verbe(q.get("question", ""))
    q["bloom_origine"] = "modele" if bloom else "verbe"
    q["bloom"] = bloom or q["bloom_verbe"] or "comprendre"
    q["difficulte"] = _normaliser(q.get("difficulte"), DIFFICULTES) or "moyen"
    return q


def schema_questions(n: int) -> dict:
    """Schéma JSON imposé au modèle (grammaire d'Ollama) : n questions au plus, champs obligatoires."""
    return {
        "type": "object",
        "properties": {"questions": {"type": "array", "maxItems": n, "items": {
            "type": "object",
            "properties": {
                **{champ: {"type": "string", "maxLength": taille} for champ, taille in LONGUEUR_MAX.items()},
                "bloom": {"type": "string", "enum": BLOOM},
                "difficulte": {"type": "string", "enum": DIFFICULTES},
            },
            "required": ["question", "raisonnement", "reponse", "source", "bloom", "difficulte"],
        }}},
        "required": ["questions"],
    }


def _distribute_questions(sections: list, total: int) -> list[int]:
    """Répartit `total` questions sur les sections, pour couvrir tout le document.

    S'il y a plus de sections que de questions à générer (cas attendu avec des
    petites sections), une seule question est attribuée à `total` sections choisies
    uniformément sur le document, les autres reçoivent 0 (pas de minimum de 1 partout,
    sinon la somme dépasserait `total` sans pouvoir redescendre).
    """
    n = len(sections)
    if n == 0:
        return []

    if n >= total:
        counts = [0] * n
        step = n / total
        for i in range(total):
            idx = min(round(i * step), n - 1)
            counts[idx] += 1
        return counts

    lengths = [len(s.page_content) for s in sections]
    total_len = sum(lengths)
    counts = [max(1, round(total * length / total_len)) for length in lengths]

    diff = total - sum(counts)
    i = 0
    while diff != 0:
        idx = i % n
        if diff > 0:
            counts[idx] += 1
            diff -= 1
        elif counts[idx] > 1:
            counts[idx] -= 1
            diff += 1
        i += 1
    return counts


def repartir_par_themes(themes: list[Theme], nb_sections: int,
                        total: int) -> tuple[list[int], list[list[str]]]:
    """
    GEN-06 : nombre de questions par section, et thèmes à couvrir dans chaque section.

    1. Chaque thème reçoit une question, dans la section où il pèse le plus.
    2. Les questions restantes vont aux thèmes au prorata de leur place dans le cours.
    3. Dans un thème, on passe d'une section à l'autre (part du thème décroissante)
       plutôt que de reposer plusieurs questions sur le même passage.
    """
    counts = [0] * nb_sections
    consignes: list[list[str]] = [[] for _ in range(nb_sections)]
    themes = themes[:total]
    places: dict[int, list[int]] = {th.id: [] for th in themes}

    def placer(th: Theme, s: int):
        counts[s] += 1
        places[th.id].append(s)
        if th.libelle() not in consignes[s]:
            consignes[s].append(th.libelle())

    for th in themes:
        placer(th, max(th.sections, key=lambda s: (th.sections[s], -s)))

    reste = total - len(themes)
    poids = sum(th.poids for th in themes) or 1.0
    parts = [th.poids / poids * reste for th in themes]
    extra = [int(p) for p in parts]
    for i in sorted(range(len(themes)), key=lambda i: extra[i] - parts[i])[:reste - sum(extra)]:
        extra[i] += 1
    for th, n in zip(themes, extra):
        for _ in range(n):
            placer(th, min(th.sections, key=lambda s: (places[th.id].count(s), -th.sections[s], s)))
    return counts, consignes


_ECHAPPEMENT_UNICODE = re.compile(r"\\u[0-9a-fA-F]{4}")


def _escape_stray_backslashes(raw: str) -> str:
    """Le modèle écrit souvent du LaTeX brut (\\frac, \\theta...) sans doubler le
    backslash comme demandé. JSON interprète alors \\f, \\n, \\t... comme des
    caractères de contrôle, corrompant la formule (ex: "\\frac" devient "\\x0crac").
    On double tout backslash isolé, en laissant intactes les paires \\" et \\\\
    déjà correctement échappées (sans quoi on les casserait en les retraitant)."""
    out = []
    i, n = 0, len(raw)
    while i < n:
        if raw[i] == "\\" and i + 1 < n and raw[i + 1] in '"\\':
            out.append(raw[i:i + 2])
            i += 2
        elif raw[i] == "\\" and _ECHAPPEMENT_UNICODE.match(raw, i):
            # é est un caractère échappé valide (é), pas du LaTeX : on le garde.
            # \underline, \upsilon… ne sont pas suivis de 4 chiffres hexadécimaux.
            out.append(raw[i:i + 6])
            i += 6
        elif raw[i] == "\\":
            out.append("\\\\")
            i += 1
        else:
            out.append(raw[i])
            i += 1
    return "".join(out)


_TEXT_CMD_RE = re.compile(r'\\text\{(\\[a-zA-Z]+)\}')
_BARE_CMD_RE = re.compile(r'(?<![\\a-zA-Z])(cdot|hbar|times|nabla|partial|infty|forall|exists|langle|rangle)(?![a-zA-Z])')


def _fix_model_questions(questions: list[dict]) -> list[dict]:
    """Corrige les erreurs LaTeX fréquentes générées par le modèle."""
    for q in questions:
        for field in ('reponse', 'raisonnement', 'source'):
            val = q.get(field) or ''
            if not val:
                continue
            # \text{\rangle} → \rangle  (KaTeX refuse les commandes LaTeX dans \text{})
            val = _TEXT_CMD_RE.sub(r'\1', val)
            # `cdot` → `\cdot`, `hbar` → `\hbar`, etc.
            val = _BARE_CMD_RE.sub(r'\\\1', val)
            # Nettoie les caractères de remplacement résiduels
            val = val.replace('□', '').replace('�', '')
            q[field] = val
    return questions


def _parse_model_response(content: str) -> list[dict] | None:
    """Extrait les questions de la réponse JSON du modèle (None si JSON invalide).

    Accepte {"questions": [...]}, un autre objet dont la première valeur est la liste,
    directement [...], ou une question seule. Les petits modèles produisent parfois
    une liste mêlant objets et chaînes ({"questions": [{...}, "source"]}) : on ne
    garde que les objets qui ont une question.
    """
    try:
        data = json.loads(_escape_stray_backslashes(content))
    except json.JSONDecodeError:
        return None
    if isinstance(data, dict):
        if "questions" in data:
            items = data["questions"]
        elif "question" in data:
            items = [data]
        else:
            items = next(iter(data.values()), [])
    else:
        items = data
    if isinstance(items, dict):
        items = [items]
    if not isinstance(items, list):
        return []
    return [q for q in items if isinstance(q, dict) and str(q.get("question") or "").strip()]


_COMMANDE_LATEX = re.compile(r"\\[a-zA-Z]+")
_CESURE = re.compile(r"(\w)-\s*\n\s*(\w)")


def _mots(texte: str) -> list[str]:
    """Mots normalisés pour comparer une citation au texte : casse, accents composés,
    apostrophes, césures de fin de ligne et commandes LaTeX ($\\frac$, $x^2$…) neutralisés."""
    texte = unicodedata.normalize("NFKC", texte or "")
    texte = _CESURE.sub(r"\1\2", texte)
    texte = _COMMANDE_LATEX.sub(" ", texte).replace("’", "'")
    texte = re.sub(r"[\^_{}]", "", texte)       # $x^2$ s'extrait « x2 » de la couche texte
    return re.findall(r"\w+", texte.lower())


def verifier_source(source: str, texte: str) -> str | None:
    """
    GEN-02 : « exacte » si les mots de la source se suivent tels quels dans le texte,
    « approchee » si une suite d'au moins SEUIL_CITATION de ses mots s'y trouve
    (artefacts d'extraction), None sinon (paraphrase, source inventée ou trop courte).
    """
    mots_source, mots_texte = _mots(source), _mots(texte)
    if len(mots_source) < MOTS_MIN_CITATION:
        return None
    n = len(mots_source)
    if any(mots_texte[i:i + n] == mots_source for i in range(len(mots_texte) - n + 1)):
        return "exacte"
    bloc = SequenceMatcher(None, mots_source, mots_texte, autojunk=False).find_longest_match(
        0, n, 0, len(mots_texte))
    return "approchee" if bloc.size / n >= SEUIL_CITATION else None


def _sans_doublons(questions: list[dict]) -> tuple[list[dict], int]:
    """GEN-01 : aucune question en double dans un test. Garde la première de chaque groupe."""
    gardees, cles, ecartees = [], [], 0
    for q in questions:
        cle = " ".join(_mots(q.get("question", "")))
        if any(cle == c or SequenceMatcher(None, cle, c).ratio() >= SEUIL_DOUBLON for c in cles):
            ecartees += 1
            continue
        cles.append(cle)
        gardees.append(q)
    return gardees, ecartees


CONSIGNE_LANGUE = {   # ING-05 : les questions sont posées dans la langue du cours
    "fr": "",
    "en": ("Le cours est en anglais : rédige les champs \"question\", \"raisonnement\" et \"reponse\" en "
           "anglais. Le champ \"source\" reste une citation exacte du texte anglais ; \"bloom\" et "
           "\"difficulte\" gardent les valeurs françaises de la liste ci-dessous.\n"),
}


def _consigne_themes(themes: list[str] | None) -> str:
    """GEN-06 : thèmes du cours présents dans ce passage, à couvrir par les questions."""
    if not themes:
        return ""
    liste = "\n".join(f"- {t}" for t in themes)
    return ("Thèmes du cours présents dans ce passage (pose au moins une question sur chacun, "
            f"à partir du passage seulement) :\n{liste}\n\n")


def _build_prompt(filename: str, n_questions: int, text: str, langue: str = "fr",
                  themes: list[str] | None = None) -> str:
    consigne_themes = _consigne_themes(themes)
    return f"""Tu es un expert pédagogique. À partir du texte suivant extrait du document "{filename}", génère exactement {n_questions} couples question-réponse pertinents pour un examen.
{CONSIGNE_LANGUE.get(langue, "")}
Retourne uniquement un objet JSON valide avec une clé "questions" contenant un tableau, sous ce format exact (respecte cet ordre de champs) :
{{"questions": [{{"question": "...", "raisonnement": "...", "reponse": "...", "source": "...", "bloom": "...", "difficulte": "..."}}, ...]}}

Règles strictes :
- N'utilise QUE les informations présentes littéralement dans le texte ci-dessous.
- INTERDICTION ABSOLUE d'inventer un exercice, un numéro d'exercice ("Exercice 3a", "4d", etc.) ou un énoncé de calcul qui n'apparaît pas mot pour mot dans le texte. Si un tel numéro ou énoncé n'est pas présent dans le texte, ne le mentionne pas.
- Ne pose des questions QUE sur des définitions, théorèmes ou propriétés explicitement énoncés dans le texte ci-dessous. Pas de question de calcul ou d'exercice à résoudre, sauf si l'énoncé ET toutes les données nécessaires figurent littéralement dans le texte.
- Le champ "source" doit être une CITATION EXACTE, mot pour mot, d'une phrase ou portion de phrase du texte — jamais une reformulation, un résumé ou une paraphrase.
- Si tu ne trouves aucune phrase du texte à citer mot pour mot comme source, n'inclus pas cette question.
- Le champ "raisonnement" : pour une question de calcul ou de démonstration mathématique, déroule ici les étapes intermédiaires. Pour une question non mathématique, laisse une chaîne vide "".
- Le champ "reponse" ne doit contenir QUE la conclusion finale (le résultat, la définition, l'explication), jamais les étapes intermédiaires : celles-ci vont uniquement dans "raisonnement".
- Toute formule ou expression mathématique (dans "raisonnement", "reponse" ET "source") doit être encadrée par $...$ (en ligne) ou $$...$$ (bloc), jamais en texte brut (pas de "x^2" ou "1/2", écris plutôt $x^2$ ou $\\frac{{1}}{{2}}$). Échappe bien chaque backslash LaTeX en JSON (\\\\frac, pas \\frac).
- Règles LaTeX strictes : toujours écrire le backslash devant les commandes ($\\cdot$ jamais $cdot$, $\\hbar$ jamais $hbar$, $\\nabla$ jamais $nabla$, etc.). Ne jamais mettre une commande LaTeX à l'intérieur de \\text{{}} — par exemple $\\langle x \\rangle$ est correct, $\\text{{\\langle}} x \\text{{\\rangle}}$ est interdit.

Annotation de chaque question :
- "bloom" : le niveau de la taxonomie de Bloom que la question sollicite chez l'élève
  - "memoriser" : restituer une définition, un énoncé, un fait (définir, citer, énoncer)
  - "comprendre" : expliquer, reformuler, interpréter avec ses mots (expliquer pourquoi, décrire)
  - "appliquer" : utiliser une règle ou une méthode dans une situation donnée (calculer, déterminer)
  - "analyser" : décomposer, comparer, relier des notions (comparer, distinguer, quel lien entre)
  - "evaluer" : juger, justifier, critiquer une affirmation (justifier, discuter, est-ce correct)
  - "creer" : produire quelque chose de nouveau à partir du cours (proposer, concevoir)
- "difficulte" : "facile" (une notion, réponse directe), "moyen" (deux notions ou une étape de
  raisonnement), "difficile" (plusieurs étapes ou notions à combiner)
Varie les niveaux : pas uniquement des questions "memoriser".

Les questions doivent tester la compréhension du contenu, pas la mémorisation brute.
Les réponses doivent être complètes et précises.

{consigne_themes}Texte :
{text}
"""


class Section:
    """Morceau du cours envoyé au modèle (page_content, comme les documents LangChain)."""
    def __init__(self, page_content: str):
        self.page_content = page_content


def _texte_du_pdf(file_bytes: bytes) -> str:
    """Texte structuré du cours (ING-02, ING-03) ; remplacé par une doublure dans les tests."""
    return extraire_texte(file_bytes)


def decouper_sections(texte: str, taille: int = SECTION_CHAR_SIZE) -> list[Section]:
    """
    Sections couvrant tout le cours, sans retrieval (ING-02), qui suivent sa structure (ING-03) :
    une section commence de préférence à un titre « # » ou « ## » ; une section qui reprend
    au milieu d'une partie est précédée du titre de cette partie, pour que le modèle sache
    de quoi parle le passage.
    """
    blocs = [b.strip() for b in texte.split("\n\n") if b.strip()]
    decoupe = RecursiveCharacterTextSplitter(chunk_size=taille, chunk_overlap=0)
    sections, courant, titre = [], [], None

    def fermer():
        if courant:
            sections.append(Section("\n\n".join(courant)))
            courant.clear()

    for bloc in blocs:
        grand_titre = re.match(r"#{1,2} ", bloc) is not None
        longueur = sum(len(b) + 2 for b in courant)
        if courant and (longueur + len(bloc) > taille or (grand_titre and longueur >= taille // 2)):
            fermer()
            if titre and not bloc.startswith("#"):
                courant.append(f"{titre} (suite)")
        if bloc.startswith("#"):
            titre = bloc
        for morceau in (decoupe.split_text(bloc) if len(bloc) > taille else [bloc]):
            if courant and sum(len(b) + 2 for b in courant) + len(morceau) > taille:
                fermer()
                if titre and not morceau.startswith("#"):
                    courant.append(f"{titre} (suite)")
            courant.append(morceau)
    fermer()
    return sections


def _sections_du_pdf(file_bytes: bytes) -> list[Section]:
    return decouper_sections(_texte_du_pdf(file_bytes))


# Relance plus chaude : à 0,2, un petit modèle qui a bouclé reboucle à l'identique
TEMPERATURE_RELANCE = max(OLLAMA_TEMPERATURE, 0.7)


def _llm(demande: int, temperature: float = OLLAMA_TEMPERATURE) -> ChatOllama:
    return ChatOllama(model=OLLAMA_MODEL, base_url=OLLAMA_BASE_URL,
                      format=schema_questions(demande), temperature=temperature,
                      num_ctx=OLLAMA_NUM_CTX,
                      # Plafond de sortie : un modèle qui boucle s'arrête au lieu de bloquer
                      num_predict=600 * demande + 400)


def _demander(demande: int, prompt: str, rapport: dict,
              temperature: float = OLLAMA_TEMPERATURE) -> list[dict] | None:
    """Un appel au modèle, relancé une fois, plus chaud, si le JSON est invalide.

    Une erreur renvoyée par le modèle (ex. Ollama « token repeat limit reached »
    quand il boucle) compte comme un essai raté : sans cela, une seule section
    fait échouer toute la génération. Ollama injoignable reste une erreur.
    """
    for essai, t in ((1, temperature), (2, max(temperature, TEMPERATURE_RELANCE))):
        t0 = time.monotonic()
        try:
            contenu = _llm(demande, t).invoke([HumanMessage(content=prompt)]).content
        except ResponseError as e:
            rapport["duree_modele_s"] += time.monotonic() - t0
            rapport["erreurs_modele"] += 1
            logger.warning("[GEN] Erreur du modèle (essai %d) : %s", essai, e)
            continue
        rapport["duree_modele_s"] += time.monotonic() - t0
        logger.debug("[GEN] Réponse brute (essai %d) : %r", essai, contenu)
        questions = _parse_model_response(contenu)
        if questions is not None:
            if essai == 1:
                rapport["json_valide_premier_coup"] += 1
            return questions
    rapport["json_invalide_apres_relance"] += 1
    return None


def _valider(recues: list[dict], texte: str, rapport: dict) -> list[dict]:
    """Contrôles GEN-01 / GEN-02 / GEN-05 des questions reçues pour une section de `texte`."""
    rapport["questions_recues"] += len(recues)
    valides = []
    for q in _fix_model_questions(recues):
        if not str(q.get("reponse") or "").strip():
            rapport["ecartees_sans_reponse"] += 1
            continue
        verdict = verifier_source(str(q.get("source") or ""), texte)
        if verdict is None:
            rapport["ecartees_source_introuvable"] += 1
            if len(rapport["exemples_ecartes"]) < 10:   # pour juger le contrôle à la main
                rapport["exemples_ecartes"].append({"question": q.get("question"), "source": q.get("source")})
            continue
        q["source_verifiee"] = verdict
        valides.append(annoter_niveaux(q))
    return valides


def generer_questions_pdf(file_bytes: bytes, filename: str,
                          nb_questions: int | None = None) -> tuple[list[dict], dict]:
    """
    Génère les questions d'un PDF et renvoie (questions, rapport).

    Chaque question garde question, raisonnement, reponse, source, plus
    source_verifiee (« exacte » ou « approchee »). Le rapport donne les mesures de
    GEN-01 et GEN-02 : JSON valide du premier coup, questions écartées et pourquoi.
    """
    total = nb_questions if nb_questions and nb_questions > 0 else NUM_QUESTIONS
    debut = time.monotonic()
    sections = _sections_du_pdf(file_bytes)
    # ING-05 : langue du cours, d'après tout le texte (les sections seules peuvent n'être que des formules)
    langue = detecter_langue(" ".join(s.page_content for s in sections), defaut="fr")
    rapport = {"fichier": filename, "modele": OLLAMA_MODEL, "demandees": total, "langue": langue,
               "sections": len(sections), "sections_interrogees": 0,
               "json_valide_premier_coup": 0, "json_invalide_apres_relance": 0,
               "erreurs_modele": 0,
               "questions_recues": 0, "ecartees_sans_reponse": 0,
               "ecartees_source_introuvable": 0, "ecartees_doublon": 0,
               "sources_exactes": 0, "sources_approchees": 0,
               "duree_modele_s": 0.0, "exemples_ecartes": []}

    # GEN-06 : thèmes du cours (BERTopic), au plus un par question demandée
    analyse = detecter_themes(sections, langue, nb_max=total)
    themes, paras = analyse if analyse else ([], [])
    if themes:
        repartition, consignes = repartir_par_themes(themes, len(sections), total)
    else:
        repartition, consignes = _distribute_questions(sections, total), [[] for _ in sections]

    def etiqueter(q: dict, i: int) -> dict:
        t = theme_de_la_source(q.get("source", ""), i, paras) if themes else None
        q["theme"] = themes[t].libelle() if t is not None else None
        q["_theme"] = t
        return q

    candidates_par_section = []
    for i, (section, n) in enumerate(zip(sections, repartition)):
        if n == 0:
            continue
        rapport["sections_interrogees"] += 1
        # Une question de plus que nécessaire : les contrôles en écartent une partie
        demande = n + 1
        recues = _demander(demande, _build_prompt(filename, demande, section.page_content, langue,
                                                  consignes[i]), rapport)
        if recues is None:
            continue
        valides = [etiqueter(q, i) for q in _valider(recues, section.page_content, rapport)]
        candidates_par_section.append((valides, n))

    # Doublons sur l'ensemble du test, puis n questions au plus par section
    toutes, rapport["ecartees_doublon"] = _sans_doublons(
        [q for valides, _ in candidates_par_section for q in valides])
    gardees_ids = {id(q) for q in toutes}
    questions = []
    for valides, n in candidates_par_section:
        questions.extend([q for q in valides if id(q) in gardees_ids][:n])
    questions = questions[:total]

    # GEN-06 : un thème resté sans question (questions écartées par les contrôles) est
    # redemandé sur les sections où il pèse le plus, RELANCES_THEME au plus
    for th in themes:
        if any(q["_theme"] == th.id for q in questions):
            continue
        nouvelle = None
        for s in sorted(th.sections, key=lambda s: (-th.sections[s], s))[:RELANCES_THEME]:
            rapport["relances_theme"] = rapport.get("relances_theme", 0) + 1
            rapport["sections_interrogees"] += 1      # un appel de plus, compté pour GEN-01
            recues = _demander(2, _build_prompt(filename, 2, sections[s].page_content, langue,
                                                [th.libelle()]), rapport)
            nouvelles = [etiqueter(q, s) for q in _valider(recues or [], sections[s].page_content, rapport)]
            nouvelle = next((q for q in nouvelles if q["_theme"] == th.id
                             and len(_sans_doublons(questions + [q])[0]) == len(questions) + 1), None)
            if nouvelle is not None:
                break
        if nouvelle is None:
            continue
        if len(questions) >= total:
            # on retire une question du thème qui en a le plus, s'il en a au moins deux
            par_theme = Counter(q["_theme"] for q in questions)
            plus_servi, n = par_theme.most_common(1)[0]
            if n < 2:
                continue
            questions.remove(next(q for q in reversed(questions) if q["_theme"] == plus_servi))
        questions.append(nouvelle)

    par_theme = Counter(q["_theme"] for q in questions)
    for q in questions:
        q.pop("_theme", None)
    rapport["themes"] = [{"id": th.id, "mots": th.mots, "poids": th.poids,
                          "questions": par_theme[th.id]} for th in themes] or None
    rapport["themes_couverts"] = (f"{sum(t['questions'] > 0 for t in rapport['themes'])}"
                                  f"/{len(themes)}") if themes else None

    rapport["obtenues"] = len(questions)
    rapport["sources_exactes"] = sum(q["source_verifiee"] == "exacte" for q in questions)
    rapport["sources_approchees"] = len(questions) - rapport["sources_exactes"]
    # GEN-05 : répartition des niveaux, et accord du modèle avec le verbe de la question
    rapport["bloom"] = {b: sum(q["bloom"] == b for q in questions) for b in BLOOM}
    rapport["difficulte"] = {d: sum(q["difficulte"] == d for q in questions) for d in DIFFICULTES}
    comparables = [q for q in questions if q["bloom_origine"] == "modele" and q["bloom_verbe"]]
    rapport["bloom_accord_verbe"] = (f"{sum(q['bloom'] == q['bloom_verbe'] for q in comparables)}"
                                     f"/{len(comparables)}")
    rapport["duree_modele_s"] = round(rapport["duree_modele_s"], 1)
    rapport["duree_s"] = round(time.monotonic() - debut, 1)
    logger.info("[GEN] %s", json.dumps(rapport, ensure_ascii=False))
    return questions, rapport


def ingest_and_generate_questions(file_bytes: bytes, filename: str,
                                  nb_questions: int | None = None) -> list[dict]:
    """Questions générées depuis un PDF (interface utilisée par le backend web)."""
    return generer_questions_pdf(file_bytes, filename, nb_questions)[0]
