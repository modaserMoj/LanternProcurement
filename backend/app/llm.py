"""LLM gateway: one place for model calls.

- OpenAI SDK pointed at OpenRouter; direct OpenAI as automatic fallback (and primary if it's the only key)
- Provider errors: transient ones (timeouts, 429, 5xx) are retried by the SDK; permanent ones
  (bad key, unknown model, 4xx) fail fast and switch to the fallback provider
- Prompt caching: the static system prompt (incl. topic list) is marked cacheable for Claude models
- JSON-only outputs validated by Pydantic + step checks, retried with the validation error fed back
- Disk cache keyed by (model, prompt version, system, input) -> reruns are free and identical
- Every call logged to llm_calls (tokens, cached prompt tokens, cost, latency, status)
"""
from __future__ import annotations

import hashlib
import json
import re
import threading
import time
from pathlib import Path
from typing import Any, Callable, Optional, Type, TypeVar

import openai
from openai import OpenAI
from pydantic import BaseModel, ValidationError

from .config import settings
from .db import SessionLocal
from .models import LLMCall

T = TypeVar("T", bound=BaseModel)


class LLMUnavailable(RuntimeError):
    pass


class LLMFailed(RuntimeError):
    pass


# ------------------------------------------------------------------ providers
class Provider:
    def __init__(self, name: str, client: OpenAI, fast: str, strong: str):
        self.name, self.client, self.fast, self.strong = name, client, fast, strong

    def model(self, tier: str) -> str:
        return self.strong if tier == "strong" else self.fast


_lock = threading.Lock()
_providers: Optional[list[Provider]] = None


def providers() -> list[Provider]:
    global _providers
    with _lock:
        if _providers is None:
            ps = []
            if settings.openrouter_key:
                ps.append(Provider("openrouter", OpenAI(base_url="https://openrouter.ai/api/v1",
                                                        api_key=settings.openrouter_key, timeout=120, max_retries=2),
                                   settings.model_fast, settings.model_strong))
            if settings.openai_key:
                ps.append(Provider("openai", OpenAI(api_key=settings.openai_key, timeout=120, max_retries=2),
                                   settings.openai_model_fast, settings.openai_model_strong))
            if not ps:
                raise LLMUnavailable("No OPENROUTER_API_KEY or OPENAI_API_KEY set in .env")
            _providers = ps
        return _providers


def model_for(tier: str) -> str:
    return providers()[0].model(tier)


def llm_available() -> bool:
    return bool(settings.openrouter_key or settings.openai_key)


def _is_permanent(e: Exception) -> bool:
    """Errors that retrying the same provider can't fix."""
    if isinstance(e, (openai.APITimeoutError, openai.APIConnectionError, openai.RateLimitError)):
        return False
    if isinstance(e, openai.APIStatusError):
        return e.status_code < 500
    return False


def _system_message(p: Provider, model: str, text: str) -> dict:
    # Claude via OpenRouter: mark the static system prompt cacheable (cheaper + faster repeated input).
    if p.name == "openrouter" and model.startswith("anthropic/"):
        return {"role": "system", "content": [{"type": "text", "text": text, "cache_control": {"type": "ephemeral"}}]}
    return {"role": "system", "content": text}


def _complete(tier: str, system: str, messages: list[dict], log: Callable, **kwargs):
    """Try each provider in order. Returns (response, provider, model)."""
    last = None
    for p in providers():
        model = p.model(tier)
        extra = {"extra_body": {"usage": {"include": True}}} if p.name == "openrouter" else {}
        t0 = time.time()
        try:
            resp = p.client.chat.completions.create(
                model=model, messages=[_system_message(p, model, system)] + messages, temperature=0, **kwargs, **extra)
            return resp, p, model, int((time.time() - t0) * 1000)
        except Exception as e:
            last = e
            kind = "permanent" if _is_permanent(e) else "transient (SDK retries exhausted)"
            log(model, 0, 0, int((time.time() - t0) * 1000), "error", f"{p.name} {kind}: {e}")
            continue  # fall back to the next provider
    raise LLMFailed(f"All providers failed: {last}")


def _usage(resp) -> tuple[int, int, int, float]:
    u = getattr(resp, "usage", None)
    if not u:
        return 0, 0, 0, 0.0
    details = getattr(u, "prompt_tokens_details", None)
    cached = (getattr(details, "cached_tokens", 0) if details else 0) or 0
    cost = getattr(u, "cost", None)
    if cost is None and getattr(u, "model_extra", None):
        cost = u.model_extra.get("cost")
    return (getattr(u, "prompt_tokens", 0) or 0, getattr(u, "completion_tokens", 0) or 0, cached, float(cost or 0))


# ------------------------------------------------------------------ prompts
_prompt_cache: dict[str, tuple[str, str]] = {}


def load_prompt(name: str) -> tuple[str, str]:
    """Returns (version_id, text). Prompt files: prompts/<name>.v<N>.md — highest version wins."""
    if name in _prompt_cache:
        return _prompt_cache[name]
    files = sorted(settings.prompts_dir.glob(f"{name}.v*.md"),
                   key=lambda p: int(re.search(r"\.v(\d+)\.md$", p.name).group(1)))
    if not files:
        raise FileNotFoundError(f"prompt {name} not found")
    p: Path = files[-1]
    _prompt_cache[name] = (p.stem, p.read_text(encoding="utf-8"))
    return _prompt_cache[name]


