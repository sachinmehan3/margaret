"""Settings from environment variables, plus the providers visitors can bring a key for."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

# All of these accept the OpenAI chat format, so one client covers every provider.
PROVIDERS: dict[str, dict[str, str]] = {
    "openai": {"label": "OpenAI", "base_url": "https://api.openai.com/v1"},
    "anthropic": {"label": "Claude (Anthropic)", "base_url": "https://api.anthropic.com/v1"},
    "gemini": {"label": "Gemini (Google)", "base_url": "https://generativelanguage.googleapis.com/v1beta/openai"},
    "groq": {"label": "Groq", "base_url": "https://api.groq.com/openai/v1"},
    "xai": {"label": "Grok (xAI)", "base_url": "https://api.x.ai/v1"},
    "openrouter": {"label": "OpenRouter", "base_url": "https://openrouter.ai/api/v1"},
    "bedrock": {"label": "Amazon Bedrock", "base_url": "https://bedrock-mantle.us-east-1.api.aws/v1"},
}


@dataclass(frozen=True)
class ModelConfig:
    base_url: str
    model: str
    api_key: str = field(repr=False, default="")  # repr=False keeps keys out of logs and tracebacks
    backup: ModelConfig | None = None  # used when this provider stops answering


@dataclass(frozen=True)
class Settings:
    margaret: ModelConfig
    watcher: ModelConfig
    coach: ModelConfig
    price_input_per_m: float | None = None
    price_output_per_m: float | None = None
    max_turns: int = 30
    max_demo_visits_per_day: int = 100
    allow_custom_base_url: bool = False
    speech: tuple[ModelConfig, ...] = ()  # turn recordings into text for Safari and Firefox, tried in order
    voice: ModelConfig | None = None  # speaks for Margaret. Without it, the browser does
    voice_name: str = "diana"


def _env(name: str, default: str = "") -> str:
    return (os.getenv(name) or "").strip() or default  # a pasted key often brings a space with it


def _price(name: str) -> float | None:
    value = _env(name)
    return float(value) if value else None


def load_settings() -> Settings:
    load_dotenv(BASE_DIR / ".env")
    if extra := _env("EXTRA_ENV_FILE"):
        load_dotenv((BASE_DIR / extra).resolve())  # never overrides values already set

    base_url, api_key = _env("LLM_BASE_URL"), _env("LLM_API_KEY")
    margaret = _env("MARGARET_MODEL")

    backup = None
    if _env("BACKUP_API_KEY") and _env("BACKUP_MODEL"):
        backup = ModelConfig(base_url=_env("BACKUP_BASE_URL", PROVIDERS["groq"]["base_url"]), api_key=_env("BACKUP_API_KEY"), model=_env("BACKUP_MODEL"))

    # Recordings from Safari and Firefox become text with whichever keys are already here.
    speech, groq, voice = [], PROVIDERS["groq"]["base_url"], None
    voice_name = _env("MARGARET_VOICE", "diana")
    for url, key in ((_env("BACKUP_BASE_URL", groq), _env("BACKUP_API_KEY")), (base_url, api_key)):
        if key and url == groq:
            # Each has its own daily allowance on the free plan, so the second takes over when the first runs out.
            for whisper in (_env("WHISPER_MODEL", "whisper-large-v3-turbo"), "whisper-large-v3"):
                speech.append(ModelConfig(base_url=url, api_key=key, model=whisper))
            if voice_name != "browser":
                voice = voice or ModelConfig(base_url=url, api_key=key, model=_env("VOICE_MODEL", "canopylabs/orpheus-v1-english"))
        elif key and "bedrock" in url:
            speech.append(ModelConfig(base_url=url, api_key=key, model=_env("VOXTRAL_MODEL", "mistral.voxtral-small-24b-2507")))

    # Gemini's free plan goes in between, since it allows more than the last backup. Each of its models has
    # its own limit of about 15 requests a minute, so the checks and Margaret's words use different ones.
    # The checks get the model that missed no distress in evals/run_lines.py.
    gemini = {"WATCHER_MODEL": _env("GEMINI_CHECK_MODEL", "gemini-3.5-flash-lite")}
    gemini_words = _env("GEMINI_MODEL", "gemini-3.1-flash-lite")

    def model(name: str) -> ModelConfig:
        spare = backup
        if key := _env("GEMINI_API_KEY"):
            spare = ModelConfig(base_url=PROVIDERS["gemini"]["base_url"], api_key=key, model=gemini.get(name, gemini_words), backup=backup)
        return ModelConfig(base_url=base_url, api_key=api_key, model=_env(name, margaret), backup=spare)

    return Settings(
        margaret=model("MARGARET_MODEL"),
        watcher=model("WATCHER_MODEL"),
        coach=model("COACH_MODEL"),
        price_input_per_m=_price("PRICE_INPUT_PER_M"),
        price_output_per_m=_price("PRICE_OUTPUT_PER_M"),
        max_turns=int(_env("MAX_TURNS", "30")),
        max_demo_visits_per_day=int(_env("MAX_DEMO_VISITS_PER_DAY", "100")),
        speech=tuple(speech),
        voice=voice,
        voice_name=voice_name,
        allow_custom_base_url=_env("ALLOW_CUSTOM_BASE_URL").lower() in ("1", "true", "yes"),
    )
