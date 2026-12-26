"""How each word sounds, so the page can move Margaret's lips to match.

Most words come from CMUdict, a free pronunciation dictionary. Its licence is at the top of the data file.
Anything it doesn't know, such as an unusual name, is worked out from the spelling. That is only a guess,
but close enough for lips. The marks are the ones static/lips.js understands.
"""

from __future__ import annotations

import gzip
import re
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).parent / "data" / "pronunciations.txt.gz"

ONES = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()

# British spellings the dictionary lacks, as (ending, the American ending).
RESPELL = (("our", "or"), ("oured", "ored"), ("ouring", "oring"), ("ourite", "orite"), ("ise", "ize"), ("ised", "ized"), ("ising", "izing"),
           ("isation", "ization"), ("yse", "yze"), ("tre", "ter"), ("lled", "led"), ("lling", "ling"), ("ogue", "og"), ("aemia", "emia"))
ENDINGS = (("'s", "z"), ("s'", "z"), ("ing", "ɪŋ"), ("in'", "ɪn"), ("ish", "ɪʃ"), ("ly", "li"), ("ed", "d"), ("es", "z"), ("s", "z"), ("y", "i"))

# How letters usually sound in English. Longer groups come first.
SPELLED = {
    "tion": "ʃən", "sion": "ʒən", "igh": "I", "tch": "ʧ", "dge": "ʤ", "eau": "O",
    "sh": "ʃ", "ch": "ʧ", "th": "θ", "ph": "f", "ck": "k", "ng": "ŋ", "qu": "kw", "wh": "w", "gh": "",
    "ee": "i", "ea": "i", "ey": "i", "ie": "i", "ei": "A", "oo": "u", "ew": "u", "ue": "u", "ou": "W", "ow": "O", "oa": "O", "oe": "O",
    "ai": "A", "ay": "A", "oy": "Y", "oi": "Y", "au": "ɔ", "aw": "ɔ", "ar": "ɑɹ", "er": "ɜɹ", "ir": "ɜɹ", "ur": "ɜɹ", "or": "ɔɹ",
    "a": "æ", "b": "b", "c": "k", "d": "d", "e": "ɛ", "f": "f", "g": "ɡ", "h": "h", "i": "ɪ", "j": "ʤ", "k": "k", "l": "l", "m": "m",
    "n": "n", "o": "ɑ", "p": "p", "r": "ɹ", "s": "s", "t": "t", "u": "ʌ", "v": "v", "w": "w", "x": "ks", "y": "ɪ", "z": "z",
}
# Little noises the dictionary reads out as letters, or lacks.
NOISES = {"mm": "m", "mmm": "m", "hmm": "həm", "hm": "həm", "ooh": "ˈu", "aah": "ˈɑ", "ta": "tˈɑ", "cuppa": "kˈʌpə"}
LONG = {"a": "A", "e": "i", "i": "I", "o": "O", "u": "u", "y": "I"}
VOWELS = "ɑʌəæɛɪiɔuʊɜAIOWY"


@lru_cache(maxsize=1)
def _known() -> dict[str, str]:
    with gzip.open(DATA, "rt", encoding="utf-8") as file:
        return dict(line.rstrip("\n").split("\t") for line in file if not line.startswith(";;;"))


def warm_up() -> None:
    """Load the dictionary before the first visit needs it."""
    _known()


def sounds(text: str) -> list[str]:
    """The sounds of each word, one entry per word of the text. Anything unsayable, such as a dash, is empty."""
    return [_token(word) for word in text.split()]


@lru_cache(maxsize=4096)
def _token(shown: str) -> str:
    shown = shown.lower().replace("\u2019", "'").replace("\u2018", "'")
    return "".join(_number(int(part)) if part.isdigit() else _word(part) for part in re.findall(r"\d+|[a-z']+", _plain(shown)))


def _plain(word: str) -> str:
    """Drop accents, so that cafe with an accent is still found."""
    import unicodedata

    return "".join(c for c in unicodedata.normalize("NFKD", word) if not unicodedata.combining(c))


def _number(n: int) -> str:
    if n < 20:
        return _word(ONES[n])
    if n < 100:
        return _word(TENS[n // 10 - 2]) + (_word(ONES[n % 10]) if n % 10 else "")
    if n < 1000:
        return _word(ONES[n // 100]) + _word("hundred") + (_word("and") + _number(n % 100) if n % 100 else "")
    if 1100 <= n < 2100 and n % 100:  # years: nineteen fifty-two
        return _number(n // 100) + _number(n % 100)
    return "".join(_word(ONES[int(digit)]) for digit in str(n))


def _word(word: str) -> str:
    known = _known()
    if word in NOISES:
        return NOISES[word]
    if word in known:
        return known[word]
    word = word.strip("'")
    if not word:
        return ""
    return _look_up(word) or _spell(word)


def _look_up(word: str) -> str:
    """Try the word itself, a respelling, a shorter form, then two words joined together."""
    known = _known()
    if word in known:
        return known[word]
    for british, american in RESPELL:
        if word.endswith(british) and word[: -len(british)] + american in known:
            return known[word[: -len(british)] + american]
    for ending, sound in ENDINGS:
        stem = word[: -len(ending)]
        if not word.endswith(ending) or len(stem) < 2:
            continue
        for whole in (stem, stem + "e", stem[:-1] if stem[-1:] == stem[-2:-1] else stem, stem[:-1] + "y" if stem.endswith("i") else stem):
            if whole in known:
                return known[whole] + sound
    for cut in range(3, len(word) - 2):
        if word[:cut] in known and word[cut:] in known:
            return known[word[:cut]] + known[word[cut:]]
    return ""


def _spell(word: str) -> str:
    word = word.replace("'", "")
    if len(word) > 1 and not re.search("[aeiouy]", word):  # initials, such as TV
        return "".join(_known().get(letter, "") for letter in word)
    word = re.sub(r"([^aeiou])\1", r"\1", word)
    word = re.sub(r"^(k|g|p)(?=n)|^w(?=r)|^p(?=s)", "", word)
    magic = re.search(r"([aiouy])([^aeiouywx])e$", word)  # the e in "cake" is silent and makes the a long
    out, at = [], 0
    while at < len(word):
        if magic and at == magic.start():
            out.append(LONG[magic[1]] + SPELLED[magic[2]] if magic[2] not in "cg" else LONG[magic[1]] + ("s" if magic[2] == "c" else "ʤ"))
            break
        rest = word[at:]
        if rest[0] in "cg" and rest[1:2] and rest[1] in "eiy" and not rest.startswith("ch"):
            out.append("s" if rest[0] == "c" else "ʤ"); at += 1; continue
        if rest == "y" and at:
            out.append("i"); break
        if rest == "e" and at > 1:
            break
        if rest in ("a", "o") and at > 1:
            out.append("ə" if rest == "a" else "O"); break
        if rest[0] == "y" and not at:
            out.append("j"); at += 1; continue
        size = next(n for n in (4, 3, 2, 1) if rest[:n] in SPELLED and len(rest[:n]) == n)
        out.append(SPELLED[rest[:size]]); at += size
    said = "".join(out)
    first = next((i for i, s in enumerate(said) if s in VOWELS), None)
    return said if first is None else f"{said[:first]}ˈ{said[first:]}"
