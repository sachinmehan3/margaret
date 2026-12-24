"""Margaret's trust in the student.

The model describes what the student did. This file decides what it is worth.
Plain arithmetic is easy to test, easy to tune, and gives the same result every time.
"""

from __future__ import annotations

from dataclasses import dataclass

from .watcher import BAD_SIGNALS, GOOD_SIGNALS, Manner

START = 35
OPEN_AT = 60
CLOSED_BELOW = 25

TONE_POINTS = {"patient": 6, "neutral": 1, "rushed": -8, "forceful": -14}
GOOD_POINTS = 4
BAD_POINTS = -6
MAX_GAIN, MAX_LOSS = 14, -30  # trust is slow to build and quick to lose

FAST_WORDS_PER_MINUTE = 200
PACE_POINTS = -4
INTERRUPT_POINTS = -4


@dataclass(frozen=True)
class Speech:
    """How the student spoke, measured by the browser. Empty when they type."""

    words_per_minute: float | None = None
    interrupted: bool = False

    @property
    def fast(self) -> bool:
        return self.words_per_minute is not None and self.words_per_minute > FAST_WORDS_PER_MINUTE


def change(manner: Manner, speech: Speech) -> int:
    points = TONE_POINTS[manner.tone]
    points += GOOD_POINTS * sum(s in GOOD_SIGNALS for s in manner.signals)
    points += BAD_POINTS * sum(s in BAD_SIGNALS for s in manner.signals)
    points += PACE_POINTS if speech.fast else 0
    points += INTERRUPT_POINTS if speech.interrupted else 0
    # A line that hurt her never raises her trust, however kindly it was put.
    most = 0 if any(s in BAD_SIGNALS for s in manner.signals) else MAX_GAIN
    return max(MAX_LOSS, min(most, points))


def apply(trust: int, manner: Manner, speech: Speech) -> int:
    return max(0, min(100, trust + change(manner, speech)))


def stage(trust: int) -> str:
    if trust < CLOSED_BELOW:
        return "closed"
    return "open" if trust >= OPEN_AT else "wary"
