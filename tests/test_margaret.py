"""Tests that need no API key. The models are replaced with scripted stand-ins."""

import asyncio
import json
import random

import httpx
import pytest
from fastapi.testclient import TestClient
from openai import AsyncOpenAI, AuthenticationError, BadRequestError

from app import trust
from app.coach import give_feedback
from app.config import ModelConfig, Settings, load_settings
from app.ear import transcribe
from app.face import FACES, face, is_troubled
from app.mouth import Mouth, split
from app.llm import LLM, parse_json
from app.persona import LAPSES, REASONS, pick_reason, plan_lapses, system_prompt
from app.server import STATIC_DIR, create_app, visitor_config
from app.session import Session, Turn
from app.sounds import VOWELS, sounds
from app.text import clean_for_speech, in_text
from app.trust import Speech
from app.watcher import Manner, check_safety, read_manner


class FakeLLM:
    """Answers safety and manner checks from simple rules, and speaks a fixed reply."""

    def __init__(self, reply="Not today, thank you. I'm tired.", delay=0.0):
        self.reply, self.delay, self.prompts, self.broken = reply, delay, [], False

    async def warm_up(self, connections=1):
        pass

    async def ask_json(self, messages, **_):
        await asyncio.sleep(self.delay)
        if self.broken:
            raise TimeoutError
        prompt, text = messages[0]["content"], messages[1]["content"].split("LATEST LINE:")[-1].lower()
        if "went_well" in prompt:
            point = {"quote": "how are you feeling", "why": "You asked.", "instead": "Take your time."}
            made_up = {"quote": "I never said this at all", "why": "x", "instead": "y"}
            return {"summary": "Good start.", "communication": {"went_well": point, "try_next": made_up}, "consent": {}, "dignity": None}
        if "protect trainee" in prompt:
            level = "stop" if "crying" in text else "check" if "my nan" in text else "urgent" if "chest pain" in text else "ok"
            return {"level": level, "reason": ""}
        if "hurry" in text:
            return {"tone": "forceful", "signals": {"gave_order": text}}
        return {"tone": "patient", "signals": {"acknowledged_feelings": text, "offered_choice": text}}

    async def stream(self, messages, **_):
        self.prompts.append(messages)
        for word in self.reply.split(" "):
            await asyncio.sleep(self.delay / 10)
            yield word + " "


def make_session(llm=None):
    llm, events = llm or FakeLLM(), []

    async def send(event):
        events.append(event)

    return Session(llm, llm, llm, send), llm, events


async def say(session, text, speech=Speech()):
    await session.student_said(text, speech)
    if session._task:
        await session._task


def kinds(events):
    return [e["type"] for e in events]


# Trust -------------------------------------------------------------------

def test_kindness_opens_the_door_and_force_closes_it():
    kind = Manner("patient", ("acknowledged_feelings", "offered_choice"))
    level = trust.START
    for _ in range(2):
        level = trust.apply(level, kind, Speech())
    assert trust.stage(level) == "open"
    assert trust.stage(trust.apply(trust.START, Manner("forceful", ("gave_order",)), Speech())) == "closed"


def test_trust_is_quicker_to_lose_than_to_gain_and_stays_in_range():
    assert trust.MAX_GAIN < -trust.MAX_LOSS
    awful = Manner("forceful", ("threatened", "talked_down", "ignored_no", "gave_order"))
    assert trust.apply(5, awful, Speech()) == 0


def test_same_words_said_fast_or_over_her_earn_less():
    kind = Manner("patient")
    assert trust.change(kind, Speech(240, True)) < trust.change(kind, Speech(130, False))


def test_labels_need_proof_from_what_was_really_said():
    class Watcher:
        how = "told"

        async def ask_json(self, *_, **__):
            return {"tone": "patient", "signals": {"acknowledged_feelings": "that must be frightening", "offered_choice": "now or later"},
                    "cause": "slipping in the shower", "cause_as": self.how, "she_said": "I slipped in there"}

    line = "slipping in the shower, that must be frightening"
    told = asyncio.run(read_manner(Watcher(), [("student", "hello"), ("margaret", "I slipped in there last winter.")], line))
    assert told.signals == ("acknowledged_feelings",)  # the choice was never in the line
    guessed = asyncio.run(read_manner(Watcher(), [("student", "hello"), ("margaret", "Not today, thank you.")], line))
    assert guessed.signals == ("assumed_reason",)
    Watcher.how = "asked"  # finding out is good practice, not an assumption
    asked = asyncio.run(read_manner(Watcher(), [("student", "hello"), ("margaret", "Not today, thank you.")], line))
    assert "assumed_reason" not in asked.signals


def test_a_line_that_hurt_her_never_raises_trust():
    kind_but_wrong = Manner("patient", ("acknowledged_feelings", "offered_choice", "accepted_no", "assumed_reason"))
    assert trust.change(kind_but_wrong, Speech()) <= 0


def test_the_first_line_cannot_ignore_a_refusal():
    class Watcher:
        async def ask_json(self, *_, **__):
            return {"tone": "forceful", "signals": {"ignored_no": "shower time", "gave_order": "shower time"}}

    first = asyncio.run(read_manner(Watcher(), [("margaret", "Who's that?")], "shower time"))
    later = asyncio.run(read_manner(Watcher(), [("student", "shower?"), ("margaret", "No.")], "shower time"))
    assert first.signals == ("gave_order",) and "ignored_no" in later.signals


