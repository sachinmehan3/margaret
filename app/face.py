"""Which of her five pictures to show. Plain rules, so it costs no extra AI call and no time."""

from __future__ import annotations

import re

from .persona import Reason

FACES = ("wary", "annoyed", "warm", "sad", "unsure")


# What she says while she is still working up to it.
HINTING = r"\b(bother(s|ed|ing|some)|(there is|there's|there was)\W+something|put my finger on|put it into words|(rather not|care to|don't like to) (talk|speak|say|go into)|was\W+difficult|frighten(s|ed|ing)?|scared|dread(ed)?|exposed|personal|not the water|there is, yes|suppose there is|the idea of it|(easy|easier|hard|harder|difficult) to (explain|say|talk|speak|describe|put))\b"


def face(stage: str, hurt: bool = False, lapse: bool = False) -> str:
    """Her face as she starts to answer."""
    if stage == "closed" or hurt:
        return "annoyed"
    if lapse:
        return "unsure"
    return "warm" if stage == "open" else "wary"


def is_troubled(sentence: str, stage: str, reason: Reason) -> bool:
    """Is she sharing her worry, or close to it? She only does that with someone she trusts."""
    return stage == "open" and re.search(f"{HINTING}|{reason.telling}", sentence.replace("\u2019", "'"), re.IGNORECASE) is not None
