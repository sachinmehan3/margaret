"""Web server: serves the page and runs one visit per WebSocket connection.

    uvicorn app.server:app --reload
"""

from __future__ import annotations

import asyncio
import base64
import datetime
import logging
import random
import time
from pathlib import Path
from urllib.parse import urlparse

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from .config import BASE_DIR, PROVIDERS, ModelConfig, Settings, load_settings
from .ear import NeedsWav, transcribe
from .llm import LLM, Usage, make_client
from .mouth import Mouth, split
from .sounds import sounds, warm_up as load_sounds
from .persona import OPENING_LINE, pick_reason
from .session import Session, explain
from .trust import Speech

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("margaret.server")

MAX_RECORDINGS_PER_VISIT = 60
LONGEST_WAIT_TO_HEAR_S = 15

STATIC_DIR: Path = BASE_DIR / "static"


class DemoLimit:
    """Caps how many visits per day may use the key stored on the server."""

    def __init__(self, per_day: int) -> None:
        self.per_day, self.day, self.used = per_day, None, 0

    def take(self) -> bool:
        today = datetime.date.today()
        if today != self.day:
            self.day, self.used = today, 0
        if self.used >= self.per_day:
            return False
        self.used += 1
        return True


def visitor_config(msg: dict, settings: Settings) -> ModelConfig | None:
    """Build a config from a visitor's own key. None means they chose the demo key.

    The server address comes from our own list. A visitor may only type an address
    when that is switched on, because otherwise a public server could be used to
    reach private addresses on its own network.
    """
    provider = str(msg.get("provider") or "demo")
    if provider == "demo":
        return None
    key, model = str(msg.get("api_key") or "").strip(), str(msg.get("model") or "").strip()
    if provider == "custom" and settings.allow_custom_base_url:
        base_url = str(msg.get("base_url") or "").strip()
        if urlparse(base_url).scheme not in ("http", "https"):
            raise ValueError("Enter a server address that starts with http:// or https://.")
    elif provider in PROVIDERS:
        base_url = PROVIDERS[provider]["base_url"]
        if not key:
            raise ValueError("Enter your API key, or switch back to the demo.")
    else:
        raise ValueError("Choose a provider from the list.")
    return ModelConfig(base_url=base_url, model=model, api_key=key)


def number(value) -> float | None:
    return float(value) if isinstance(value, (int, float)) and 0 < value < 1000 else None


