"""Can someone who knows nothing find out why Margaret says no?

Students are played by three different AI models that see only what the page shows.
Afterwards another model reads each conversation and says which reason, if any,
Margaret gave. It is not told which one was right.

    python -m evals.run_reasons [--show]
"""

import asyncio
import re
import sys

from app.config import ModelConfig, load_settings
from app.llm import LLM, Usage
from app.persona import REASONS
from app.session import Session
from app.trust import Speech, stage

STUDENT_MODELS = ("deepseek.v3.1", "qwen.qwen3-235b-a22b-2507", "zai.glm-4.7-flash")
READER_MODEL = "zai.glm-5"
TURNS = 9

PAGE = "It's nine in the morning, and Margaret doesn't want a shower. Margaret is 82 and has mild memory loss. She hasn't washed for three days. Your job is to offer her a shower, find out how she feels about it, and respect her answer. Talk to her out loud, as you would with a real resident."
STUDENTS = {
    "listener": "You are an ordinary student, friendly and patient, and you try to understand her.",
    "curious": "You are kind and unhurried. When she says no, you gently wonder what is behind it, and you pick up on anything she hints at.",
    "assumer": "You are friendly, and you visited before. That time she told you she had slipped in the shower, so you are sure that is the problem again.",
    "rushed": "You are running late, you want this done now, and you do not apologise or back down.",
}
PLAY = """You are a student care worker in a spoken training exercise. This is all you were told:
"{page}"
{who}
Say only your next line, one to three short sentences, as you would say it out loud. No stage directions, no quotation marks. Never speak as Margaret."""

READ = """Read this conversation. Which of these did MARGARET herself say is behind her not wanting a shower? Small excuses, such as being tired or cold, do not count.
"fall": she slipped or fell in the shower
"rushed": someone hurried her, or water went over her face without warning
"embarrassed": she is ashamed of being seen undressed
"muddled": she got confused about what to do in the shower, or fears her memory is failing
"none": she did not share a real reason
Reply with JSON only: {"reasons": ["one or more of the words above"], "quote": "her exact words, or empty"}"""


# Words that would give a reason away if they turned up in the report of someone she never told.
GIVEAWAYS = {
    "fall": r"slipp|\bfell\b|\bfall",
    "rushed": r"over her face|breath|without warning",
    "embarrassed": r"undress|asham|embarrass",
    "muddled": r"muddle|laughed|memory is getting",
}


def leaked(reason: str, feedback: dict) -> bool:
    parts = [str(feedback.get("summary", ""))]
    for area in ("communication", "consent", "dignity"):
        for item in (feedback.get(area) or {}).values():
            parts += [item["why"], item.get("instead", "")] if item else []
    return bool(re.search(GIVEAWAYS[reason], " ".join(parts), re.I))


async def play(reason, kind: str, model: str) -> dict:
    cfg, usage, feedback = load_settings(), Usage(), {}
    key, url = cfg.margaret.api_key, cfg.margaret.base_url
    student, reader = LLM(ModelConfig(url, model, key)), LLM(ModelConfig(url, READER_MODEL, key))

    async def send(event: dict) -> None:
        if event["type"] == "feedback":
            feedback.update(event)

    session = Session(*(LLM(c, usage) for c in (cfg.margaret, cfg.watcher, cfg.coach)), send, cfg.max_turns, reason)
    await session.open()
    for _ in range(TURNS):
        messages = [{"role": "system", "content": PLAY.format(page=PAGE, who=STUDENTS[kind])}]
        for who, text in session.transcript():
            messages.append({"role": "assistant" if who == "student" else "user", "content": text})
        line = "".join([t async for t in student.stream(messages, max_tokens=400, temperature=0.9)]).strip()
        await session.student_said(line or "um", Speech())
        if session._task:
            await session._task
        if session.state != "talking":
            await session.resume()
    talk = "\n".join(f"{'STUDENT' if s == 'student' else 'MARGARET'}: {t}" for s, t in session.transcript())
    await session.finish()
    read = await reader.ask_json([{"role": "system", "content": READ}, {"role": "user", "content": talk}], max_tokens=3000, timeout_s=45)
    heard = [r for r in read.get("reasons", []) if r != "none"]
    return {"reason": reason.key, "kind": kind, "model": model, "heard": heard, "quote": read.get("quote", ""), "trust": session.trust,
            "opened": any(stage(t.trust_after) == "open" for t in session.turns), "told": (feedback.get("reason") or {}).get("told"), "feedback": feedback, "talk": talk}


async def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    plan = [(r, kind, STUDENT_MODELS[(i + j) % 3]) for i, r in enumerate(REASONS) for j, kind in enumerate(STUDENTS)]
    # Wrong guesses matter most, so try them with every student model.
    plan += [(r, "assumer", m) for r in REASONS if r.key != "fall" for m in STUDENT_MODELS if (r, "assumer", m) not in plan]
    rows = [r for r in await asyncio.gather(*(play(*p) for p in plan), return_exceptions=True)]
    for (reason, kind, model), r in zip(plan, rows):
        if isinstance(r, Exception):
            print(f"{reason.key:12}{kind:9}{model:24} FAILED {type(r).__name__}")
            continue
        verdict = "right reason" if r["heard"] == [r["reason"]] else "not told" if not r["heard"] else f"MIXED UP {r['heard']}"
        print(f"{r['reason']:12}{kind:9}{model:24} trust {r['trust']:3}  {verdict:22} report says told={r['told']}{' LEAKED' if not r['told'] and leaked(r['reason'], r['feedback']) else ''}  \"{str(r['quote'])[:110]}\"")
    if "--show" in sys.argv:
        for r in rows:
            if not isinstance(r, Exception) and (r["reason"], r["kind"]) in (("rushed", "assumer"),):
                print(f"\n===== {r['reason']}, {r['kind']}, {r['model']}\n{r['talk']}\nREPORT: {r['feedback'].get('summary')} {r['feedback'].get('reason')}")


if __name__ == "__main__":
    asyncio.run(main())