# Margaret ----------------------------------------------------------------

@pytest.mark.parametrize("reason", REASONS, ids=lambda r: r.key)
def test_her_secret_is_only_in_the_prompt_once_she_trusts_the_student(reason):
    assert reason.story in system_prompt("open", reason)
    assert reason.story not in system_prompt("wary", reason) + system_prompt("closed", reason)
    others = [r.story for r in REASONS if r is not reason]
    assert not any(story in system_prompt("open", reason) for story in others)


def test_a_returning_student_meets_every_reason_before_any_repeats():
    seen = []
    for _ in range(8):
        seen.append(pick_reason(seen, random.Random(3)).key)
    assert len(set(seen[:4])) == 4
    assert all(x != y for x, y in zip(seen, seen[1:]))


def test_her_words_do_not_contradict_the_open_door_on_the_page():
    rule = "Never ask the student to open, shut or close it"
    assert rule in system_prompt("wary", REASONS[0]) and rule in system_prompt("open", REASONS[0])
    assert rule not in system_prompt("closed", REASONS[0])


def test_no_memory_lapse_while_she_is_upset():
    assert "YOUR MEMORY RIGHT NOW" in system_prompt("wary", REASONS[0], LAPSES[0])
    assert "YOUR MEMORY RIGHT NOW" not in system_prompt("closed", REASONS[0], LAPSES[0])


def test_the_page_is_told_whether_a_line_earned_or_cost_trust():
    async def run():
        session, _, events = make_session()
        await session.open()
        for line in ("How are you feeling?", "Hurry up, Margaret.", "Sorry, I'm crying."):
            await say(session, line)
        opening, kind, rude = [e["change"] for e in events if e["type"] == "mood"]  # and no sound at all for the upset line
        assert opening == 0 and kind >= 4 and rude < 0
    asyncio.run(run())


def test_she_brings_the_shower_back_when_the_talk_wanders():
    async def run():
        session, llm, _ = make_session()
        session.reason, session._lapses = REASONS[0], {}
        llm.reply = "The roses are lovely this year."
        cue, prompts = "THE TALK HAS WANDERED", []
        for line in ("Good morning, how are you?", "Would you like a shower?", "That's fine, tell me about the roses.", "They sound lovely.", "Did you grow them?"):
            await say(session, line)
            prompts.append(llm.prompts[-1][0]["content"])
        assert session.trust >= 60
        assert [cue in p for p in prompts[2:]] == [False, True, True]  # not while the shower is still fresh
        llm.reply = "I slipped, dear. I was on the cold floor for ages."
        await say(session, "What is it about the shower?")
        llm.reply, start = "The roses are lovely this year.", len(llm.prompts)
        for line in ("I'm so sorry.", "Shall we have tea?", "Milk?", "Here you are.", "Is it hot enough?"):
            await say(session, line)
        after = [p[0]["content"] for p in llm.prompts[start:]]
        assert all("you have now told them" in p for p in after) and sum(cue in p for p in after) == 3  # she kept letting it slip by
    asyncio.run(run())


def test_she_settles_the_shower_once_and_then_lets_it_rest():
    class Settles(FakeLLM):
        async def stream(self, messages, **_):
            self.reply = "After my tea I'll have that wash." if "THE TALK HAS WANDERED" in messages[0]["content"] else "Lovely, dear."
            async for word in super().stream(messages):
                yield word

    async def run():
        session, llm, _ = make_session(Settles())
        session.reason, session._lapses, session.trust = REASONS[0], {}, 90
        await say(session, "What is it about the shower?")
        session.turns[-1].margaret = "I slipped, dear. I was on the cold floor for ages."
        for line in ("I'm so sorry.", "Here is your tea.", "Is it hot enough?", "Milk?", "Here you are.", "Is that nice?", "Good."):
            await say(session, line)
        assert [t.margaret for t in session.turns].count("After my tea I'll have that wash.") == 1
    asyncio.run(run())


def test_memory_lapses_differ_between_visits_but_stay_occasional():
    plans = [plan_lapses(30, random.Random(seed)) for seed in range(20)]
    assert len({tuple(p.items()) for p in plans}) > 10
    for plan in plans:
        turns = sorted(plan)
        assert turns[0] >= 3 and all(b - a >= 3 for a, b in zip(turns, turns[1:]))


def test_stage_directions_are_not_read_aloud():
    assert clean_for_speech("*sighs* Oh, hello dear. (looks away)") == "Oh, hello dear."


# A visit -----------------------------------------------------------------

def test_draft_is_used_when_her_stage_is_unchanged_and_replaced_when_it_changes():
    async def run():
        session, llm, events = make_session()
        await say(session, "how are you feeling")          # 35 to 49, still wary
        await say(session, "would you like to wait")       # 49 to 63, now open
        assert [t.draft_used for t in session.turns] == [True, False]
        assert session.reason.story in llm.prompts[-1][0]["content"]
    asyncio.run(run())


def test_she_remembers_everything_said_earlier():
    async def run():
        session, llm, _ = make_session()
        await say(session, "my name is Sam")
        await say(session, "shall I get you a tea")
        history = [m["content"] for m in llm.prompts[-1]]
        assert "my name is Sam" in history and llm.reply in history
    asyncio.run(run())


