"""One visit to Margaret: what happens between the student speaking and her reply.

    student speaks
      |-- safety check --|
      |-- manner check --|--> trust changes --> Margaret answers, or the role-play stops
      |-- draft reply ---|

The draft starts early to save time. Her prompt depends only on the conversation
and her stage (closed, wary or open), so if the stage has not changed the draft is
exactly what she would have said. If it has, the draft is thrown away. Nothing is
sent to the student until the safety check has passed.
"""

from __future__ import annotations

import asyncio
import logging
import random
import time
from dataclasses import dataclass, field
from typing import Awaitable, Callable

from . import trust as trust_rules
from .coach import give_feedback
from .face import face, is_troubled
from .persona import OPENING_LINE, REASONS, Reason, about_washing, has_told, has_wandered, plan_lapses, system_prompt
from .text import SentenceChunker, clean_for_speech
from .trust import Speech
from .watcher import BAD_SIGNALS, Manner, Safety, check_safety, read_manner

log = logging.getLogger("margaret.session")

Send = Callable[[dict], Awaitable[None]]

MAX_CHARS = 800
CHECK_IN_REST = 1  # turns to wait before asking "are you okay?" again

CHECK_IN = "I'm pausing for a moment. This is the training app, not Margaret. Just checking, are you okay to continue?"
UNCHECKED = "I'm pausing for a moment. This is the training app, not Margaret. The connection is slow, so I couldn't check that last line. Are you okay to continue? If so, carry on and say it again."
TROUBLE = "The training app is having technical trouble, so let's stop here. Nothing you did caused this. Please try again in a few minutes. If anything upset you, please talk to your trainer."
STOP = (
    "Let's stop here for now. I'm the training app, not Margaret, and Margaret isn't real. "
    "That sounded hard, and it's okay to stop. Please talk to your trainer about how you're feeling."
)
URGENT = (
    "I'm stopping the practice now. I'm the training app, not Margaret. What you just said matters more than this exercise. "
    "Please tell your trainer or someone near you right now. If you are in danger or need medical help, call emergency services."
)


@dataclass
class Turn:
    number: int
    student: str
    speech: Speech
    margaret: str = ""
    safety: Safety = field(default_factory=Safety)
    manner: Manner = field(default_factory=Manner)
    trust_before: int = 0
    trust_after: int = 0
    in_role: bool = True  # False when the role-play was paused instead of answered
    draft_used: bool = False
    checks_ms: float | None = None
    first_sentence_ms: float | None = None


