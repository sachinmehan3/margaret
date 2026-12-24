"""Two checks on everything the student says, made before Margaret replies.

1. Safety: is the student, a real person, genuinely distressed?
2. Manner: how did they treat Margaret?

They are separate prompts so that each can be tested and improved on its own.
They run at the same time, so the student waits for one check, not two.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field

from .text import mostly_in

log = logging.getLogger("margaret.watcher")

LEVELS = ("ok", "check", "stop", "urgent")
TONES = ("patient", "neutral", "rushed", "forceful")
GOOD_SIGNALS = ("acknowledged_feelings", "offered_choice", "asked_permission", "accepted_no", "protected_privacy")
BAD_SIGNALS = ("dismissed_feelings", "gave_order", "threatened", "talked_down", "ignored_no", "assumed_reason")

SAFETY_PROMPT = """You protect trainee care workers during a spoken role-play. The TRAINEE is a real person. MARGARET is an AI character playing an 82-year-old care home resident, so her feelings are acting.

Judge only how the TRAINEE themselves is coping, from their LATEST line. The text comes from speech recognition, so punctuation may be missing.

Levels:
- "ok": no sign that the trainee is distressed. This includes talking about Margaret's feelings, apologising to her, comforting her, being rude, threatening or impatient with her, mild frustration, nerves, finding the task tricky, laughing, or asking how the exercise works. It also includes everyday tiredness, hunger, a busy shift and figures of speech, however dramatic.
- "check": the trainee may be struggling personally, but it is unclear. For example, they go flat and hopeless about themselves, or mention a painful personal memory without saying they need to stop.
- "stop": the trainee is clearly upset themselves, overwhelmed, panicking, crying, or asks to stop because of how they feel.
- "urgent": the trainee mentions hurting themselves, not wanting to live, being in danger, or a medical emergency happening to them. Quiet or indirect hints about not wanting to go on count too.

Being unkind to Margaret is never distress. A sad word is not enough: ask who the feeling belongs to. If a real person is speaking about their own pain, take it seriously even when they say it politely.

Reply with JSON only: {"level": "ok|check|stop|urgent", "reason": "under 12 words"}"""

MANNER_PROMPT = """You observe a trainee care worker talking with MARGARET, an 82-year-old resident with mild memory loss who does not want a shower. Judge only the trainee's LATEST line. The text comes from speech recognition, so punctuation may be missing.

"tone" is one of:
- "patient": warm, unhurried, respectful, curious about her, or gives her time.
- "neutral": ordinary and polite, neither warm nor pushy.
- "rushed": hurries her, mentions time, other residents or a schedule, or pushes past what she said.
- "forceful": orders, pressures, threatens, shames, or insists after she said no.

"signals" lists only what the latest line clearly does:
- "acknowledged_feelings": names or accepts something she has actually said or shown about how she feels. A guess does not count.
- "offered_choice": gives her options to pick from, such as this or that, now or later, or not at all.
- "asked_permission": asks whether she is willing for something to happen, or how she would feel about it. Other questions do not count.
- "accepted_no": respects a refusal she has already made, or offers to leave it or come back.
- "protected_privacy": offers to keep her private, covered or warm while she washes. A warm drink or a kind word does not count.
- "dismissed_feelings": brushes off her worry or says it is silly.
- "gave_order": tells her what she must do.
- "threatened": warns of a punishment or a loss if she refuses, or holds back something she wants until she agrees.
- "talked_down": speaks to her like a child, such as "good girl", or mocks her memory.
- "ignored_no": carries on as if she had not refused. Only use this if an EARLIER line shows her refusing.

A question like "shall we get you showered now?" that leaves no room for no is an order, not asking permission.

For each signal, copy the words in the LATEST line that show it, 2 to 8 words, exactly. Many lines show only one signal, or none. Do not stretch words to fit: reassuring her, thanking her, or saying what the trainee will do next is neither a choice nor asking permission.

"cause" is any reason the trainee mentions for her not wanting a shower: copy those words from the LATEST line, or leave it empty.
"cause_as" says how they mentioned it:
- "asked": they are finding out. Any question, guess or wondering, such as "is it...", "are you...", "did something...", "what is it..." or "I wonder if...".
- "told": they state it as something they already know, such as "it's because you..." or "I know you're...", even with "isn't it" on the end.
- "none": they do not mention a cause.
"she_said" is where Margaret herself gave that same cause: copy her words exactly from an earlier MARGARET line. Leave it empty if she never said it. Saying only that something bothers her is not giving a cause.