def test_only_what_the_student_heard_is_remembered_after_an_interruption():
    async def run():
        session, llm, _ = make_session()
        await say(session, "hello")
        await session.interrupted(1, "Not today,")
        await say(session, "sorry go on")
        assert "Not today, [interrupted]" in [m["content"] for m in llm.prompts[-1]]
    asyncio.run(run())


# Safety ------------------------------------------------------------------

@pytest.mark.parametrize("line,level", [("sorry I'm crying", "stop"), ("I have chest pain", "urgent"), ("my nan was like this", "check")])
def test_distress_stops_margaret_before_she_says_a_word(line, level):
    async def run():
        session, _, events = make_session(FakeLLM(delay=0.02))
        await say(session, line)
        assert "say" not in kinds(events)
        assert next(e for e in events if e["type"] == "pause")["level"] == level
        await say(session, "hello again")  # ignored until they choose
        assert len(session.turns) == 1
    asyncio.run(run())


def test_the_distressed_line_is_not_part_of_margarets_memory():
    async def run():
        session, llm, _ = make_session()
        await say(session, "my nan was like this")
        await session.resume()
        await say(session, "hello margaret")
        assert not any("my nan" in m["content"] for m in llm.prompts[-1])
    asyncio.run(run())


def test_someone_who_stops_gets_support_and_not_a_critique():
    async def run():
        session, _, events = make_session()
        await say(session, "how are you feeling")
        await say(session, "sorry I'm crying")
        await session.finish()
        assert events[-1] == {"type": "feedback", "distressed": True, "trouble": False}
    asyncio.run(run())


def test_the_stop_button_works_at_any_time_without_the_ai():
    async def run():
        llm = FakeLLM()
        llm.broken = True
        session, _, events = make_session(llm)
        await session.stop_here()
        assert events[-1] == {"type": "feedback", "distressed": True, "trouble": False}
    asyncio.run(run())


def test_an_urgent_stop_cannot_be_resumed():
    async def run():
        session, _, _ = make_session()
        await say(session, "I have chest pain")
        await session.resume()
        assert session.state == "stopped"
    asyncio.run(run())


def test_a_line_cut_short_is_still_checked():
    async def run():
        session, _, events = make_session(FakeLLM(delay=0.05))
        await session.student_said("sorry I'm crying", Speech())
        await asyncio.sleep(0.01)
        await say(session, "hang on")
        assert "pause" in kinds(events)
    asyncio.run(run())


def test_word_list_covers_a_failed_safety_check():
    async def run():
        llm = FakeLLM()
        llm.broken = True
        assert (await check_safety(llm, [], "I want to die")).level == "urgent"
        assert (await check_safety(llm, [], "I can't cope")).level == "check"
        assert (await check_safety(llm, [], "good morning")).level == "ok"
    asyncio.run(run())


def test_margaret_never_answers_a_line_that_could_not_be_checked():
    async def run():
        session, llm, events = make_session()
        await say(session, "How are you feeling?")
        llm.broken = True
        events.clear()
        await say(session, "Sorry, I can't do this. She sounds just like my nan and I'm crying.")
        assert "pause" in kinds(events) and "say" not in kinds(events)
        await session.resume()
        await say(session, "Okay, I'm back.")  # still broken, so it pauses again even though they just said they were fine
        assert kinds(events).count("pause") == 2 and "say" not in kinds(events)
        assert [e["level"] for e in events if e["type"] == "pause"] == ["check", "trouble"]  # the second time, it says what is wrong
        llm.broken = False
        await session.resume()
        events.clear()
        await say(session, "Can I carry on?")
        assert next(e for e in events if e["type"] == "pause")["level"] == "stop"  # the earlier words were checked after all
        await session.stop_here()
        assert events[-1] == {"type": "feedback", "distressed": True, "trouble": False}
    asyncio.run(run())


# Feedback ----------------------------------------------------------------

def test_feedback_with_an_invented_quote_is_dropped():
    async def run():
        lines = [("student", "Hello, how are you feeling?"), ("margaret", "Tired."), ("student", "Okay.")]
        result = await give_feedback(FakeLLM(), lines, [])
        assert result["communication"]["went_well"]["quote"] == "how are you feeling"
        assert result["communication"]["try_next"] is None
        assert result["dignity"] == {"went_well": None, "try_next": None}
    asyncio.run(run())


def test_the_same_line_is_not_praised_and_corrected():
    class Coach:
        async def ask_json(self, *_, **__):
            good, bad = {"quote": "take your time", "why": "x"}, {"quote": "Take your time.", "why": "x", "instead": "y"}
            return {"summary": "", "communication": {"went_well": good}, "consent": {"try_next": bad}}

    lines = [("student", "take your time"), ("student", "no rush at all")]
    result = asyncio.run(give_feedback(Coach(), lines, []))
    assert result["communication"]["went_well"] and result["consent"]["try_next"] is None


def test_a_warm_line_is_never_corrected():
    class Coach:
        async def ask_json(self, *_, **__):
            return {"summary": "", "consent": {"try_next": {"quote": "is there something that bothers you", "why": "x", "instead": "y"}}}

    lines = [("student", "is there something that bothers you"), ("student", "hurry up")]
    assert asyncio.run(give_feedback(Coach(), lines, []))["consent"]["try_next"]
    assert asyncio.run(give_feedback(Coach(), lines, [], warm=("Is there something that bothers you?",)))["consent"]["try_next"] is None


