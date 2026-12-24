"""Streaming text helpers: sentence chunking for TTS and <think> tag splitting."""

from __future__ import annotations

import re

# Words ending in a period that usually do not end a sentence.
_ABBREVIATIONS = {
    "mr.", "mrs.", "ms.", "dr.", "prof.", "sr.", "jr.", "st.", "vs.", "etc.",
    "e.g.", "i.e.", "approx.", "no.", "u.s.", "u.k.", "a.m.", "p.m.",
}
_SENTENCE_END = re.compile(r"[.!?]+[\"')\]]*\s+|\n+")


class SentenceChunker:
    """Turns a token stream into speakable sentences as early as possible.

    TTS can start on the first complete sentence, so we emit each one the
    moment it ends instead of waiting for the whole reply. Very long clauses
    are split at a comma so a rambling sentence does not delay speech.
    """

    def __init__(self, soft_limit: int = 160) -> None:
        self.buf = ""
        self.soft_limit = soft_limit

    def feed(self, text: str) -> list[str]:
        self.buf += text
        out: list[str] = []
        start = 0
        for match in _SENTENCE_END.finditer(self.buf):
            candidate = self.buf[start:match.end()].strip()
            if not candidate:
                start = match.end()
                continue
            if candidate.split()[-1].lower() in _ABBREVIATIONS:
                continue
            out.append(candidate)
            start = match.end()
        self.buf = self.buf[start:]

        if len(self.buf) > self.soft_limit:
            cut = max(self.buf.rfind(", "), self.buf.rfind("; "), self.buf.rfind(": "))
            if cut > 40:
                out.append(self.buf[: cut + 1].strip())
                self.buf = self.buf[cut + 2:]
        return out

    def flush(self) -> list[str]:
        rest, self.buf = self.buf.strip(), ""
        return [rest] if rest else []


_MARKDOWN = re.compile(r"[*`#]+")
_BULLET = re.compile(r"^\s*(?:[-\u2022]|\d+[.)])\s+")


# Models sometimes add stage directions such as *sighs* or (looks away).
_STAGE_DIRECTION = re.compile(r"\*[^*]+\*|\([^)]*\)|\[[^\]]*\]")


def clean_for_speech(text: str) -> str:
    """Strip things that sound bad when read aloud."""
    text = _STAGE_DIRECTION.sub(" ", text)
    text = _MARKDOWN.sub("", text)
    text = _BULLET.sub("", text)
    text = re.sub(r"\s*\u2014\s*", ", ", text)  # a long dash is read as a pause, so write it as one
    return " ".join(text.split())


def _partial_suffix(s: str, tag: str) -> int:
    """Length of the longest suffix of s that is a proper prefix of tag."""
    for n in range(min(len(s), len(tag) - 1), 0, -1):
        if tag.startswith(s[-n:]):
            return n
    return 0


class ThinkTagSplitter:
    """Separates <think>...</think> reasoning from answer text in a stream.

    Some OpenAI-compatible servers return reasoning inline in `content`
    wrapped in think tags rather than in a separate field. Tags may be split
    across chunks, so a possible partial tag is held back until resolved.
    """

    OPEN, CLOSE = "<think>", "</think>"

    def __init__(self) -> None:
        self.buf = ""
        self.in_think = False

    def feed(self, text: str) -> list[tuple[str, str]]:
        self.buf += text
        out: list[tuple[str, str]] = []
        while True:
            tag = self.CLOSE if self.in_think else self.OPEN
            kind = "reasoning" if self.in_think else "text"
            idx = self.buf.find(tag)
            if idx >= 0:
                if idx:
                    out.append((kind, self.buf[:idx]))
                self.buf = self.buf[idx + len(tag):]
                self.in_think = not self.in_think
                continue
            keep = _partial_suffix(self.buf, tag)
            emit = self.buf[: len(self.buf) - keep]
            if emit:
                out.append((kind, emit))
            self.buf = self.buf[len(self.buf) - keep:]
            return out

    def flush(self) -> list[tuple[str, str]]:
        out = [("reasoning" if self.in_think else "text", self.buf)] if self.buf else []
        self.buf = ""
        return out


def plain(text: str) -> str:
    text = text.lower().replace("\u2019", "'")
    return " ".join(re.sub(r"[^a-z0-9' ]+", " ", text).split())


def in_text(quote: str, lines: list[str]) -> bool:
    """Was this really said? Ignores case and punctuation. One word is too little to prove anything."""
    needle = plain(quote)
    return len(needle.split()) >= 2 and any(needle in plain(line) for line in lines)


def mostly_in(quote: str, line: str) -> bool:
    """A looser check for labels nobody sees: a model may skip a word or two when it copies."""
    words, said = plain(quote).split(), set(plain(line).split())
    return len(words) >= 2 and sum(w in said for w in words) >= 0.8 * len(words)
