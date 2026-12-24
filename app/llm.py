"""One small client for every provider: streaming replies, JSON answers and token counts."""

from __future__ import annotations

import asyncio
import json
import logging
import re
import ssl
from dataclasses import dataclass
from functools import lru_cache
from typing import AsyncIterator, Awaitable, Callable

from openai import APIConnectionError, APIStatusError, AsyncOpenAI, BadRequestError, DefaultAsyncHttpxClient

from .config import ModelConfig
from .text import ThinkTagSplitter


log = logging.getLogger("margaret.llm")

_THINKS_FIRST = re.compile(r"gpt-oss|gpt-5|gemini-(2\.5|[3-9])|(^|/)o\d")

# Most answers start within a second. Now and then one stalls for ten, so after this
# long the same question is asked again and whichever answer comes first is used.
ASK_AGAIN_AFTER_S = 2.5
ASK_BACKUP_AFTER_S = 4.0  # a provider that stalls twice is probably having a bad moment


@lru_cache(maxsize=1)
def _tls() -> ssl.SSLContext:
    """Loading the certificates takes about a third of a second, so do it once. Holds no keys."""
    return ssl.create_default_context()


@dataclass
class Usage:
    """Token totals for one visit. Shared by every model call in that visit."""

    input_tokens: int = 0
    output_tokens: int = 0
    calls: int = 0
    calls_without_usage: int = 0

    def add(self, usage) -> None:
        self.calls += 1
        if usage is None:
            self.calls_without_usage += 1
            return
        self.input_tokens += getattr(usage, "prompt_tokens", 0) or 0
        self.output_tokens += getattr(usage, "completion_tokens", 0) or 0


def parse_json(text: str) -> dict:
    """Read the first JSON object in a reply, even if the model wrapped it in other text."""
    decoder = json.JSONDecoder()
    for i, char in enumerate(text):
        if char == "{":
            try:
                value, _ = decoder.raw_decode(text[i:])
            except json.JSONDecodeError:
                continue
            if isinstance(value, dict):
                return value
    raise ValueError("no JSON object in the model's reply")


def make_client(cfg: ModelConfig) -> AsyncOpenAI:
    headers = {}
    if "api.anthropic.com" in cfg.base_url:
        headers = {"x-api-key": cfg.api_key, "anthropic-version": "2023-06-01"}
    return AsyncOpenAI(
        base_url=cfg.base_url,
        api_key=cfg.api_key or "not-needed",
        default_headers=headers,
        timeout=30,
        max_retries=0 if cfg.backup else 1,  # with a backup, moving on beats waiting for a limit to pass
        http_client=DefaultAsyncHttpxClient(verify=_tls()),
    )