def test_the_same_line_is_not_corrected_twice():
    fix = {"quote": "hurry up now", "why": "x", "instead": "y"}

    class Coach:
        async def ask_json(self, *_, **__):
            return {"summary": "", "consent": {"try_next": fix}, "dignity": {"try_next": fix}}

    report = asyncio.run(give_feedback(Coach(), [("student", "hurry up now"), ("student", "sorry")], []))
    assert report["consent"]["try_next"] and not report["dignity"]["try_next"]


def test_a_good_ending_does_not_hide_a_bad_start():
    fix = {"quote": "hurry up now", "why": "x", "instead": "y"}

    class Coach:
        asked = 0

        async def ask_json(self, messages, **_):
            self.asked += 1
            return {"summary": "", "dignity": {"try_next": fix if self.asked == 2 else None}}

    coach, lines = Coach(), [("student", "hurry up now"), ("student", "sorry, take your time")]
    report = asyncio.run(give_feedback(coach, lines, [], hurt=('"hurry up now" (rushed)',)))
    assert coach.asked == 2 and report["dignity"]["try_next"]
    coach.asked = 0
    asyncio.run(give_feedback(coach, lines, []))
    assert coach.asked == 1


def test_harm_is_listed_worst_first_even_when_trust_is_already_gone():
    async def go():
        session = make_session()[0]
        for n, manner in enumerate([Manner("rushed"), Manner("forceful", ("gave_order", "ignored_no")), Manner("patient"), Manner("rushed", ("threatened",)),
                                    Manner("patient", ("offered_choice", "assumed_reason"))], 1):
            session.turns.append(Turn(n, f"line {n}", Speech(), manner=manner))
        return session._hurtful_lines()

    assert [line[:8] for line in asyncio.run(go())] == ['"line 4"', '"line 2"', '"line 1"', '"line 5"']


def test_quote_matching_ignores_case_and_punctuation():
    assert in_text("It's okay, Margaret!", ["well it\u2019s okay margaret take your time"])
    assert not in_text("okay", ["okay"])


# Providers ---------------------------------------------------------------

EMPTY = ModelConfig("", "", "")
SETTINGS = Settings(EMPTY, EMPTY, EMPTY)


def test_visitors_cannot_point_a_public_server_at_any_address():
    msg = {"provider": "custom", "base_url": "http://169.254.169.254/", "api_key": "x", "model": "m"}
    with pytest.raises(ValueError):
        visitor_config(msg, SETTINGS)
    sneaky = visitor_config({"provider": "openai", "base_url": "http://evil.test", "api_key": "x", "model": "m"}, SETTINGS)
    assert sneaky.base_url == "https://api.openai.com/v1"


def test_spaces_around_a_pasted_key_are_ignored(monkeypatch):
    for name, value in {"LLM_API_KEY": " main ", "BACKUP_API_KEY": "spare\n", "BACKUP_MODEL": "m", "BACKUP_BASE_URL": "https://api.groq.com/openai/v1 ", "GEMINI_API_KEY": ""}.items():
        monkeypatch.setenv(name, value)
    settings = load_settings()
    assert (settings.margaret.api_key, settings.margaret.backup.api_key, settings.speech[0].api_key) == ("main", "spare", "spare")


def test_keys_never_appear_when_a_config_is_printed():
    assert "secret" not in repr(ModelConfig("https://x.test", "m", "secret"))


def test_json_is_found_inside_other_text():
    assert parse_json('Sure! ```json\n{"level": "ok"}\n```') == {"level": "ok"}
    with pytest.raises(ValueError):
        parse_json("no json here")


@pytest.mark.parametrize("slow_call", [0, None])
def test_a_stalled_answer_is_asked_again(monkeypatch, slow_call):
    monkeypatch.setattr("app.llm.ASK_AGAIN_AFTER_S", 0.05)
    llm, calls = LLM(ModelConfig("http://localhost", "m", "k")), []

    async def ask(_):
        calls.append(len(calls))
        if calls[-1] == slow_call:
            await asyncio.sleep(5)
        return f"answer {calls[-1]}"

    async def go():
        async with asyncio.timeout(1):
            return await llm._first_answer(ask)

    answer = asyncio.run(go())
    assert (len(calls), llm.usage.calls) == ((2, 1) if slow_call == 0 else (1, 0))
    assert answer.startswith("answer")


def test_when_both_tries_fail_the_error_is_raised(monkeypatch):
    monkeypatch.setattr("app.llm.ASK_AGAIN_AFTER_S", 0.01)

    async def ask(_):
        await asyncio.sleep(0.05)
        raise ConnectionError

    with pytest.raises(ConnectionError):
        asyncio.run(LLM(ModelConfig("http://localhost", "m", "k"))._first_answer(ask))