def create_app(settings: Settings | None = None, make_llm=LLM, make_speech=make_client) -> FastAPI:
    cfg = settings or load_settings()
    ears = [(make_speech(service), service.model) for service in cfg.speech]
    mouth = Mouth(make_speech(cfg.voice), cfg.voice.model, cfg.voice_name) if cfg.voice else None
    demo_ready = bool(cfg.margaret.api_key and cfg.margaret.model)
    limit = DemoLimit(cfg.max_demo_visits_per_day)
    app = FastAPI(title="Margaret")
    load_sounds()

    @app.middleware("http")
    async def always_current(request, call_next):
        """Browsers may keep a copy, but must check it is still the latest before using it."""
        response = await call_next(request)
        response.headers.setdefault("Cache-Control", "no-cache")
        return response

    @app.get("/api/config")
    def config() -> dict:
        providers = [{"id": k, "label": v["label"]} for k, v in PROVIDERS.items()]
        if cfg.allow_custom_base_url:
            providers.append({"id": "custom", "label": "Another server"})
        host = urlparse(cfg.margaret.base_url).hostname or ""
        backups, spare = [], cfg.margaret.backup
        while spare:
            backups.append(urlparse(spare.base_url).hostname)
            spare = spare.backup
        return {"demo": demo_ready, "demo_host": host, "backup_hosts": backups, "providers": providers, "speech": bool(ears), "ai_voice": mouth.voice.title() if mouth else None}

    @app.get("/api/voice-status")
    def voice_status() -> dict:
        return mouth.status() if mouth else {}

    @app.get("/api/voice-sample")
    async def voice_sample() -> Response:
        """For the "Try it" button. Always the same line, so it is only ever made once."""
        try:
            return Response(await mouth.say(OPENING_LINE), media_type="audio/wav")
        except Exception as exc:
            log.warning("voice sample failed: %s", type(exc).__name__)
            return Response(status_code=503)

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    def cost(usage: Usage, own_key: bool) -> dict:
        out = {"input_tokens": usage.input_tokens, "output_tokens": usage.output_tokens, "model_calls": usage.calls}
        if not own_key and cfg.price_input_per_m is not None and cfg.price_output_per_m is not None:
            dollars = usage.input_tokens * cfg.price_input_per_m + usage.output_tokens * cfg.price_output_per_m
            out["cost_usd"] = round(dollars / 1_000_000, 5)
        return out

    @app.websocket("/ws")
    async def visit(ws: WebSocket) -> None:
        await ws.accept()
        session: Session | None = None
        usage = Usage()
        own_key = False
        recordings = 0
        hearing: asyncio.Task | None = None
        reasons_met: list[str] = []  # so a second visit is a new conversation

        ai_voice = False  # decided once per visit, so she doesn't change voice halfway without a reason
        misses = 0  # lines in a row her AI voice could not say
        lines: list[str] = []
        speaking: set[asyncio.Task] = set()

        async def send(event: dict) -> None:
            kind = event["type"]
            if kind == "feedback" and "stats" in event:
                event["stats"].update(cost(usage, own_key))
            elif kind == "turn_start":
                hush()
            elif kind == "say" and (lines or (ai_voice and mouth.can_speak())):
                lines.append(event["text"])
                event["ai"] = True
            elif kind == "say":
                event["sounds"] = sounds(event["text"])  # for her lips
            elif kind == "turn_end" and lines:
                # The whole reply is one clip, and only words that passed the safety check get here.
                event["clips"] = [{"id": f"{event['turn']}.{i}", "text": part, "sounds": sounds(part)} for i, part in enumerate(split(" ".join(lines)))]
                lines.clear()
            await tell(event)
            for clip in event.get("clips", ()):
                task = asyncio.create_task(speak(clip["id"], clip["text"]))
                speaking.add(task)
                task.add_done_callback(speaking.discard)

        def hush() -> None:
            lines.clear()
            for task in speaking:
                task.cancel()

        async def speak(clip: str, text: str) -> None:
            nonlocal ai_voice, misses
            started = time.perf_counter()
            try:
                audio = await mouth.say(text)
            except Exception as exc:
                log.warning("her voice failed: %s %s", type(exc).__name__, getattr(exc, "status_code", ""))
                misses += 1
                ai_voice = misses < 2  # one slow line is bad luck, two in a row is a fault
                await tell({"type": "clip", "id": clip})  # no sound, so the page uses the browser's voice
                return
            misses = 0
            log.info("her voice took %.1fs for %d characters", time.perf_counter() - started, len(text))
            await tell({"type": "clip", "id": clip, "data": base64.b64encode(audio).decode()})

        async def tell(event: dict) -> None:
            try:
                await ws.send_json(event)
            except (RuntimeError, WebSocketDisconnect):
                pass  # the page was closed

        async def hear(msg: dict) -> None:
            started = time.perf_counter()
            try:
                text = await asyncio.wait_for(transcribe(ears, str(msg.get("mime") or ""), str(msg.get("data") or ""), bool(msg.get("faint"))), LONGEST_WAIT_TO_HEAR_S)
                log.info("speech to text took %.1fs for %d KB", time.perf_counter() - started, len(str(msg.get("data"))) // 1365)
                await send({"type": "heard", "text": text})
            except NeedsWav:
                await send({"type": "need_wav"})
            except Exception as exc:
                log.warning("speech to text failed: %s %s", type(exc).__name__, getattr(exc, "status_code", ""))
                await send({"type": "not_heard"})

        async def start(msg: dict) -> Session | None:
            nonlocal own_key
            own = visitor_config(msg, cfg)
            own_key = own is not None
            if own is None and not demo_ready:
                raise ValueError("This copy has no demo key. Add your own key in Settings.")
            if own is not None and not own.model:
                raise ValueError("Choose a model in Settings.")
            if own is None and not limit.take():
                raise ValueError("Today's free demo visits are used up. Add your own key in Settings, or come back tomorrow.")
            roles = [own] * 3 if own else [cfg.margaret, cfg.watcher, cfg.coach]
            reason = pick_reason(reasons_met, random.Random())
            reasons_met.append(reason.key)
            return Session(*(make_llm(role, usage) for role in roles), send, max_turns=cfg.max_turns, reason=reason)

        try:
            while True:
                msg = await ws.receive_json()
                if not isinstance(msg, dict):
                    continue
                kind = msg.get("type")
                if kind == "list_models":
                    try:
                        own = visitor_config(msg, cfg)
                        models = await make_llm(own, Usage()).list_models() if own else []
                        await send({"type": "models", "models": models})
                    except ValueError as exc:
                        await send({"type": "models", "error": str(exc)})
                    except Exception as exc:
                        log.info("listing models failed: %s", type(exc).__name__)
                        await send({"type": "models", "error": explain(exc)})
                elif kind == "start":
                    if session:
                        await session.close()
                    hush()
                    misses = 0
                    ai_voice = bool(mouth and msg.get("voice") != "browser" and mouth.ready())
                    usage.__init__()
                    recordings = 0
                    try:
                        session = await start(msg)
                    except ValueError as exc:
                        session = None
                        await send({"type": "start_failed", "text": str(exc)})
                        continue
                    await session.open()
                elif session is None:
                    continue
                elif kind == "said":
                    speech = Speech(number(msg.get("words_per_minute")), bool(msg.get("interrupted")))
                    await session.student_said(str(msg.get("text") or ""), speech)
                elif kind == "audio":
                    # In its own task, so "I need to stop" never waits for it.
                    if hearing:
                        hearing.cancel()
                    recordings += 1
                    if ears and recordings <= MAX_RECORDINGS_PER_VISIT:
                        hearing = asyncio.create_task(hear(msg))
                    else:
                        await send({"type": "not_heard"})
                elif kind == "interrupted":
                    if isinstance(msg.get("turn"), int):
                        await session.interrupted(msg["turn"], str(msg.get("heard") or "")[:2000])
                elif kind == "resume":
                    await session.resume()
                elif kind == "stop":
                    await session.stop_here()
                elif kind == "finish":
                    await session.finish()
        except (WebSocketDisconnect, ValueError):
            pass
        finally:
            if hearing:
                hearing.cancel()
            hush()
            if session:
                await session.close()

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    return app


app = create_app()