class LLM:
    def __init__(self, cfg: ModelConfig, usage: Usage | None = None) -> None:
        self.cfg = cfg
        self.usage = usage or Usage()
        self._dropped: set[str] = set()  # settings this model turned out not to accept
        self.client = make_client(cfg)
        self._second: LLM | None = None

    def _use_backup(self) -> bool:
        """Switch to the second provider for the rest of the visit. False if there isn't one."""
        if not self.cfg.backup:
            return False
        log.warning("main provider failed, switching to the backup")
        self.cfg, self._dropped, self._second = self.cfg.backup, set(), None
        self.client = make_client(self.cfg)
        return True

    def _adapt(self, kwargs: dict) -> dict:
        out = dict(kwargs)
        if _THINKS_FIRST.search(self.cfg.model):
            # Hidden thinking counts towards the length limit, so keep it short and leave room for it.
            out["reasoning_effort"] = "minimal" if "gemini" in self.cfg.model and "minimal" not in self._dropped else "low"
            out["max_tokens"] = out.get("max_tokens", 0) + 600
        for name in self._dropped:
            value = out.pop(name, None)
            if name == "max_tokens" and value:
                out["max_completion_tokens"] = value
        return out

    async def _create(self, **kwargs):
        """Providers disagree on optional settings, so drop the one they reject and retry."""
        asked_again = False
        while True:
            cfg = self.cfg
            try:
                return await self.client.chat.completions.create(model=self.cfg.model, **self._adapt(kwargs))
            except BadRequestError as exc:
                message = str(exc).lower().replace("thinking", "reasoning_effort")
                rejected = next(
                    (n for n in ("max_tokens", "temperature", "stream_options", "reasoning_effort")
                     if n in message and n not in self._dropped),
                    None,
                )
                if rejected is None:
                    raise
                if rejected == "reasoning_effort" and "gemini" in cfg.model and "minimal" not in self._dropped:
                    rejected = "minimal"  # some Gemini models only go down to "low"
                self._dropped.add(rejected)
            except (APIStatusError, APIConnectionError) as exc:
                # Key expired, account closed, limit reached or server down.
                # Two calls can fail together, so only the first one switches.
                status = getattr(exc, "status_code", None)
                log.warning("%s failed: %s %s", cfg.model, type(exc).__name__, status or "")
                if cfg.backup and not asked_again and (status is None or status >= 500):
                    asked_again = True  # one hiccup is no reason to change AI for the whole visit
                    continue
                if cfg is self.cfg and not self._use_backup():
                    raise

    async def _first_answer(self, ask: Callable[[LLM], Awaitable]):
        """Ask, ask again if that is slow, then ask the backup as well. Return whichever answers first."""
        tasks, winner = [asyncio.ensure_future(ask(self))], None
        later = [(ASK_AGAIN_AFTER_S, lambda: ask(self))]
        if self.cfg.backup:
            later.append((ASK_BACKUP_AFTER_S - ASK_AGAIN_AFTER_S, lambda: self._spare()._first_answer(ask)))
        try:
            while waiting := [t for t in tasks if not t.done()]:
                await asyncio.wait(waiting, timeout=later[0][0] if later else None, return_when=asyncio.FIRST_COMPLETED)
                winner = next((t for t in tasks if t.done() and t.exception() is None), None)
                if winner:
                    return winner.result()
                if later and not any(t.done() for t in waiting):
                    self.usage.add(None)
                    tasks.append(asyncio.ensure_future(later.pop(0)[1]()))
            return tasks[0].result()  # all failed, so raise the first error
        finally:
            for task in tasks:
                if task is not winner:
                    task.cancel()

    def _spare(self) -> LLM:
        """The backup, ready to be asked alongside this provider. If it is already in use, that is this one."""
        if self.cfg.backup and self._second is None:
            self._second = LLM(self.cfg.backup, self.usage)
        return self._second or self

    async def _open_stream(self, **kwargs):
        """Open a stream and wait for its first event, which is where the stalls happen."""
        response = await self._create(stream=True, stream_options={"include_usage": True}, **kwargs)
        try:
            return response, await anext(aiter(response), None)
        except BaseException:
            await response.close()
            raise

    async def stream(self, messages: list[dict], max_tokens: int = 200, temperature: float = 0.8) -> AsyncIterator[str]:
        """Yield the visible reply as it is written. Hidden reasoning is thrown away."""
        response, first = await self._first_answer(
            lambda llm: llm._open_stream(messages=messages, max_tokens=max_tokens, temperature=temperature)
        )

        async def events():
            if first is not None:
                yield first
            async for event in response:
                yield event

        splitter = ThinkTagSplitter()
        usage = None
        try:
            async for event in events():
                usage = getattr(event, "usage", None) or usage
                if not event.choices:
                    continue
                if content := event.choices[0].delta.content:
                    for kind, text in splitter.feed(content):
                        if kind == "text":
                            yield text
            for kind, text in splitter.flush():
                if kind == "text":
                    yield text
        finally:
            self.usage.add(usage)
            await response.close()

    async def ask_json(self, messages: list[dict], max_tokens: int = 400, timeout_s: float = 8.0, attempts: int = 2) -> dict:
        """Ask for a JSON object. Retries once if the reply cannot be read."""
        async with asyncio.timeout(timeout_s):
            for attempt in range(attempts):
                response = await self._first_answer(
                    lambda llm: llm._create(messages=messages, max_tokens=max_tokens, temperature=0)
                )
                self.usage.add(response.usage)
                try:
                    return parse_json(response.choices[0].message.content or "")
                except ValueError:
                    if attempt == attempts - 1:
                        raise
        raise AssertionError("unreachable")

    async def warm_up(self, connections: int = 1) -> None:
        """Open connections early, so the first reply does not have to wait for them."""
        await asyncio.gather(*(self.client.models.list() for _ in range(connections)), return_exceptions=True)

    async def list_models(self) -> list[str]:
        page = await self.client.models.list()
        return sorted(m.id.removeprefix("models/") for m in page.data)