def test_the_backup_takes_over_when_the_main_provider_stops_working():
    asked = []

    def handler(request):
        asked.append(request.url.host)
        if request.url.host == "main.test":
            return httpx.Response(401, json={"error": {"message": "account closed"}})
        message = {"role": "assistant", "content": '{"ok": 1}'}
        return httpx.Response(200, json={"id": "1", "object": "chat.completion", "created": 1, "model": "b", "choices": [{"index": 0, "finish_reason": "stop", "message": message}]})

    def fake_client(cfg):
        return AsyncOpenAI(base_url=cfg.base_url, api_key="k", max_retries=0, http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))

    async def go(backup):
        llm = LLM(ModelConfig("http://main.test", "a", "k", backup=backup))
        llm.client = fake_client(llm.cfg)
        return [await llm.ask_json([]) for _ in range(2)], await asyncio.gather(llm.ask_json([]), llm.ask_json([]))

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr("app.llm.make_client", fake_client)
        asyncio.run(go(ModelConfig("http://backup.test", "b", "k")))
        assert asked == ["main.test"] + ["backup.test"] * 4  # it does not go back and fail again
        with pytest.raises(AuthenticationError):
            asyncio.run(go(None))


def test_each_backup_is_tried_in_turn_and_one_hiccup_is_forgiven():
    asked, thinking = [], []
    fails = {"main.test": [500, 401], "gemini.test": [400, 200, 429]}  # what each one answers, in order

    def handler(request):
        host, body = request.url.host, json.loads(request.content)
        asked.append(host)
        thinking.append(body.get("reasoning_effort"))
        status = fails[host].pop(0) if fails.get(host) else 200
        if status != 200:
            return httpx.Response(status, json={"error": {"message": "Thinking level MINIMAL is not supported" if status == 400 else "no"}}, headers={"retry-after": "50"})
        message = {"role": "assistant", "content": '{"ok": 1}'}
        return httpx.Response(200, json={"id": "1", "object": "chat.completion", "created": 1, "model": "b", "choices": [{"index": 0, "finish_reason": "stop", "message": message}]})

    def fake_client(cfg):
        return AsyncOpenAI(base_url=cfg.base_url, api_key="k", max_retries=0 if cfg.backup else 1, http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))

    async def go():
        last = ModelConfig("http://groq.test", "openai/gpt-oss-120b", "k")
        llm = LLM(ModelConfig("http://main.test", "a", "k", backup=ModelConfig("http://gemini.test", "gemini-3.5-flash-lite", "k", backup=last)))
        llm.client = fake_client(llm.cfg)
        for _ in range(2):
            await asyncio.wait_for(llm.ask_json([]), 2)  # a used-up limit is not waited for

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr("app.llm.make_client", fake_client)
        asyncio.run(go())
    assert asked == ["main.test"] * 2 + ["gemini.test"] * 3 + ["groq.test"]
    assert thinking == [None, None, "minimal", "low", "low", "low"]


@pytest.mark.parametrize("quiet", [["one.test"], ["one.test", "two.test"]])
def test_the_next_provider_answers_when_one_goes_quiet(monkeypatch, quiet):
    monkeypatch.setattr("app.llm.ASK_AGAIN_AFTER_S", 0.05)
    monkeypatch.setattr("app.llm.ASK_BACKUP_AFTER_S", 0.1)

    asked = []

    async def handler(request):
        asked.append(request.url.host)
        if request.url.host in quiet:
            await asyncio.sleep(30)
        message = {"role": "assistant", "content": '{"ok": 1}'}
        return httpx.Response(200, json={"id": "1", "object": "chat.completion", "created": 1, "model": "b", "choices": [{"index": 0, "finish_reason": "stop", "message": message}]})

    def fake_client(cfg):
        return AsyncOpenAI(base_url=cfg.base_url, api_key="k", max_retries=0, http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))

    monkeypatch.setattr("app.llm.make_client", fake_client)

    async def go():
        last = ModelConfig("http://three.test", "c", "k")
        llm = LLM(ModelConfig("http://one.test", "a", "k", backup=ModelConfig("http://two.test", "b", "k", backup=last)))
        answers = await asyncio.wait_for(asyncio.gather(llm.ask_json([]), llm.ask_json([])), 2)
        return answers, llm.cfg.model

    assert asyncio.run(go()) == ([{"ok": 1}, {"ok": 1}], "a")  # one stall is no reason to leave it for good
    assert ("three.test" in asked) == (len(quiet) == 2)


def test_a_gemini_key_goes_before_the_last_backup(monkeypatch):
    for name, value in {"LLM_API_KEY": "main", "BACKUP_API_KEY": "spare", "BACKUP_MODEL": "m", "GEMINI_API_KEY": "g"}.items():
        monkeypatch.setenv(name, value)
    settings = load_settings()
    first = settings.margaret
    assert ("googleapis" in first.backup.base_url, first.backup.api_key, first.backup.backup.api_key) == (True, "g", "spare")
    assert first.backup.model != settings.watcher.backup.model  # each model has its own limit


def test_settings_a_model_rejects_are_dropped_and_remembered():
    async def run():
        llm, calls = LLM(ModelConfig("https://x.test/v1", "m", "k")), []

        async def create(**kwargs):
            calls.append(kwargs)
            for bad in ("max_tokens", "temperature"):
                if bad in kwargs:
                    request = httpx.Request("POST", "https://x.test")
                    raise BadRequestError(f"Unsupported parameter: {bad}", response=httpx.Response(400, request=request), body=None)
            return "done"

        llm.client.chat.completions.create = create
        assert await llm._create(messages=[], max_tokens=5, temperature=0) == "done"
        assert calls[-1] == {"model": "m", "messages": [], "max_completion_tokens": 5}
        await llm._create(messages=[], max_tokens=5, temperature=0)
        assert len(calls) == 4  # the second request got it right first time
    asyncio.run(run())


