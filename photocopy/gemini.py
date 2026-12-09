"""Google Gemini designer, for the cross-model comparison on the free tier.

Only designers and behavior agents can be Gemini. The judge stays the one fixed Claude model,
so every model's specs are scored by the same judge.

Free-tier quotas are small and differ by model and project (check
https://aistudio.google.com/rate-limit). This client paces requests to GEMINI_RPM and, when the
daily quota runs out, stops cleanly: re-run the same command the next day and it resumes.
"""

from __future__ import annotations

import asyncio
import time

from google import genai
from pydantic import BaseModel, ValidationError

from .llm import CallResult, CostTracker

# Effort names map onto Gemini's thinking levels.
THINKING = {"low": "low", "medium": "medium", "high": "high", "xhigh": "xhigh", "max": "xhigh"}


class QuotaExhausted(Exception):
    pass


def status_of(e: Exception) -> int | None:
    code = getattr(e, "status_code", None) or getattr(e, "code", None)
    return code if isinstance(code, int) else None


def is_gemini(model: str) -> bool:
    return model.startswith(("gemini", "gemma"))


class GeminiLLM:
    def __init__(self, rpm: float, concurrency: int = 2):
        self.client = genai.Client()  # reads GEMINI_API_KEY (or GOOGLE_API_KEY)
        self.sem = asyncio.Semaphore(concurrency)
        self.interval = 60.0 / rpm
        self.pace_lock = asyncio.Lock()
        self.next_slot = 0.0
        self.cost = CostTracker()
        self.exhausted = False

    async def _pace(self) -> None:
        async with self.pace_lock:
            wait = self.next_slot - time.monotonic()
            if wait > 0:
                await asyncio.sleep(wait)
            self.next_slot = time.monotonic() + self.interval

    async def call(self, *, model: str, system: str, user: str, schema: type[BaseModel],
                   effort: str, max_tokens: int = 8000) -> CallResult:
        async with self.sem:
            for attempt in range(4):
                if self.exhausted:
                    raise QuotaExhausted("Gemini free-tier quota used up; re-run tomorrow to resume")
                await self._pace()
                try:
                    # Hard timeout: the client library can hang on quota errors.
                    it = await asyncio.wait_for(self.client.aio.interactions.create(
                        model=model,
                        input=user,
                        system_instruction=system,
                        response_format={"type": "text", "mime_type": "application/json",
                                         "schema": schema.model_json_schema()},
                        generation_config={"thinking_level": THINKING.get(effort, "low"),
                                           "max_output_tokens": max_tokens},
                        store=False,
                    ), timeout=180)
                    break
                except asyncio.TimeoutError:
                    if attempt == 3:
                        raise
                    continue
                except Exception as e:
                    # The Interactions API raises its own error classes (with .status_code);
                    # older google-genai calls raise errors.APIError (with .code).
                    if status_of(e) != 429:
                        raise
                    if "PerDay" in str(e):  # daily free-tier quota: no point retrying today
                        self.exhausted = True
                        raise QuotaExhausted(str(e)) from e
                    # Per-minute limit: wait and retry. Still refused after a few minutes of
                    # waiting means the daily quota is gone.
                    if attempt == 3:
                        self.exhausted = True
                        raise QuotaExhausted(str(e)) from e
                    await asyncio.sleep(30 * (attempt + 1))

        u = it.usage
        inp = (u.total_input_tokens or 0) if u else 0
        out = ((u.total_output_tokens or 0) + (u.total_thought_tokens or 0)) if u else 0
        self.cost.add(model, inp, out)
        parsed = None
        if it.status == "completed" and it.output_text:
            try:
                parsed = schema.model_validate_json(it.output_text)
            except ValidationError:
                return CallResult(None, "invalid_json", model, inp, out, it.id)
        stop = "end_turn" if parsed is not None else str(it.status)
        return CallResult(parsed, stop, model, inp, out, it.id)


async def list_models() -> list[str]:
    client = genai.Client()
    names = []
    async for m in await client.aio.models.list():
        actions = getattr(m, "supported_actions", None) or []
        if not actions or "generateContent" in actions:
            names.append(m.name.removeprefix("models/"))
    return sorted(names)
