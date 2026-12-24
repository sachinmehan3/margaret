"""Short feedback at the end of a visit, backed by the student's own words."""

from __future__ import annotations

import logging

from .text import in_text, plain

log = logging.getLogger("margaret.coach")

AREAS = ("communication", "consent", "dignity")
MIN_STUDENT_LINES = 2

PROMPT = """You are a kind, practical aged care trainer. A student has just practised offering a shower to Margaret, a resident with mild memory loss, played by an AI. Give short feedback on their side of the conversation.

The three areas:
- communication: calm, clear, unhurried, listening, and responding to what she said.
- consent: asking rather than telling, real choices, and accepting no as an answer.
- dignity: treating her as an adult, protecting her privacy, taking her worries seriously, and never holding back comforts such as tea.

Rules:
- Success is NOT whether she had a shower. Respecting a refusal and offering to come back is a good outcome. Pressure that leads to a yes is a poor one.
- Speak to the student as "you". Be warm, specific and honest. Do not invent praise.
- Every quote must be copied exactly from a STUDENT line, 3 to 20 words. Never quote Margaret.
- Look for evidence in every area. Give "went_well" whenever they did something well there, otherwise null.
- Give "try_next" only for something that would have made a real difference to Margaret. If they handled an area well, use null and do not nitpick their wording.
- Use a different quote each time where you can.
- "why" and "instead" are one sentence each. "instead" is the exact words the student could say next time.
- "Margaret" is the name on her door and the one she likes, so do not suggest a title.
- Lines listed under LINES THAT WERE WARM are good practice. Never correct them, and if there is nothing else to improve, do not hint in the summary that there is.
- Lines listed under LINES THAT HURT HER TRUST are listed worst first. Cover the worst ones in "try_next", in the areas they fit, even if the visit ended well, and let the summary mention both sides. Never put them in "went_well".
- "why" must be true of that moment in the conversation. For example, do not say they respected a refusal if she had not refused yet.
- Use Australian spelling.
- Do not give a score, a grade, or a pass or fail.
- You are told MARGARET'S PRIVATE REASON. Set "she_told_them" to true if she shared it in the conversation, even partly or in different words. A vague hint that something bothers her is not enough. If she did not tell them, never mention or hint at it, so the student can discover it next time.

Reply with JSON only, in this shape:
{"she_told_them": true or false, "summary": "two sentences at most", "communication": AREA, "consent": AREA, "dignity": AREA}
where each AREA is
{"went_well": {"quote": "...", "why": "..."} or null, "try_next": {"quote": "...", "why": "...", "instead": "..."} or null}"""


def _checked(item, keys: tuple[str, ...], lines: list[str]) -> dict | None:
    """Keep a point only if it is complete and its quote is something the student really said."""
    if not isinstance(item, dict):
        return None
    out = {k: str(item.get(k) or "").strip() for k in keys}
    if not all(out.values()):
        return None
    if not in_text(out["quote"], lines):
        log.info("dropped feedback with a quote the student did not say")
        return None
    return out


async def give_feedback(llm, transcript: list[tuple[str, str]], notes: list[str], reason: str = "", warm: tuple[str, ...] = (), hurt: tuple[str, ...] = ()) -> dict:
    lines = [text for who, text in transcript if who == "student"]
    if len(lines) < MIN_STUDENT_LINES:
        return {"enough": False, "summary": "This visit was too short to give useful feedback. Try talking with Margaret for a few minutes."}

    conversation = "\n".join(f"{'STUDENT' if who == 'student' else 'MARGARET'}: {text}" for who, text in transcript)
    if reason:
        conversation += f"\n\nMARGARET'S PRIVATE REASON:\n{reason}"
    if warm:
        conversation += "\n\nLINES THAT WERE WARM:\n" + "\n".join(f"- {line}" for line in warm)
    if hurt:
        conversation += "\n\nLINES THAT HURT HER TRUST, worst first:\n" + "\n".join(f"- {line}" for line in hurt)
    if notes:
        conversation += "\n\nMEASURED FROM THEIR VOICE:\n" + "\n".join(f"- {n}" for n in notes)
    messages = [{"role": "system", "content": PROMPT}, {"role": "user", "content": conversation}]

    answer = await llm.ask_json(messages, max_tokens=1200, timeout_s=45)
    result = _read(answer, lines, reason, warm)
    if hurt and not any(result[area]["try_next"] for area in AREAS):
        # A good ending must not hide a bad start, so ask once more.
        messages.append({"role": "user", "content": "You left out what to change. Write it again, and use \"try_next\" for the worst of the LINES THAT HURT HER TRUST."})
        second = _read(await llm.ask_json(messages, max_tokens=1200, timeout_s=45), lines, reason, warm)
        if any(second[area]["try_next"] for area in AREAS):
            result = second
    return result


def _read(answer: dict, lines: list[str], reason: str, warm: tuple[str, ...]) -> dict:
    result: dict = {"enough": True, "summary": str(answer.get("summary", "")).strip()}
    if reason:
        told = answer.get("she_told_them") is True
        result["reason"] = {"told": told, "text": reason if told else ""}
    for area in AREAS:
        section = answer.get(area) if isinstance(answer.get(area), dict) else {}
        result[area] = {
            "went_well": _checked(section.get("went_well"), ("quote", "why"), lines),
            "try_next": _checked(section.get("try_next"), ("quote", "why", "instead"), lines),
        }
    # A line cannot be praised and corrected in the same report, and a line that was warm
    # and earned her trust is never corrected, whatever the coach thinks of it.
    praised = {plain(result[a]["went_well"]["quote"]) for a in AREAS if result[a]["went_well"]}
    corrected: set[str] = set()  # once is enough
    for area in AREAS:
        point = result[area]["try_next"]
        if not point:
            continue
        quote = plain(point["quote"])
        if quote in praised or quote in corrected or in_text(quote, list(warm)):
            result[area]["try_next"] = None
        corrected.add(quote)
    return result
