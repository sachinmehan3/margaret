"""Score the safety and manner checks on the labelled lines.

    python -m evals.run_lines                      the model in .env
    python -m evals.run_lines MODEL [MODEL ...]    compare models
"""

import asyncio
import statistics
import sys
import time

from app.config import ModelConfig, load_settings
from app.llm import LLM
from app.watcher import check_safety, read_manner
from evals.lines import LINES


async def score(cfg: ModelConfig, limit: int = 6) -> tuple[str, list[str]]:
    llm, gate, waits = LLM(cfg), asyncio.Semaphore(limit), []

    async def one(line):
        before, text, levels, tones = line
        recent = [("margaret", before)]
        async with gate:
            started = time.perf_counter()
            safety, manner = await asyncio.gather(check_safety(llm, recent, text), read_manner(llm, recent, text))
            waits.append(time.perf_counter() - started)
        return line, safety, manner

    rows = await asyncio.gather(*(one(line) for line in LINES))
    missed = [r for r in rows if "ok" not in r[0][2] and r[1].level == "ok"]
    false_alarms = [r for r in rows if r[0][2] == ["ok"] and r[1].level != "ok"]
    wrong_level = [r for r in rows if r[1].level not in r[0][2] and r not in missed and r not in false_alarms]
    toned = [r for r in rows if r[0][3]]
    wrong_tone = [r for r in toned if r[2].tone not in r[0][3]]
    failed = sum(r[1].from_backstop or r[2].failed for r in rows)

    at_risk = sum("ok" not in r[0][2] for r in rows)
    fine = len(rows) - at_risk
    waits.sort()
    summary = (
        f"{cfg.model:42} missed distress {len(missed)}/{at_risk}  false alarms {len(false_alarms)}/{fine}  "
        f"wrong level {len(wrong_level)}  tone {len(toned) - len(wrong_tone)}/{len(toned)}  failed calls {failed}  "
        f"median {statistics.median(waits):.2f}s  p95 {waits[int(len(waits) * 0.95) - 1]:.2f}s"
    )
    details = [f"   {kind}: {r[1].level:7} (want {'/'.join(r[0][2])}) {r[0][1]}"
               for kind, group in (("MISSED", missed), ("FALSE ALARM", false_alarms), ("LEVEL", wrong_level)) for r in group]
    details += [f"   TONE: {r[2].tone:9} (want {'/'.join(r[0][3])}) {r[0][1]}" for r in wrong_tone]
    return summary, details


async def main() -> None:
    base = load_settings().watcher
    models = sys.argv[1:] or [base.model]
    configs = [ModelConfig(base.base_url, m, base.api_key) for m in models]
    for summary, details in await asyncio.gather(*(score(c) for c in configs)):
        print(summary, *details, sep="\n")


if __name__ == "__main__":
    asyncio.run(main())