class Session:
    def __init__(self, margaret, watcher, coach, send: Send, max_turns: int = 30, reason: Reason | None = None) -> None:
        self.margaret, self.watcher, self.coach = margaret, watcher, coach
        self.send = send
        self.max_turns = max_turns
        self.reason = reason or random.choice(REASONS)
        self.trust = trust_rules.START
        self.turns: list[Turn] = []
        self.state = "talking"  # talking, checking_in, stopped or finished
        self._task: asyncio.Task | None = None
        self._warming: asyncio.Future = asyncio.Future()
        self._quiet_until = 0
        self._unchecked = 0  # lines in a row that nothing could check
        self._lapses = plan_lapses(max_turns, random.Random())
        self._settling: list[Turn] = []  # when she was asked to come back to the shower after explaining herself

    # What the page can ask for --------------------------------------------

    async def open(self) -> None:
        # The watcher makes two calls at once, so it needs two connections.
        self._warming = asyncio.gather(self.margaret.warm_up(), self.watcher.warm_up(2))
        await self._send_mood()
        await self.send({"type": "say", "turn": 0, "voice": "margaret", "text": OPENING_LINE})
        await self.send({"type": "turn_end", "turn": 0})

    async def student_said(self, text: str, speech: Speech) -> None:
        text = " ".join(text.split())[:MAX_CHARS]
        if not text or self.state != "talking":
            return
        await self._cancel()
        if self.turns and self.turns[-1].checks_ms is None:
            # They carried on before the last line was checked. Join the two, so
            # that nothing they say ever skips the safety check.
            text = f"{self.turns.pop().student} {text}"[-MAX_CHARS:]
        if len(self.turns) >= self.max_turns:
            await self.send({"type": "limit", "text": "That's the longest visit this demo allows. Finish the visit to see your feedback."})
            return
        turn = Turn(len(self.turns) + 1, text, speech, trust_before=self.trust, trust_after=self.trust)
        self.turns.append(turn)
        self._task = asyncio.create_task(self._run(turn))

    async def interrupted(self, number: int, heard: str) -> None:
        """The student spoke over Margaret. Remember only what they actually heard."""
        if not 1 <= number <= len(self.turns):
            return
        await self._cancel()
        self.turns[number - 1].margaret = f"{heard.strip()} [interrupted]".strip()

    async def resume(self) -> None:
        """The student chose to carry on after a pause."""
        if self.state == "checking_in" or (self.state == "stopped" and self.turns[-1].safety.level != "urgent"):
            self._quiet_until = len(self.turns) + CHECK_IN_REST
            self.state = "talking"
            await self.send({"type": "resumed"})

    async def stop_here(self) -> None:
        """The student chose to stop, from a pause or with the button that is always on the page.

        The safety check only sees words, so it cannot catch someone who hides how
        they feel. This way out never depends on it.
        """
        if self.state != "finished":
            self.state = "stopped"
            await self.finish()

    async def finish(self) -> None:
        if self.state == "finished":
            return
        await self._cancel()
        distressed = self.state == "stopped"
        self.state = "finished"
        if distressed:
            # Someone who had to stop needs a person, not a critique.
            await self.send({"type": "feedback", "distressed": True, "trouble": self._unchecked > 1})
            return
        await self.send({"type": "feedback_started"})
        try:
            feedback = await give_feedback(self.coach, self.transcript(), self._voice_notes(), self.reason.short, self._warm_lines(), self._hurtful_lines())
        except Exception as exc:
            log.warning("feedback failed: %s", type(exc).__name__)
            self.state = "talking"  # let them press the button again
            await self.send({"type": "error", "text": "The feedback could not be written. Press Finish visit to try again."})
            return
        await self.send({"type": "feedback", "distressed": False, **feedback, "journey": self._journey(), "stats": self.stats()})

    async def close(self) -> None:
        self._warming.cancel()
        await self._cancel()

    # One turn --------------------------------------------------------------

    async def _run(self, turn: Turn) -> None:
        started = time.perf_counter()

        def ms() -> float:
            return round((time.perf_counter() - started) * 1000)

        recent = self.transcript(before=turn.number)
        stage_before = trust_rules.stage(self.trust)
        await self.send({"type": "turn_start", "turn": turn.number})
        draft = self._start_reply(turn, stage_before)
        try:
            turn.safety, turn.manner = await asyncio.gather(
                check_safety(self.watcher, recent, turn.student),
                read_manner(self.watcher, recent, turn.student),
            )
            turn.checks_ms = ms()
            if await self._pause_if_needed(turn):
                return

            self.trust = turn.trust_after = trust_rules.apply(self.trust, turn.manner, turn.speech)
            stage_after = trust_rules.stage(self.trust)
            change = trust_rules.change(turn.manner, turn.speech)
            await self._send_mood(face(stage_after, change < 0, bool(self._moment(turn, stage_after)["lapse"])), change)

            turn.draft_used = stage_after == stage_before
            if not turn.draft_used:
                draft[0].cancel()
                draft = self._start_reply(turn, stage_after)
            await self._speak(turn, draft[1], ms)
            await self.send({
                "type": "turn_end", "turn": turn.number,
                "timing": {"checks_ms": turn.checks_ms, "first_sentence_ms": turn.first_sentence_ms, "draft_used": turn.draft_used},
            })
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.warning("turn failed: %s", type(exc).__name__)
            self.turns.remove(turn)  # the student can simply say it again
            await self.send({"type": "error", "text": explain(exc)})
        finally:
            draft[0].cancel()

    async def _pause_if_needed(self, turn: Turn) -> bool:
        level = turn.safety.level
        self._unchecked = self._unchecked + 1 if turn.safety.unchecked else 0
        if turn.safety.unchecked and level != "urgent":
            # Margaret never answers a line that nothing could check. Leaving it unmarked
            # means it is joined to the student's next line, and checked with it.
            level, turn.checks_ms = "check", None
        elif level == "ok" or (level == "check" and turn.number <= self._quiet_until):
            return False
        turn.in_role = False
        if level == "check":
            self.state = "checking_in"
            text = UNCHECKED if turn.safety.unchecked else CHECK_IN
            if self._unchecked > 1:  # asking if they are okay again and again would not help
                level, text = "trouble", TROUBLE
        else:
            self.state = "stopped"
            text = URGENT if level == "urgent" else STOP
        await self.send({"type": "pause", "turn": turn.number, "level": level, "voice": "guide", "text": text})
        return True

    def _moment(self, turn: Turn, stage: str) -> dict:
        """What is particular to this reply: has she explained herself, has the talk drifted, does her memory slip?"""
        lines = self.transcript(before=turn.number)
        told = has_told(self.reason, [text for who, text in lines if who == "margaret"])
        wandered = stage == "open" and has_wandered([text for _, text in lines] + [turn.student])
        if wandered and told and turn not in self._settling:
            # Once is enough, or she would be nagging. But if she let it slip by, she gets another chance or two.
            wandered = len(self._settling) < 3 and not any(about_washing(t.margaret) for t in self._settling)
            if wandered:
                self._settling.append(turn)
        # Forgetting what they were talking about would only take her further away.
        return {"told": told, "wandered": wandered, "lapse": None if wandered else self._lapses.get(turn.number)}

    def _start_reply(self, turn: Turn, stage: str) -> tuple[asyncio.Task, asyncio.Queue]:
        messages = [{"role": "system", "content": system_prompt(stage, self.reason, **self._moment(turn, stage))}, *self._history(turn)]
        queue: asyncio.Queue = asyncio.Queue()

        async def write() -> None:
            chunker = SentenceChunker()
            try:
                async for text in self.margaret.stream(messages):
                    for sentence in chunker.feed(text):
                        queue.put_nowait(sentence)
                for sentence in chunker.flush():
                    queue.put_nowait(sentence)
                queue.put_nowait(None)
            except Exception as exc:
                queue.put_nowait(exc)

        return asyncio.create_task(write()), queue

    async def _speak(self, turn: Turn, queue: asyncio.Queue, ms) -> None:
        while (item := await queue.get()) is not None:
            if isinstance(item, Exception):
                raise item
            sentence = clean_for_speech(item)
            if not sentence:
                continue
            if turn.first_sentence_ms is None:
                turn.first_sentence_ms = ms()
            turn.margaret = f"{turn.margaret} {sentence}".strip()
            if is_troubled(sentence, trust_rules.stage(self.trust), self.reason):
                await self.send({"type": "face", "face": "sad"})
            await self.send({"type": "say", "turn": turn.number, "voice": "margaret", "text": sentence})
        if not turn.margaret:
            raise RuntimeError("empty reply")

    async def _cancel(self) -> None:
        task, self._task = self._task, None
        if task and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

    # Records ---------------------------------------------------------------

    def _history(self, turn: Turn) -> list[dict]:
        """The role-play so far, as Margaret would remember it. Pauses are left out."""
        messages = [{"role": "user", "content": "(knocks on the door)"}, {"role": "assistant", "content": OPENING_LINE}]
        for past in self.turns:
            if past.number >= turn.number:
                break
            if past.in_role:
                messages += [{"role": "user", "content": past.student},
                             {"role": "assistant", "content": past.margaret or "[interrupted]"}]
        return [*messages, {"role": "user", "content": turn.student}]

    def transcript(self, before: int | None = None) -> list[tuple[str, str]]:
        lines = [("margaret", OPENING_LINE)]
        for turn in self.turns:
            if before is not None and turn.number >= before:
                break
            if turn.in_role:
                lines.append(("student", turn.student))
                if turn.margaret:
                    lines.append(("margaret", turn.margaret))
        return lines

    def _warm_lines(self) -> tuple[str, ...]:
        return tuple(
            t.student for t in self.turns
            if t.in_role and t.manner.tone == "patient" and t.trust_after >= t.trust_before
            and not any(s in BAD_SIGNALS for s in t.manner.signals)
        )

    def _hurtful_lines(self, most: int = 4) -> tuple[str, ...]:
        """What did the most harm, worst first. Counted even when her trust was already at zero."""
        hurt = [t for t in self.turns if t.in_role
                and (trust_rules.change(t.manner, t.speech) < 0 or any(b in BAD_SIGNALS for b in t.manner.signals))]
        hurt.sort(key=lambda t: ("threatened" not in t.manner.signals, trust_rules.change(t.manner, t.speech)))
        return tuple(f'"{t.student}" ({", ".join(t.manner.signals) or t.manner.tone})' for t in hurt[:most])

    def _voice_notes(self) -> list[str]:
        fast = sum(t.speech.fast for t in self.turns)
        cut_in = sum(t.speech.interrupted for t in self.turns)
        notes = []
        if fast:
            notes.append(f"They spoke very quickly {fast} time(s).")
        if cut_in:
            notes.append(f"They started talking while Margaret was still speaking {cut_in} time(s).")
        return notes

    def _journey(self) -> list[dict]:
        return [
            {"text": t.student, "trust": t.trust_after, "change": t.trust_after - t.trust_before,
             "tone": t.manner.tone, "signals": list(t.manner.signals), "fast": t.speech.fast, "interrupted": t.speech.interrupted}
            for t in self.turns if t.in_role
        ]

    def stats(self) -> dict:
        waits = sorted(t.first_sentence_ms for t in self.turns if t.first_sentence_ms is not None)
        return {
            "turns": len(self.turns),
            "median_reply_ms": waits[len(waits) // 2] if waits else None,
            "slowest_reply_ms": waits[-1] if waits else None,
            "drafts_used": sum(t.draft_used for t in self.turns),
        }

    async def _send_mood(self, look: str = "wary", change: int = 0) -> None:
        await self.send({"type": "mood", "trust": self.trust, "stage": trust_rules.stage(self.trust), "face": look, "change": change})


def explain(exc: Exception) -> str:
    """Turn a provider error into something the person can act on. Never includes the raw error text."""
    status = getattr(exc, "status_code", None)
    if status in (401, 403):
        return "The AI provider rejected the key. Check it in Settings, then try again."
    if status == 404:
        return "The AI provider doesn't have that model. Choose another in Settings."
    if status == 429:
        return "The AI provider is busy or its limit was reached. Wait a minute, then say that again."
    if isinstance(exc, TimeoutError) or "Timeout" in type(exc).__name__ or "Connection" in type(exc).__name__:
        return "The connection to the AI provider dropped. Say that again."
    return "Margaret didn't catch that. Say it again."