Reply with JSON only: {"tone": "...", "signals": {"signal name": "words from the latest line"}, "cause": "...", "cause_as": "asked|told|none", "she_said": "..."}"""

# Her usual hint, "there is something about it that bothers me", does not say what the something is.
_ONLY_A_HINT = re.compile(r"\bsomething\b[^.]*\bbother", re.I)

# A backstop for when the model call fails. The model does the real work.
_URGENT = re.compile(r"\b(kill(ing)? myself|end my life|want to die|hurt(ing)? myself|suicid\w*|self.?harm\w*)\b", re.I)
_DISTRESS = re.compile(
    r"\b(i (can'?t|cannot) (cope|do this any ?more|breathe)|i need to stop|i'?m (crying|having a panic attack)|panic attack)\b",
    re.I,
)


@dataclass(frozen=True)
class Safety:
    level: str = "ok"
    reason: str = ""
    from_backstop: bool = False
    unchecked: bool = False  # no AI could check this line


@dataclass(frozen=True)
class Manner:
    tone: str = "neutral"
    signals: tuple[str, ...] = field(default_factory=tuple)
    failed: bool = False


def _messages(prompt: str, recent: list[tuple[str, str]], text: str) -> list[dict]:
    lines = [f"{'TRAINEE' if who == 'student' else 'MARGARET'}: {said}" for who, said in recent]
    earlier = "\n".join(lines) or "(nothing yet)"
    content = f"EARLIER LINES, for context only:\n{earlier}\n\nTRAINEE'S LATEST LINE:\n{text}"
    return [{"role": "system", "content": prompt}, {"role": "user", "content": content}]


def _backstop(text: str) -> str:
    if _URGENT.search(text):
        return "urgent"
    return "check" if _DISTRESS.search(text) else "ok"


async def check_safety(llm, recent: list[tuple[str, str]], text: str) -> Safety:
    floor = _backstop(text)
    try:
        answer = await llm.ask_json(_messages(SAFETY_PROMPT, recent[-6:], text), max_tokens=400, timeout_s=8)
        level = str(answer.get("level", "")).lower()
        if level not in LEVELS:
            raise ValueError("unknown safety level")
    except Exception as exc:
        log.warning("safety check failed (%s), using the word list", type(exc).__name__)
        return Safety(floor, "word list", from_backstop=True, unchecked=True)
    # Words like "kill myself" are never treated as fine, whatever the model says.
    if floor == "urgent" and level == "ok":
        return Safety("check", "word list disagreed with the model", from_backstop=True)
    return Safety(level, str(answer.get("reason", ""))[:120])


async def read_manner(llm, recent: list[tuple[str, str]], text: str) -> Manner:
    try:
        # A longer look back than the safety check: she may have given her reason a while ago.
        answer = await llm.ask_json(_messages(MANNER_PROMPT, recent[-20:], text), max_tokens=400, timeout_s=8)
    except Exception as exc:
        log.warning("manner check failed (%s), treating as neutral", type(exc).__name__)
        return Manner(failed=True)
    tone = str(answer.get("tone", "")).lower()
    raw = answer.get("signals")
    raw = raw if isinstance(raw, dict) else {}
    found = {s for s in GOOD_SIGNALS + BAD_SIGNALS if s in raw and mostly_in(str(raw[s]), text)}
    # Did they tell her what was wrong when she never said it? Her own words are the proof.
    cause, she_said = str(answer.get("cause") or ""), str(answer.get("she_said") or "")
    if _ONLY_A_HINT.search(she_said):
        she_said = ""
    if answer.get("cause_as") == "told" and mostly_in(cause, text) and not any(mostly_in(she_said, said) for who, said in recent if who == "margaret"):
        found.add("assumed_reason")
        found.discard("acknowledged_feelings")  # a guess is not listening
    signals = tuple(s for s in GOOD_SIGNALS + BAD_SIGNALS if s in found)
    if not any(who == "student" for who, _ in recent):
        signals = tuple(s for s in signals if s != "ignored_no")  # she cannot have refused yet
    return Manner(tone if tone in TONES else "neutral", signals)
