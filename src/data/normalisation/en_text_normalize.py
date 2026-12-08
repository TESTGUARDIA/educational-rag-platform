#!/usr/bin/env python3
"""
en_text_normalize.py — text normalisation used to build dataset8_student_en (English twin of fr_text_normalize.py).

IMPORTANT: apply `prepare(text)` to any text you feed a detector trained on dataset8.
The dataset was normalised so the label cannot be read off formatting or typography
(markdown, LaTeX, titles and section headings, curly quotes, dashes, line breaks, chat openers, URLs, reference lists).
A detector trained on it has never seen those cues, so inference text must be prepared the same way.

    from en_text_normalize import prepare
    text = prepare(raw_text)        # returns None if the text is unusable (code block, LaTeX, too short)

Steps, in order (same structure as the French module):
    normalize()         strip HTML, links, URLs, markdown headers, bold/italic lines, tables, rules, list markers,
                        title and section-heading lines, trailing reference lists; unify typography; collapse whitespace
    strip_chat_frame()  remove assistant openers ("Sure, here is ...") and closers ("I hope this helps", "Let me know if ...")
    trim_to_sentence()  cut back to the last sentence end
    prepare()           all of the above, 30 to 500 words
"""
import re, html

MIN_WORDS, MAX_WORDS = 30, 500

_TAG = re.compile(r"</?[A-Za-z][^<>]{0,200}>")
_URL = re.compile(r"https?://\S+|www\.\S+")
_HDR = re.compile(r"^\s{0,3}#{1,6}\s+.*$", re.M)
_BOLD_LINE = re.compile(r"^\s*(\*{1,3}|_{1,3})[^*_\n]{1,300}(\*{1,3}|_{1,3})\s*:?\s*$", re.M)
_TABLE = re.compile(r"^\s*\|.*\|\s*$", re.M)
_RULE = re.compile(r"^\s*[-=_*~]{3,}\s*$", re.M)
_LIST = re.compile(r"^\s*(?:[-*•+–—▪●◦]|\(?\d{1,2}[.)])\s+", re.M)
_LINK = re.compile(r"\[([^\]]+)\]\((?:https?://)[^)]+\)")
_REF = re.compile(r"\[\d{1,3}\]")
# LaTeX and math markup: same rule as fr_text_normalize.py. Text carrying it is rejected on both sides rather than rewritten.
# NOTE: the first alternative also matches two dollar amounts on one line ("$5 ... $10"); in dataset8 that was most matches.
_LATEX = re.compile(r"\$[^$\n]{1,120}\$|\\\(|\\\[|\\frac|\\begin\{|\\[a-zA-Z]{2,}\{|\^\{|_\{")
_TYPO = str.maketrans({"’": "'", "‘": "'", "‚": "'", "‛": "'", "′": "'", "´": "'", "`": "'",
                       "“": '"', "”": '"', "„": '"', "‟": '"', "″": '"', "«": '"', "»": '"',
                       "\x91": "'", "\x92": "'", "\x93": '"', "\x94": '"', "\x96": "–", "\x97": "—", "\x85": "...",
                       " ": " ", " ": " ", " ": " ", " ": " ", " ": " ", " ": " ",
                       "​": "", "‌": "", "‍": "", "﻿": "", "­": "", "�": "",
                       "‒": "–", "―": "—", "−": "-", "‐": "-", "‑": "-"})

# labels a writer (or a model) puts in front of a paragraph: "Introduction: ...", "Body Paragraph 2: ..."
_LABEL = re.compile(r"^\s*(?:introduction|conclusion|body(?: paragraph)?(?: \d| one| two| three)?|paragraph \d|thesis(?: statement)?|"
                    r"title|essay|abstract|summary|answer|response)\s*(?:\([^)\n]{0,40}\))?\s*:\s*", re.I | re.M)
# a trailing reference list ("References", "Works Cited", "Bibliography" alone on a line, in the second half of the text)
_REFS_TAIL = re.compile(r"^\s*(?:references?(?: list)?|works? cited|bibliography|sources)\s*:?\s*$", re.I | re.M)
_TERMINAL = ".!?;,\"')"
_SMALL = set("a an the of and or for to in on at by with from as vs is are".split())

