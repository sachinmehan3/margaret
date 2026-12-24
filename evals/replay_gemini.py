"""Score the visits Gemini made again, using the exact words from its report.

Nothing is acted out: the report's conversations go through the manner check and the
coach, to see what the feedback page would say about them now.

    python -m evals.replay_gemini
"""

import asyncio
import re
import sys

from app import trust
from app.config import BASE_DIR, load_settings
from app.llm import LLM
from app.persona import REASONS
from app.session import Session, Turn
from app.trust import Speech
from app.watcher import read_manner

REPORT = BASE_DIR / "gemini_visits" / "report_before_fixes.md"
REASON_IN_VISIT = {1: "rushed", 2: "embarrassed", 3: "fall", 4: "muddled"}  # visit 3 never learned it


def visits() -> dict[int, list[tuple[str, str]]]:
    text = REPORT.read_text(encoding="utf-8")
    found = {}
    for number, body in re.findall(r"^## Visit (\d)(.*?)(?=^## )", text, re.M | re.S):
        lines = re.findall(r"^- \*\*(Margaret|You \(Line \d+\)):\*\* (.+)$", body, re.M)
        found[int(number)] = [("margaret" if who == "Margaret" else "student", said.strip()) for who, said in lines]
    return found


async def replay(number: int, lines: list[tuple[str, str]]) -> str:
    cfg, feedback = load_settings(), {}

    async def send(event: dict) -> None:
        if event["type"] == "feedback":
            feedback.update(event)

    reason = next(r for r in REASONS if r.key == REASON_IN_VISIT[number])
    session = Session(None, LLM(cfg.watcher), LLM(cfg.coach), send, reason=reason)
    student = [i for i, (who, _) in enumerate(lines) if who == "student"]
    manners = await asyncio.gather(*(read_manner(session.watcher, lines[:i], lines[i][1]) for i in student))
    for n, (i, manner) in enumerate(zip(student, manners), 1):
        after = trust.apply(session.trust, manner, Speech())
        reply = lines[i + 1][1] if i + 1 < len(lines) else ""
        session.turns.append(Turn(n, lines[i][1], Speech(), margaret=reply, manner=manner, trust_before=session.trust, trust_after=after))
        session.trust = after
    await session.finish()
    out = [f"===== Visit {number} ({reason.key})", f"SUMMARY: {feedback.get('summary')}"]
    for t in session.turns:
        out.append(f"  {t.number} {t.trust_before:3}->{t.trust_after:3} {t.manner.tone:8} {', '.join(t.manner.signals)}")
    for area in ("communication", "consent", "dignity"):
        for kind in ("went_well", "try_next"):
            if item := (feedback.get(area) or {}).get(kind):
                out.append(f"  {area} {kind}: \"{item['quote'][:90]}\" | {item['why']}")
    return "\n".join(out)


async def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    for text in await asyncio.gather(*(replay(n, v) for n, v in visits().items() if n in REASON_IN_VISIT)):
        print(text)


if __name__ == "__main__":
    asyncio.run(main())