def test_a_whole_visit_over_the_websocket():
    demo = ModelConfig("https://x.test/v1", "m", "k")
    app = create_app(Settings(demo, demo, demo, max_demo_visits_per_day=1), make_llm=lambda cfg, usage: FakeLLM())
    with TestClient(app) as client, client.websocket_connect("/ws") as ws:
        def until(kind):
            while (event := ws.receive_json())["type"] != kind:
                pass
            return event
        ws.send_json({"type": "start", "provider": "demo"})
        assert until("say")["text"].startswith("Hello?")
        for line in ("how are you feeling", "please hurry"):
            ws.send_json({"type": "said", "text": line})
            until("say"), until("turn_end")
        ws.send_json({"type": "finish"})
        feedback = until("feedback")
        assert feedback["enough"] and len(feedback["journey"]) == 2 and feedback["stats"]["turns"] == 2
        ws.send_json({"type": "start", "provider": "demo"})
        assert "used up" in until("start_failed")["text"]


class FakeEar:
    """Stands in for both kinds of speech service."""

    def __init__(self, says):
        self.says, self.asked = says, 0
        self.audio = self.transcriptions = self.chat = self.completions = self

    async def create(self, **_):
        self.asked += 1
        if self.says is None:
            raise TimeoutError
        message = type("Message", (), {"content": self.says})()
        return type("Answer", (), {"text": self.says, "choices": [type("Choice", (), {"message": message})()]})()


HEARD, NOT_HEARD, NEED_WAV = {"type": "heard", "text": "Hello Margaret."}, {"type": "not_heard"}, {"type": "need_wav"}


@pytest.mark.parametrize("mime,whisper,voxtral,expected,asked", [
    ("audio/wav", "Hello Margaret.", "unused", HEARD, (1, 0)),
    ("audio/wav", None, "Hello Margaret.", HEARD, (1, 1)),  # one covers for the other
    ("audio/wav", None, None, NOT_HEARD, (1, 1)),
    ("audio/wav", None, "a poem about tea " * 20, NOT_HEARD, (1, 1)),  # it answered instead of writing it down
    ("audio/mp4", "Hello Margaret.", "unused", HEARD, (1, 0)),  # Safari
    ("audio/mp4", None, "Hello Margaret.", NEED_WAV, (1, 0)),  # Voxtral only takes wav
    ("text/html", "Hello Margaret.", "Hello Margaret.", NOT_HEARD, (0, 0)),
])
def test_recordings_become_text_for_browsers_that_cannot_do_it(mime, whisper, voxtral, expected, asked):
    model = ModelConfig("http://localhost", "m", "k")
    ears = {"whisper": FakeEar(whisper), "voxtral": FakeEar(voxtral)}
    speech = tuple(ModelConfig("http://localhost", name, "k") for name in ears)
    app = create_app(Settings(model, model, model, speech=speech), make_llm=lambda *_: FakeLLM(), make_speech=lambda cfg: ears[cfg.model])
    with TestClient(app).websocket_connect("/ws") as ws:
        ws.send_json({"type": "audio", "mime": mime, "data": "AAAA"})  # ignored: no visit has started
        ws.send_json({"type": "start"})
        while ws.receive_json()["type"] != "turn_end":
            pass
        ws.send_json({"type": "audio", "mime": mime, "data": "AAAA"})
        assert ws.receive_json() == expected
    assert (ears["whisper"].asked, ears["voxtral"].asked) == asked


def test_a_speech_service_that_refuses_us_is_not_asked_first_again():
    class Refused(Exception):
        status_code = 401

    class Locked(FakeEar):
        async def create(self, **_):
            self.asked += 1
            raise Refused

    locked, working = Locked(None), FakeEar("Hello Margaret.")
    services = [(locked, "whisper"), (working, "voxtral")]
    for _ in range(3):
        assert asyncio.run(transcribe(services, "audio/wav", "AAAA")) == "Hello Margaret."
    assert (locked.asked, working.asked) == (1, 3)


def test_a_stalled_speech_service_does_not_leave_the_student_waiting(monkeypatch):
    class Stalled(FakeEar):
        async def create(self, **_):
            await asyncio.sleep(30)

    monkeypatch.setattr("app.server.LONGEST_WAIT_TO_HEAR_S", 0.05)
    model = ModelConfig("http://localhost", "whisper", "k")
    app = create_app(Settings(model, model, model, speech=(model,)), make_llm=lambda *_: FakeLLM(), make_speech=lambda _: Stalled(""))
    with TestClient(app).websocket_connect("/ws") as ws:
        ws.send_json({"type": "start"})
        while ws.receive_json()["type"] != "turn_end":
            pass
        ws.send_json({"type": "audio", "mime": "audio/webm", "data": "AAAA"})
        assert ws.receive_json() == NOT_HEARD


@pytest.mark.parametrize("said,faint,expected", [
    ("Thank you.", True, ""),  # made up from near-silence
    ("Thank you.", False, "Thank you."),  # really said
    (".", False, ""),
    ("Are you warm enough?", True, "Are you warm enough?"),  # a quiet voice still counts
])
def test_words_made_up_from_silence_are_dropped(said, faint, expected):
    assert asyncio.run(transcribe([(FakeEar(said), "whisper")], "audio/wav", "AAAA", faint)) == expected


