"""The word-level filter: everything that can be decided without asking anyone.

Layers, in order (the first failure wins):
1. clean: Unicode NFKC, invisible/format characters and emoji removed, whitespace collapsed,
   ALL CAPS turned into sentence case. What's left is what the tree will say.
2. empty / too long (max_chars, after cleaning)
3. letters other than Latin (also stops look-alike Cyrillic letters hiding a swear word)
4. contact details and adverts: links, e-mail addresses, @handles, phone numbers, long digit runs
5. bad words, looked for several ways so disguises don't get through:
   - each word as written, with leetspeak undone (f4ck, $hit, sh1t) and accents removed
   - repeated letters squeezed (fuuuuck)
   - by sound (phuk, fuk, kunt): ph->f, ck/c/q->k, x->ks, z->s
   - spelt out (f u c k, f.u.c.k, f-u-c-k): runs of single letters joined up
   - hidden inside other text (whatthefuck): a few stems that never occur innocently
   with a short allow list so Scunthorpe, Essex and "class" are fine.
Anything this lets through still goes to the AI check (moderation.py).
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

BLOCKLIST_FILE = Path(__file__).with_name("blocklist.txt")

LEET = str.maketrans({"0": "o", "1": "i", "!": "i", "|": "i", "3": "e", "4": "a", "@": "a",
                      "5": "s", "$": "s", "7": "t", "+": "t", "8": "b", "9": "g", "6": "g",
                      "€": "e", "£": "l", "¥": "y"})
# Characters kept in what the tree says. Everything else (emoji, symbols) is dropped.
SPEAKABLE = re.compile(r"[^A-Za-z0-9À-ɏ\s.,!?'’\-:;&()£%]")
URL = re.compile(r"(https?://|www\.|\b[a-z0-9-]+\.(com|co\.uk|uk|net|org|io|ly|me|tv|app|xyz|link)\b)", re.I)
EMAIL = re.compile(r"\S+@\S+\.\S+")
HANDLE = re.compile(r"(^|\s)@\w{2,}")
DIGITS = re.compile(r"\d")
MASKED = re.compile(r"[A-Za-z][*#]+[A-Za-z]|[A-Za-z][*#]{2,}|[*#]{2,}[A-Za-z]")  # c*nt, f**k, sh*t
WORD = re.compile(r"[a-z0-9@$!|+€£¥]+(?:'[a-z]+)?", re.I)
SUFFIXES = ("", "s", "es", "ed", "er", "ers", "ing", "in", "y", "ie", "ies", "head", "face")


@dataclass(frozen=True)
class FilterResult:
    ok: bool
    text: str          # the cleaned text (what would be spoken)
    reason: str = ""   # short code: empty, too_long, not_latin, contact, bad_word
    detail: str = ""   # for the review page only (e.g. which word); never sent back to the sender


@lru_cache(maxsize=1)
def _lists() -> tuple[frozenset[str], frozenset[str], frozenset[str], frozenset[str]]:
    """blocklist.txt sections: [words] whole words (plus common endings), [stems] any word
    starting with it, [anywhere] substrings of the squashed text, [allow] words that are fine."""
    sections: dict[str, set[str]] = {"words": set(), "stems": set(), "anywhere": set(), "allow": set()}
    current = "words"
    for line in BLOCKLIST_FILE.read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip().lower()
        if not line:
            continue
        if line.startswith("[") and line.endswith("]"):
            current = line[1:-1]
            continue
        sections[current].add(line)
    return tuple(frozenset(sections[k]) for k in ("words", "stems", "anywhere", "allow"))  # type: ignore[return-value]


def _strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def _squeeze(s: str) -> str:
    return re.sub(r"(.)\1+", r"\1", s)


def _sound(s: str) -> str:
    s = s.replace("ph", "f").replace("ck", "k").replace("q", "k").replace("x", "ks")
    s = re.sub(r"c(?![eiy])", "k", s)
    s = s.replace("z", "s")
    return _squeeze(s)


def _forms(word: str) -> set[str]:
    base = _strip_accents(word.lower()).translate(LEET)
    base = re.sub(r"[^a-z]", "", base)
    return {f for f in (base, _squeeze(base), _sound(base)) if f}


@lru_cache(maxsize=1)
def _bad_forms() -> tuple[dict[str, str], dict[str, str]]:
    """Every form of every listed word -> the listed word. A squeezed or sound-alike form is
    only used when it is still 4+ letters, so 'ass' -> 'as' and 'boob' -> 'bob' never match."""
    words, stems, _, allow = _lists()

    def derived(w: str) -> set[str]:
        return {f for f in (_squeeze(w), _sound(w)) if len(f) >= 4 and f not in allow}

    word_forms: dict[str, str] = {}
    for w in words:
        for suf in SUFFIXES:
            full = w + suf
            word_forms[full] = w
            for f in derived(full):
                word_forms.setdefault(f, w)
    stem_forms: dict[str, str] = {}
    for s in stems:
        stem_forms[s] = s
        for f in derived(s):
            stem_forms.setdefault(f, s)
    return word_forms, stem_forms


def normalise(text: str) -> str:
    """NFKC (full-width letters become plain ones) with invisible characters removed."""
    text = unicodedata.normalize("NFKC", text)
    return "".join(c for c in text if unicodedata.category(c) not in ("Cf", "Cc", "Co", "Cs") or c in "\n\t")


def clean(text: str) -> str:
    text = SPEAKABLE.sub(" ", normalise(text))
    text = re.sub(r"\s+", " ", text).strip()
    letters = [c for c in text if c.isalpha()]
    if len(letters) >= 8 and sum(c.isupper() for c in letters) / len(letters) > 0.7:
        text = text.lower()
        text = re.sub(r"(^|[.!?]\s+)([a-z])", lambda m: m.group(1) + m.group(2).upper(), text)
        text = re.sub(r"\bi\b", "I", text)
    return text


def find_bad_word(text: str) -> str | None:
    words, stems, anywhere, allow = _lists()
    word_forms, stem_forms = _bad_forms()
    tokens = WORD.findall(text)

    def check(token: str) -> str | None:
        plain = _strip_accents(token.lower())
        if plain in allow:
            return None
        for f in _forms(token):
            if f in allow:
                return None
            if f in word_forms:
                return word_forms[f]
            for s, src in stem_forms.items():
                if f.startswith(s):
                    return src
        return None

    for t in tokens:
        if (hit := check(t)):
            return hit
    # spelt out: join runs of 1-2 character pieces (f u c k, f.u.c.k, sh-it)
    pieces = re.findall(r"[^\s.\-_*,/\\]+", text)
    run: list[str] = []
    for p in pieces + [""]:
        if 0 < len(p) <= 2:
            run.append(p)
            continue
        if len(run) >= 2 and (hit := check("".join(run))):
            return hit
        run = []
    # hidden inside other text
    base = _strip_accents(text.lower()).translate(LEET)
    for allowed in allow:
        base = base.replace(allowed, " ")
    base = re.sub(r"[^a-z]", "", base)
    for squashed in (base, _squeeze(base)):
        for a in anywhere:
            if a in squashed:
                return a
    return None


def check_text(raw: str, max_chars: int) -> FilterResult:
    pre = normalise(raw)          # before cleaning: keeps $, @, * and foreign letters as clues
    text = clean(raw)
    if any(c.isalpha() and not ("A" <= _strip_accents(c) <= "z") for c in pre):
        return FilterResult(False, text, "not_latin")
    if not re.search(r"[A-Za-z]", text):
        return FilterResult(False, text, "empty")
    if len(text) > max_chars:
        return FilterResult(False, text, "too_long", f"{len(text)} chars")
    if URL.search(pre) or EMAIL.search(pre) or HANDLE.search(pre) or len(DIGITS.findall(pre)) >= 6:
        return FilterResult(False, text, "contact")
    if MASKED.search(pre):
        return FilterResult(False, text, "bad_word", "masked with * or #")
    if (hit := find_bad_word(pre) or find_bad_word(text)):
        return FilterResult(False, text, "bad_word", hit)
    return FilterResult(True, text)
