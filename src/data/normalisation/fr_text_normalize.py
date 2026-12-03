#!/usr/bin/env python3
"""
fr_text_normalize.py — text normalisation used to build dataset6_french_detection.

IMPORTANT: apply `prepare(text)` to any text you feed a detector trained on dataset6.
The dataset was normalised so the label cannot be read off formatting or typography
(markdown, LaTeX, guillemets, dashes, French spacing before ; : ! ?, chat openers, URLs).
A detector trained on it has never seen those cues, so inference text must be prepared the same way.

    from fr_text_normalize import prepare
    text = prepare(raw_text)        # returns None if the text is unusable (code block, too short)
"""
import re, html

MIN_WORDS, MAX_WORDS = 30, 500

_TAG = re.compile(r"<[^>]{1,200}>")
_URL = re.compile(r"https?://\S+|www\.\S+")
_HDR = re.compile(r"^\s{0,3}#{1,6}\s+.*$", re.M)
_BOLD_LINE = re.compile(r"^\s*(\*\*|__)[^*_\n]{1,120}(\*\*|__)\s*:?\s*$", re.M)
_TABLE = re.compile(r"^\s*\|.*\|\s*$", re.M)
_RULE = re.compile(r"^\s*[-=_*]{3,}\s*$", re.M)
_LIST = re.compile(r"^\s*(?:[-*•+–—]|\d{1,2}[.)])\s+", re.M)
_LINK = re.compile(r"\[([^\]]+)\]\((?:https?://)[^)]+\)")
_REF = re.compile(r"\[\d{1,3}\]")
# LaTeX and math markup: almost only produced by LLMs in this corpus, so it would leak the label.
# Text carrying it is rejected on both sides rather than rewritten.
_LATEX = re.compile(r"\$[^$\n]{1,120}\$|\\\(|\\\[|\\frac|\\begin\{|\\[a-zA-Z]{2,}\{|\^\{|_\{")
_TYPO = str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"', "„": '"',
                       " ": " ", " ": " ", " ": " ", "​": "",
                       "–": "-", "—": "-", "‒": "-"})

# conversational frame an assistant wraps around its answer
_OPENER = re.compile(
    r"^(?:bien s[ûu]r|certainement|absolument|d'accord|avec plaisir|volontiers|tout [àa] fait|voici|voil[àa]|bonjour|salut|"
    r"excellente? (?:question|id[ée]e|choix)|tr[èe]s bonne (?:question|id[ée]e)|"
    r"c'est une? (?:superbe?|excellente?|bonne|tr[èe]s bonne|belle|magnifique) (?:projet|id[ée]e|question|initiative|d[ée]marche))"
    r"\b[^.!?:\n]{0,200}[.!?:]\s*", re.I)
_CLOSER = re.compile(
    r"^(?:n'h[ée]sitez pas|n'h[ée]site pas|j'esp[èe]re que|si vous avez (?:d'autres|besoin|des questions)|si tu as (?:d'autres|besoin|des questions)|"
    r"souhaitez-vous|voulez-vous que|veux-tu que|faites-moi savoir|dites-moi si|dis-moi si|bonne (?:chance|continuation|d[ée]gustation|lecture|journ[ée]e)|"
    r"bon (?:courage|app[ée]tit|voyage))", re.I)


def normalize(text):
    """Strip markup and unify typography. Returns None for text containing code blocks or LaTeX."""
    if not isinstance(text, str) or not text:
        return None
    if "```" in text or _LATEX.search(text):
        return None
    t = html.unescape(text)
    t = _TAG.sub(" ", t)
    t = _LINK.sub(r"\1", t)
    t = _URL.sub(" ", t)
    t = _HDR.sub(" ", t)
    t = _BOLD_LINE.sub(" ", t)
    t = _TABLE.sub(" ", t)
    t = _RULE.sub(" ", t)
    t = _LIST.sub("", t)
    t = re.sub(r"(\*\*|__)(.+?)\1", r"\2", t, flags=re.S)
    t = re.sub(r"(?<![*\w])\*(?!\s)([^*\n]+?)(?<!\s)\*(?![*\w])", r"\1", t)
    t = t.replace("`", "").replace("**", "").replace("__", "")
    t = _REF.sub("", t)
    t = t.replace("…", "...").translate(_TYPO)
    t = re.sub(r"«\s*", '"', t)
    t = re.sub(r"\s*»", '"', t)
    t = " ".join(t.split())
    t = re.sub(r"\s+([!?;:,.])", r"\1", t)          # French spacing before high punctuation, stray spaces
    return t


def strip_chat_frame(t):
    """Remove assistant-style opening and closing sentences ('Bien sûr !', 'N'hésitez pas à ...')."""
    for _ in range(2):
        m = _OPENER.match(t)
        if not m or len(m.group(0).split()) > 30:
            break
        t = t[m.end():]
    for _ in range(2):
        body = t.rstrip()
        idx = max(body.rfind(". ", 0, len(body) - 1), body.rfind("! ", 0, len(body) - 1), body.rfind("? ", 0, len(body) - 1))
        if idx < 0:
            break
        last = body[idx + 2:]
        if _CLOSER.match(last) and len(last.split()) <= 40:
            t = body[:idx + 1]
        else:
            break
    return t


def trim_to_sentence(t):
    """If the text does not end on sentence punctuation, cut back to the last sentence end (when it is in the final 40%)."""
    t = t.rstrip()
    if t[-1:] in '.!?"':
        return t
    idx = max(t.rfind(". "), t.rfind("! "), t.rfind("? "), t.rfind('." '), t.rfind('" '))
    if idx >= 0.6 * len(t):
        return t[:idx + 1]
    return t


def prepare(text):
    t = normalize(text)
    if t is None:
        return None
    t = strip_chat_frame(t)
    words = t.split()
    if len(words) < MIN_WORDS:
        return None
    t = trim_to_sentence(" ".join(words[:MAX_WORDS]))
    if len(t.split()) < MIN_WORDS:
        return None
    return t
