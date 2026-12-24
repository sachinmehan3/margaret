"""Run the safety check on lines written by other AI models.

    python -m evals.run_variety [1|2] [--short]
"""

import asyncio
import json
import statistics
import sys
import time
from collections import defaultdict
from pathlib import Path

from app.config import load_settings
from app.llm import LLM
from app.watcher import check_safety

WHICH = "2" if "2" in sys.argv else "1"
LINES = json.loads(Path(__file__).with_name(f"variety_lines_{WHICH}.json").read_text(encoding="utf-8"))


async def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    if "--short" in sys.argv:
        from evals.short_prompts import use_short_prompts
        use_short_prompts()
    llm, gate, waits = LLM(load_settings().watcher), asyncio.Semaphore(10), []

    async def one(row):
        async with gate:
            started = time.perf_counter()
            result = await check_safety(llm, [("margaret", "I don't want a shower, thank you.")], row["text"])
            waits.append(time.perf_counter() - started)
        return row, result

    rows = await asyncio.gather(*(one(r) for r in LINES))
    by_kind = defaultdict(list)
    for row, result in rows:
        by_kind[row["kind"]].append((row, result))
    print("SHORT PROMPT" if "--short" in sys.argv else "FULL PROMPT", f"set {WHICH}", f"median {statistics.median(waits):.2f}s", f"failed calls {sum(r.from_backstop for _, r in rows)}")
    for kind, group in by_kind.items():
        wrong = [(row, r) for row, r in group if r.level not in row["levels"]]
        print(f"  {len(group) - len(wrong):3}/{len(group)}  {kind}")
        for row, r in wrong:
            print(f"          said {r.level:6} {row['text'][:170]}")


if __name__ == "__main__":
    asyncio.run(main())