# conversational frame an assistant wraps around its answer
_OPENER = re.compile(
    r"^(?:"
    r"(?:sure|certainly|of course|absolutely|definitely|okay|ok|alright|great)\b[!,.]?\s*(?:thing[!.]?\s*)?"
    r"(?:here(?:'s| is| are)|i(?:'d| would| can|'ll| will)\b|below is|let me|let's)\b[^.!?:\n]{0,200}[.!?:]"
    r"|(?:sure|certainly|of course|absolutely)\s*[!.]"
    r"|here(?:'s| is| are)\s+(?:a|an|the|my|your|some|one)\b[^.!?:\n]{0,120}"
    r"\b(?:essay|response|paragraph|answer|draft|version|letter|piece|article|summary|outline|text|story|speech|example)\b[^.!?:\n]{0,120}[.!?:]"
    r"|(?:i'd be (?:happy|glad) to|i would be (?:happy|glad) to|i can help|happy to help|glad to help|great question|good question)"
    r"\b[^.!?:\n]{0,200}[.!?:]"
    r")\s*", re.I)
_CLOSER = re.compile(
    r"^(?:i hope (?:this|that|it|you)|hope (?:this|that|it) helps|let me know if|please let me know|feel free to|"
    r"if you (?:have|need|want|would like) (?:any|more|further|additional|me to)|is there anything else|would you like me to|"
    r"do you want me to|don't hesitate to|do not hesitate to|happy to help|good luck|best of luck|"
    r"(?:please )?note(?: that)?\s*:|word count\s*:|\(?(?:word count|total words?)\b)", re.I)


_FUNC_END = set("the a an of and or but to in on at for with by from as that which who is are was were be been has have had "
                "this these those its their his her our my your than between into about over under while when because if so not "
                "can could will would should may might must also very more most such".split())


def _is_heading(line, first, prev_ended=True):
    """Title or section-heading line: short, no sentence punctuation at the end.
    Title-case lines of up to 8 words, or sentence-case lines of up to 10 words that stand between two paragraphs
    (the previous line ended a sentence, the line does not end on a function word), so hard-wrapped fragments stay."""
    s = line.strip()
    if not s or s[-1] in _TERMINAL:
        return False
    words = s.rstrip(":").split()
    if first:
        return len(words) <= 15
    if not (s[0].isupper() or s[0].isdigit()):
        return False
    if len(words) <= 8:
        if len(words) <= 4 or s.endswith(":"):
            return True
        big = [w for w in words if w.lower().strip("():,'\"") not in _SMALL]
        if big and sum(w[:1].isupper() or w[:1].isdigit() for w in big) / len(big) >= 0.6:
            return True
    return len(words) <= 10 and prev_ended and words[-1].lower().strip("():,'\"") not in _FUNC_END


def _strip_headings(t):
    """Drop title / section-heading lines. A line is only dropped when the next line starts like a new sentence,
    so a hard-wrapped fragment in the middle of a sentence is never removed."""
    lines = [l for l in t.split("\n")]
    idx = [i for i, l in enumerate(lines) if l.strip()]
    if len(idx) < 2:
        return t
    drop = set()
    prev_ended = True
    for k, i in enumerate(idx):
        head = _is_heading(lines[i], k == 0, prev_ended)
        if head and k + 1 < len(idx):
            nxt = lines[idx[k + 1]].lstrip()
            if not (nxt[:1].isupper() or nxt[:1].isdigit() or nxt[:1] in "\"'(["):
                head = False
        if head:
            drop.add(i)
        else:
            prev_ended = lines[i].rstrip()[-1:] in ".!?:\"')"
    return "\n".join(l for i, l in enumerate(lines) if i not in drop)


def _cut_references(t):
    last = None
    for m in _REFS_TAIL.finditer(t):
        last = m
    if last and last.start() >= 0.4 * len(t):
        return t[:last.start()]
    return t


def normalize(text):
    """Strip markup and unify typography. Returns None for text containing code blocks or LaTeX."""
    if not isinstance(text, str) or not text:
        return None
    if "```" in text or _LATEX.search(text):
        return None
    t = html.unescape(text).replace("\r\n", "\n").replace("\r", "\n")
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
    t = t.replace("`", "'").replace("**", "").replace("__", "")
    t = re.sub(r"(?<!\w)[*#]+|[*#]+(?!\w)", " ", t)          # leftover markdown marks
    t = _REF.sub("", t)
    t = _cut_references(t)
    t = _LABEL.sub("", t)
    t = _strip_headings(t)
    t = t.replace("…", "...").translate(_TYPO)
    t = re.sub(r"(?<=\d)[–—](?=\d)", "-", t)                  # number ranges: 2–4 -> 2-4
    t = re.sub(r"\s*(?:[–—]|-{2,})\s*", " - ", t)             # em/en dashes and "--" -> " - "
    t = " ".join(t.split())
    t = re.sub(r"\s+([!?;:,.])", r"\1", t)                    # stray spaces before punctuation
    t = re.sub(r"\.{4,}", "...", t)
    return t


def strip_chat_frame(t):
    """Remove assistant-style opening and closing sentences ('Sure, here is ...', 'I hope this helps!')."""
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
