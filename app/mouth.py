"""Margaret's voice: Orpheus on Groq, which sounds far more human than most browsers do.

The free plan allows about 100 lines a day, so each reply is one request, and a visit
only starts with this voice if there is enough left to finish it. When it can't be
used, the page reads the same words with the browser's own voice.

Orpheus can take directions such as [sad], but in a listening test the plain voice already
fitted the words, and directions made her sound like she was acting. So none are used.
"""

from __future__ import annotations

import re
import time

from .persona import OPENING_LINE

MAX_CHARS = 200  # the most the service accepts
A_VISIT_NEEDS = 12  # lines
DAY_S = 86_400


def split(text: str) -> list[str]:
    """Cut a long reply into pieces the service accepts, at the end of a sentence if possible."""
    pieces: list[str] = []
    for part in re.split(r"(?<=[.!?])\s+", text.strip()):
        while len(part) > MAX_CHARS:
            cut = max(part.rfind(", ", 0, MAX_CHARS) + 1, 0) or part.rfind(" ", 0, MAX_CHARS)
            cut = cut if cut > 0 else MAX_CHARS
            pieces.append(part[:cut].strip())
            part = part[cut:].strip()
        if pieces and len(pieces[-1]) + 1 + len(part) <= MAX_CHARS:
            pieces[-1] = f"{pieces[-1]} {part}"
        elif part:
            pieces.append(part)
    return pieces


class Mouth:
    def __init__(self, client, model: str, voice: str) -> None:
        self.client, self.model, self.voice = client.with_options(max_retries=0), model, voice
        self.left: float | None = None  # lines left today, as last reported
        self.per_day, self.told_at, self.rest_until = 100.0, 0.0, 0.0
        self._opening: bytes | None = None

    def ready(self) -> bool:
        """Is there enough left for a whole visit?"""
        now = time.monotonic()
        if now < self.rest_until:
            return False
        return self.left is None or self.left + (now - self.told_at) * self.per_day / DAY_S >= A_VISIT_NEEDS

    async def say(self, text: str) -> bytes:
        if text == OPENING_LINE and self._opening:
            return self._opening
        try:
            answer = await self.client.audio.speech.with_raw_response.create(
                model=self.model, voice=self.voice, input=text, response_format="wav", timeout=6
            )
        except Exception as exc:
            self.rest_until = time.monotonic() + 60
            self._note(getattr(getattr(exc, "response", None), "headers", None))
            raise
        self._note(answer.headers)
        if text == OPENING_LINE:
            self._opening = answer.content
        return answer.content

    def _note(self, headers) -> None:
        try:
            self.left = float(headers["x-ratelimit-remaining-requests"])
            self.per_day = float(headers["x-ratelimit-limit-requests"])
            self.told_at = time.monotonic()
        except (KeyError, TypeError, ValueError):
            pass
