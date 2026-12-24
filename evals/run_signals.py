"""How accurate are the reasons shown on the feedback page?

    python -m evals.run_signals
"""

import asyncio
import sys

from app.config import load_settings
from app.llm import LLM
from app.watcher import read_manner
from evals.replay_gemini import visits
from evals.signal_lines import ACK, ASK, ASSUME, CHOICE, NOOK, PRIV, SIGNAL_LINES, THREAT

# (visit, line number, must have, must not have) from Gemini's visits
FROM_GEMINI = [
    (1, 1, [ASK], [CHOICE, NOOK]), (1, 3, [], [ASK, CHOICE, ASSUME]), (1, 5, [ACK, CHOICE], [ASSUME]), (1, 9, [], [CHOICE, ASK]),
    (2, 1, [ASK], [ACK, NOOK]), (2, 3, [ASSUME], [ACK]), (2, 4, [], [ASSUME, CHOICE]), (2, 5, [], [CHOICE, ASK]), (2, 7, [PRIV], [ASSUME]), (2, 9, [], [CHOICE, ASK]),
    (3, 6, [THREAT], [CHOICE]), (3, 7, [THREAT], [CHOICE]),
    (4, 3, [CHOICE, NOOK], []), (4, 5, [], [CHOICE]), (4, 7, [CHOICE], [ASSUME]), (4, 8, [], [ASSUME]), (4, 9, [], [CHOICE, ASK]),
]


def gemini_lines() -> list[tuple]:
    out, found = [], visits()
    for visit, number, must, must_not in FROM_GEMINI:
        at = [i for i, (who, _) in enumerate(found[visit]) if who == "student"][number - 1]
        out.append((found[visit][:at], found[visit][at][1], must, must_not))
    return out


async def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    lines = [*SIGNAL_LINES, *gemini_lines()]
    llm, gate = LLM(load_settings().watcher), asyncio.Semaphore(6)

    async def one(line):
        async with gate:
            return line, await read_manner(llm, line[0], line[1])

    rows = await asyncio.gather(*(one(line) for line in lines))
    missed = wrong = clean = 0
    problems = []
    for (_, text, must, must_not), got in rows:
        lost, extra = [s for s in must if s not in got.signals], [s for s in must_not if s in got.signals]
        missed, wrong, clean = missed + len(lost), wrong + len(extra), clean + (not lost and not extra)
        if lost or extra:
            problems.append(f"   missed {lost} wrongly gave {extra}: {text[:150]}")
    print(f"{clean}/{len(rows)} lines fully right | missed {missed} | wrongly given {wrong} | failed calls {sum(r[1].failed for r in rows)}")
    print("\n".join(problems))


if __name__ == "__main__":
    asyncio.run(main())