# ------------------------------------------------------------------ helpers
def _extract_json(text: str) -> Any:
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fence:
        text = fence.group(1).strip()
    start = min([i for i in (text.find("{"), text.find("[")) if i >= 0], default=-1)
    if start < 0:
        raise ValueError("no JSON object in response")
    end = max(text.rfind("}"), text.rfind("]"))
    return json.loads(text[start:end + 1])


def _log(run_id, step, model, version, h, tin, tout, ms, cached, status="ok", error="",
         cached_tokens=0, cost=0.0):
    try:
        db = SessionLocal()
        db.add(LLMCall(run_id=run_id, step=step, model=model, prompt_version=version, input_hash=h,
                       tokens_in=tin, tokens_out=tout, latency_ms=ms, cached=cached, status=status,
                       error=error[:2000], cached_tokens=cached_tokens, cost_usd=cost))
        db.commit()
        db.close()
    except Exception:
        pass


def call_json(
    step: str,
    prompt_name: str,
    user_content: str,
    schema: Type[T],
    tier: str = "strong",
    run_id: Optional[int] = None,
    extra_check: Optional[Callable[[T], Optional[str]]] = None,
    max_retries: int = 2,
    system_extra: str = "",
) -> T:
    """Call the model, parse JSON, validate with `schema` and optional `extra_check`
    (returns an error string to trigger a retry). Raises LLMFailed after retries.

    `system_extra` is static context (e.g. the topic list) appended to the system prompt so it is
    prompt-cached instead of resent as fresh input on every call."""
    version, prompt = load_prompt(prompt_name)
    system = prompt + (f"\n\n{system_extra}" if system_extra else "") + \
        "\n\nRespond with a single JSON object only. No prose, no code fences."
    model = model_for(tier)
    h = hashlib.sha256(f"{model}|{version}|{system}|{user_content}".encode()).hexdigest()
    cache_file = settings.cache_dir / f"{h}.json"

    if cache_file.exists():
        try:
            data = json.loads(cache_file.read_text(encoding="utf-8"))
            obj = schema.model_validate(data)
            if not extra_check or not extra_check(obj):
                _log(run_id, step, model, version, h, 0, 0, 0, True)
                return obj
        except Exception as e:
            _log(run_id, step, model, version, h, 0, 0, 0, True, "invalid", f"stale cache entry ignored: {e}")

    messages = [{"role": "user", "content": user_content}]
    last_err = ""
    for attempt in range(max_retries + 1):
        resp, p, used_model, ms = _complete(
            tier, system, messages,
            lambda m, ti, to, ms_, st, err: _log(run_id, step, m, version, h, ti, to, ms_, False, st, err),
            max_tokens=8000)
        content = resp.choices[0].message.content or ""
        tin, tout, ctok, cost = _usage(resp)
        truncated = resp.choices[0].finish_reason == "length"
        try:
            if truncated:
                raise ValueError("Output was cut off at the token limit. Return fewer, shorter items.")
            data = _extract_json(content)
            obj = schema.model_validate(data)
            if extra_check:
                problem = extra_check(obj)
                if problem:
                    raise ValueError(problem)
            cache_file.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            _log(run_id, step, used_model, version, h, tin, tout, ms, False, cached_tokens=ctok, cost=cost)
            return obj
        except (ValueError, ValidationError, json.JSONDecodeError) as e:
            last_err = str(e)[:1500]
            _log(run_id, step, used_model, version, h, tin, tout, ms, False, "invalid", last_err,
                 cached_tokens=ctok, cost=cost)
            # Feed back only the error and a short excerpt, not the whole bad reply (cheaper retries).
            excerpt = content[:1500] + ("…" if len(content) > 1500 else "")
            messages = [{"role": "user", "content": user_content},
                        {"role": "assistant", "content": excerpt},
                        {"role": "user", "content": f"Your output failed validation:\n{last_err}\n"
                                                    "Return the complete corrected JSON object only."}]
    raise LLMFailed(f"{step}: {last_err}")


def chat_with_tools(system: str, messages: list[dict], tools: list[dict], tier: str = "strong",
                    run_id: Optional[int] = None):
    """Agent turn (A1). Logged like every other call; not disk-cached (conversations are unique)."""
    version, _ = load_prompt("a1_agent")
    h = hashlib.sha256(json.dumps(messages, default=str)[-4000:].encode()).hexdigest()
    resp, p, model, ms = _complete(
        tier, system, messages,
        lambda m, ti, to, ms_, st, err: _log(run_id, "A1_agent", m, version, h, ti, to, ms_, False, st, err),
        tools=tools, max_tokens=3000)
    tin, tout, ctok, cost = _usage(resp)
    _log(run_id, "A1_agent", model, version, h, tin, tout, ms, False, cached_tokens=ctok, cost=cost)
    return resp