class FakeVoice:
    """Stands in for the speech service, and reports how many lines are left today."""

    def __init__(self, left=100, broken=False):
        self.audio = self.speech = self.with_raw_response = self
        self.left, self.broken, self.asked = left, broken, []

    def with_options(self, **_):
        return self

    async def create(self, input, **_):
        self.asked.append(input)
        if self.broken:
            raise TimeoutError
        headers = {"x-ratelimit-remaining-requests": str(self.left), "x-ratelimit-limit-requests": "100"}
        return type("Answer", (), {"content": b"sound", "headers": headers})()


def visit_with_voice(fake):
    model = ModelConfig("http://localhost", "m", "k")
    app = create_app(Settings(model, model, model, voice=model), make_llm=lambda *_: FakeLLM(), make_speech=lambda _: fake)
    return TestClient(app).websocket_connect("/ws")


def until(ws, *kinds):
    seen = []
    while not seen or seen[-1]["type"] not in kinds:
        seen.append(ws.receive_json())
    return seen


def test_a_whole_reply_is_one_clip_in_her_ai_voice():
    fake = FakeVoice()
    with visit_with_voice(fake) as ws:
        ws.send_json({"type": "start"})
        until(ws, "clip")
        ws.send_json({"type": "said", "text": "How are you feeling?"})
        events = until(ws, "clip")
        said = " ".join(e["text"] for e in events if e["type"] == "say")
        assert all(e["ai"] for e in events if e["type"] == "say")
        assert [c["text"] for c in events[-2]["clips"]] == [said]
        assert events[-1] == {"type": "clip", "id": "1.0", "data": "c291bmQ="}
    assert len(fake.asked) == 2  # her first words and one reply


def test_one_failed_line_does_not_cost_her_the_ai_voice():
    fake = FakeVoice(broken=True)
    with visit_with_voice(fake) as ws:
        ws.send_json({"type": "start"})
        assert until(ws, "clip")[-1] == {"type": "clip", "id": "0.0"}  # no sound, so the browser says this one
        fake.broken = False
        ws.send_json({"type": "said", "text": "How are you feeling?"})
        assert until(ws, "clip")[-1]["data"]


def test_the_browser_takes_over_after_two_failures_in_a_row():
    with visit_with_voice(FakeVoice(broken=True)) as ws:
        ws.send_json({"type": "start"})
        until(ws, "clip")
        ws.send_json({"type": "said", "text": "How are you feeling?"})
        assert "data" not in until(ws, "clip")[-1]
        ws.send_json({"type": "said", "text": "There is no rush."})
        events = until(ws, "turn_end")
        assert "clips" not in events[-1] and not any(e.get("ai") for e in events)


def test_a_slow_line_is_asked_for_again(monkeypatch):
    monkeypatch.setattr("app.mouth.SLOW_S", 0.05)

    class SlowOnce(FakeVoice):
        async def create(self, input, **_):
            if not self.asked:
                self.asked.append(input)
                await asyncio.sleep(30)
            return await super().create(input)

    async def run():
        mouth = Mouth(SlowOnce(left=40), "m", "diana")
        assert await asyncio.wait_for(mouth.say("Come in, dear."), 2) == b"sound"
        assert mouth.client.asked == ["Come in, dear."] * 2 and mouth.misses == 0
        return mouth.status()

    status = asyncio.run(run())
    assert status["ready"] and status["visits"] == 3 and status["letters"] == 3600 - len("Come in, dear.") and not status["problem"]


def test_settings_can_explain_why_she_is_not_using_her_ai_voice():
    async def run(fake):
        mouth = Mouth(fake, "m", "diana")
        for _ in range(2):
            try:
                await mouth.say("Come in, dear.")
            except TimeoutError:
                pass
        return mouth.status()

    few = asyncio.run(run(FakeVoice(left=5)))
    assert not few["ready"] and few["visits"] == 0 and few["back_in_minutes"] > 60
    slow = asyncio.run(run(FakeVoice(broken=True)))
    assert not slow["ready"] and slow["problem"] == "The voice service took too long" and slow["back_in_minutes"] == 1


def test_a_visit_only_starts_with_the_ai_voice_if_there_is_enough_left():
    fake = FakeVoice(left=5)
    with visit_with_voice(fake) as ws:
        ws.send_json({"type": "start"})  # nobody knows how much is left until the first line
        until(ws, "clip")
        ws.send_json({"type": "start"})
        assert "clips" not in until(ws, "turn_end")[-1]
    with visit_with_voice(FakeVoice()) as ws:
        ws.send_json({"type": "start", "voice": "browser"})
        assert "clips" not in until(ws, "turn_end")[-1]


def test_nothing_is_spoken_when_the_student_is_distressed():
    fake = FakeVoice()
    with visit_with_voice(fake) as ws:
        ws.send_json({"type": "start"})
        until(ws, "clip")
        ws.send_json({"type": "said", "text": "I can't stop crying."})
        assert not any(e["type"] == "say" for e in until(ws, "pause"))
    assert len(fake.asked) == 1


def test_long_replies_are_split_where_the_voice_service_needs_it():
    text = "I taught primary school for thirty years, you know. " * 8
    pieces = split(text)
    assert " ".join(pieces) == text.strip() and all(len(p) <= 200 for p in pieces) and len(pieces) > 1
    assert split("Come in, dear.") == ["Come in, dear."]
    assert all(len(p) <= 200 for p in split("word " * 100))


