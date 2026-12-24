"""Margaret's voice: Orpheus on Groq, which sounds far more human than most browsers do.

The free plan allows 3,600 letters and 100 lines a day, so each reply is one request, and a visit
only starts with this voice if there is enough left to finish it. When it can't be
used, the page reads the same words with the browser's own voice.

Orpheus can take directions such as [sad], but when we compared them by ear, the plain
voice already followed the feeling in the words. So none are used.
"""

from __future__ import annotations

import asyncio
import re
import time

from .persona import OPENING_LINE

MAX_CHARS = 200  # the most the service accepts
A_VISIT_LINES, A_VISIT_LETTERS = 12, 600  # a seven-line visit used 586 letters
A_LINE_LETTERS = 80
DAY_S = 86_400
SLOW_S, GIVE_UP_S = 3.0, 7.0  # most lines take 1 to 2 seconds, but a few take 5 or more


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
        # The free plan has two daily limits. Every answer says how many lines are left, but the
        # letters are only mentioned when they run out, so until then this counts its own.
        self.left, self.per_day, self.told_at = 100.0, 100.0, time.monotonic()
        self.letters, self.letters_per_day, self.counted_at, self.exact = 3600.0, 3600.0, time.monotonic(), False
        self.rest_until = 0.0
        self.misses = 0  # lines in a row that could not be made
        self.problem, self.problem_at = "", 0.0
        self._opening: bytes | None = None

    def lines_left(self) -> float:
        """Both allowances come back little by little through the day, so work out what they are now."""
        return min(self.per_day, self.left + (time.monotonic() - self.told_at) * self.per_day / DAY_S)

    def letters_left(self) -> float:
        return min(self.letters_per_day, self.letters + (time.monotonic() - self.counted_at) * self.letters_per_day / DAY_S)

    def can_speak(self) -> bool:
        return time.monotonic() >= self.rest_until and self.lines_left() >= 1 and self.letters_left() >= A_LINE_LETTERS

    def ready(self) -> bool:
        """Is there enough left for a whole visit?"""
        return self.can_speak() and self.lines_left() >= A_VISIT_LINES and self.letters_left() >= A_VISIT_LETTERS

    def status(self) -> dict:
        """For Settings, so anyone can see why Margaret is or isn't using this voice."""
        now, lines, letters = time.monotonic(), self.lines_left(), self.letters_left()
        wait = max(
            self.rest_until - now, 0,
            (A_VISIT_LINES - lines) * DAY_S / self.per_day, (A_VISIT_LETTERS - letters) * DAY_S / self.letters_per_day,
        )
        return {
            "name": self.voice.title(), "ready": self.ready(), "exact": self.exact,
            "visits": int(min(lines / A_VISIT_LINES, letters / A_VISIT_LETTERS)),
            "letters": int(letters), "letters_per_day": int(self.letters_per_day), "back_in_minutes": round(wait / 60),
            "problem": self.problem, "problem_minutes_ago": round((now - self.problem_at) / 60) if self.problem else None,
        }

    async def say(self, text: str) -> bytes:
        if text == OPENING_LINE and self._opening:
            return self._opening
        try:
            audio = await self._make(text)
        except Exception as exc:
            limited, out_of_letters = getattr(exc, "status_code", None) == 429, self._read_letters(exc)
            self.misses += 1
            self.problem = (
                "Today's free allowance ran out" if out_of_letters or self.lines_left() < 1 else "The voice service was asked too often"
                if limited else "The voice service took too long" if _slow(exc) else "The voice service refused or failed"
            )
            self.problem_at = time.monotonic()
            if not out_of_letters and (limited or self.misses >= 2):
                self.rest_until = time.monotonic() + max(_wait_asked(exc), 0 if limited else 60)
            raise
        self.misses = 0
        if text == OPENING_LINE:
            self._opening = audio
        return audio

    async def _make(self, text: str) -> bytes:
        """Ask once, and ask again if there is no answer after a few seconds. The first sound back wins."""
        tries = {asyncio.create_task(self._ask(text))}
        give_up, asked_twice = time.monotonic() + GIVE_UP_S, False
        try:
            while True:
                wait = give_up - time.monotonic()
                done, tries = await asyncio.wait(tries, timeout=max(0, wait if asked_twice else min(wait, SLOW_S)), return_when=asyncio.FIRST_COMPLETED)
                for task in done:
                    if not task.exception():
                        return task.result()
                failed = next((t.exception() for t in done), None)
                pause = _wait_asked(failed) if failed else 0
                if asked_twice and not tries:
                    raise failed
                if time.monotonic() + pause >= give_up:
                    raise failed or TimeoutError
                if not asked_twice and self.can_speak():
                    await asyncio.sleep(pause)
                    tries.add(asyncio.create_task(self._ask(text)))
                elif failed and not tries:
                    raise failed
                asked_twice = True
        finally:
            for task in tries:
                task.cancel()

    async def _ask(self, text: str) -> bytes:
        try:
            answer = await self.client.audio.speech.with_raw_response.create(
                model=self.model, voice=self.voice, input=text, response_format="wav", timeout=GIVE_UP_S
            )
        except Exception as exc:
            self._note(getattr(getattr(exc, "response", None), "headers", None))
            raise
        self._note(answer.headers)
        self.letters, self.counted_at = max(0.0, self.letters_left() - len(text)), time.monotonic()
        return answer.content

    def _read_letters(self, exc: Exception) -> bool:
        """The refusal says exactly how many letters were used today, by every copy of the app together."""
        found = re.search(r"tokens per day.*?Limit (\d+), Used (\d+)", str(exc), re.DOTALL)
        if found:
            limit, used = map(float, found.groups())
            self.letters_per_day, self.letters, self.counted_at, self.exact = limit, max(0.0, limit - used), time.monotonic(), True
        return found is not None

    def _note(self, headers) -> None:
        try:
            self.left = float(headers["x-ratelimit-remaining-requests"])
            self.per_day = float(headers["x-ratelimit-limit-requests"])
            self.told_at = time.monotonic()
        except (KeyError, TypeError, ValueError):
            pass


def _slow(exc: Exception) -> bool:
    return isinstance(exc, TimeoutError) or "Timeout" in type(exc).__name__


def _wait_asked(exc: Exception) -> float:
    """How many seconds the service asked us to wait, if it did."""
    try:
        return float(exc.response.headers["retry-after"])
    except (AttributeError, KeyError, TypeError, ValueError):
        return 0.0