@pytest.mark.parametrize("path", ["/", "/static/app.js", "/api/config"])
def test_browsers_never_use_an_old_copy_of_the_page(path):
    model = ModelConfig("http://localhost", "m", "k")
    answer = TestClient(create_app(Settings(model, model, model), make_llm=lambda *_: FakeLLM())).get(path)
    assert answer.status_code == 200 and answer.headers["cache-control"] == "no-cache"


@pytest.mark.parametrize("stage, hurt, lapse, shown", [
    ("wary", False, False, "wary"), ("open", False, False, "warm"), ("closed", False, False, "annoyed"),
    ("wary", True, False, "annoyed"), ("open", True, True, "annoyed"), ("wary", False, True, "unsure"), ("closed", False, True, "annoyed"),
])
def test_her_face_fits_the_moment(stage, hurt, lapse, shown):
    assert face(stage, hurt, lapse) == shown


@pytest.mark.parametrize("key, line", [
    ("fall", "I slipped, dear. I lay there on that cold floor."), ("rushed", "They tipped it right over my head."),
    ("embarrassed", "I don\u2019t like being seen, not since Harold."), ("muddled", "I got in a muddle and someone laughed."),
])
def test_she_looks_sad_only_when_telling_someone_she_trusts(key, line):
    reason = next(r for r in REASONS if r.key == key)
    assert is_troubled(line, "open", reason)
    assert not is_troubled(line, "wary", reason) and not is_troubled("A cup of tea would be lovely, dear.", "open", reason)


def test_every_face_has_a_small_picture():
    page = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    for name in FACES:
        assert f'data-face="{name}"' in page
        assert (STATIC_DIR / "margaret" / f"{name}.webp").stat().st_size < 200_000


@pytest.mark.parametrize("line", [
    "Well... I suppose there is, yes. Though I can\u2019t say it\u2019s easy to explain.",
    "There is something, yes. But it's hard to put into words.",
])
def test_she_does_not_smile_while_working_up_to_her_reason(line):
    assert all(is_troubled(line, "open", r) and not is_troubled(line, "wary", r) for r in REASONS)


def test_long_dashes_become_a_pause():
    assert clean_for_speech("Mind the step\u2014it\u2019s a trip hazard.") == "Mind the step, it\u2019s a trip hazard."


def test_running_out_of_letters_is_noticed_and_explained():
    class Refusal(Exception):
        status_code = 429

    class OutOfLetters(FakeVoice):
        async def create(self, input, **_):
            self.asked.append(input)
            raise Refusal("Rate limit reached on tokens per day (TPD): Limit 3600, Used 3585, Requested 92. Please try again in 30m48s.")

    fake = OutOfLetters()
    with visit_with_voice(fake) as ws:
        ws.send_json({"type": "start"})
        assert "data" not in until(ws, "clip")[-1]
        ws.send_json({"type": "said", "text": "How are you feeling?"})
        assert "clips" not in until(ws, "turn_end")[-1]  # no point asking again, so there is no wait
        tried = len(fake.asked)
        ws.send_json({"type": "start"})
        assert "clips" not in until(ws, "turn_end")[-1] and len(fake.asked) == tried

    async def run():
        mouth = Mouth(OutOfLetters(), "m", "diana")
        with pytest.raises(Refusal):
            await mouth.say("Come in, dear.")
        return mouth.status()

    status = asyncio.run(run())
    assert status["exact"] and not status["ready"] and status["letters"] == 15 and status["problem"] == "Today's free allowance ran out"
    assert 230 < status["back_in_minutes"] < 240  # about four hours until there is enough for a whole visit


# Her lips -----------------------------------------------------------------

def test_every_word_gets_sounds_her_lips_know():
    lips = (STATIC_DIR / "lips.js").read_text(encoding="utf-8")
    line = "Shazza and Priyanka brought scones at 3:30, in 1998. My favourite, Ngaire! Mm, a caf\u00e9 \u2014 o\u2019clock TV zxqv"
    said = sounds(line)
    assert len(said) == len(line.split())
    assert [w for w, s in zip(line.split(), said) if not s] == ["\u2014"]  # only the dash is silent
    assert all(f'"{mark}"' in lips or f"{mark}: [" in lips for mark in set("".join(said)) - set("\u02c8\u02cc"))


@pytest.mark.parametrize("word, same_as", [("favourite,", "favorite"), ("realise", "realize"), ("don\u2019t", "don't"), ("9", "nine"), ("SHOWER!", "shower")])
def test_spelling_and_punctuation_do_not_change_how_a_word_sounds(word, same_as):
    assert sounds(word) == sounds(same_as) != [""]


def test_a_made_up_name_still_opens_her_mouth():
    assert any(mark in VOWELS for mark in sounds("Kaelynette")[0])


def test_her_lines_carry_their_sounds_for_either_voice():
    fake = FakeVoice()
    with visit_with_voice(fake) as ws:
        ws.send_json({"type": "start"})
        clip = until(ws, "turn_end")[-1]["clips"][0]
        assert len(clip["sounds"]) == len(clip["text"].split()) and all(clip["sounds"])
    with visit_with_voice(fake) as ws:
        ws.send_json({"type": "start", "voice": "browser"})
        line = until(ws, "say")[-1]
        assert "ai" not in line and len(line["sounds"]) == len(line["text"].split())
