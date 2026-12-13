from __future__ import annotations

import json
import logging
import os
import re
import time
from typing import Any

from google import genai
from google.genai import types
from openai import OpenAI

log = logging.getLogger("got.animation.agents")


class ProviderPool:
    """Long-lived clients; each task can fall back across Gemini, NVIDIA and Meta."""

    def __init__(self) -> None:
        self.keys = {
            "gemini": os.getenv("GEMINI_API_KEY", "").strip(),
            "nvidia": os.getenv("NVIDIA_API_KEY", "").strip(),
            "meta": (os.getenv("META_AI_API_KEY") or os.getenv("META_AI") or "").strip(),
        }
        self.gemini_model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
        # One coding model per attempt; provider fallback handles outages instead of
        # waiting through a long queue on several NVIDIA models.
        self.nvidia_models = [os.getenv("NVIDIA_CODING_MODEL", "moonshotai/kimi-k3.1-pro")]
        self.meta_model = os.getenv("META_AI_MODEL", "muse-spark-1.3")
        self.gemini = genai.Client(api_key=self.keys["gemini"]) if self.keys["gemini"] else None
        self.nvidia = OpenAI(
            api_key=self.keys["nvidia"],
            base_url="https://integrate.api.nvidia.com/v1",
            timeout=45,
            max_retries=0,
        ) if self.keys["nvidia"] else None
        self.meta = OpenAI(
            api_key=self.keys["meta"],
            base_url="https://api.meta.ai/v1",
            timeout=100,
            max_retries=0,
        ) if self.keys["meta"] else None
        self.order = ("gemini", "nvidia", "meta")
        log.info("AI providers available: %s", ", ".join(k for k, v in self.keys.items() if v) or "none")

    @staticmethod
    def _is_quota_error(exc: Exception) -> bool:
        msg = str(exc).lower()
        return any(x in msg for x in ("429", "resource_exhausted", "quota exceeded", "rate limit"))

    @staticmethod
    def _is_transient(exc: Exception) -> bool:
        msg = str(exc).lower()
        return any(x in msg for x in ("503", "502", "504", "overloaded", "temporarily unavailable",
                                      "timed out", "timeout", "connection reset", "server error"))

    def _gemini_call(self, prompt: str, temperature: float, max_tokens: int) -> str:
        if not self.gemini:
            raise RuntimeError("GEMINI_API_KEY missing")
        response = self.gemini.models.generate_content(
            model=self.gemini_model,
            contents=prompt,
            config=types.GenerateContentConfig(
                temperature=temperature,
                max_output_tokens=max_tokens,
            ),
        )
        result = (response.text or "").strip()
        if not result:
            raise RuntimeError("Gemini returned an empty response")
        return result

    def _openai_compatible_call(self, provider: str, prompt: str, temperature: float, max_tokens: int) -> str:
        client = self.nvidia if provider == "nvidia" else self.meta
        if not client:
            raise RuntimeError(f"{provider} API key missing")
        models = self.nvidia_models if provider == "nvidia" else [self.meta_model]
        last: Exception | None = None
        for model in models:
            try:
                response = client.chat.completions.create(
                    model=model,
                    messages=[{"role": "user", "content": prompt}],
                    temperature=temperature,
                    max_tokens=max_tokens,
                    **({"extra_body": {"chat_template_kwargs": {"enable_thinking": False}}}
                       if provider == "nvidia" else {}),
                )
                result = (response.choices[0].message.content or "").strip()
                if not result:
                    raise RuntimeError(f"{provider} {model} returned empty content")
                return result
            except Exception as exc:
                last = exc
                log.warning("%s model %s failed: %s", provider, model, exc)
                if self._is_quota_error(exc):
                    break
        raise RuntimeError(f"{provider} models unavailable: {last}") from last

    def _call_one(self, provider: str, prompt: str, temperature: float, max_tokens: int) -> str:
        attempts = 2
        for attempt in range(1, attempts + 1):
            try:
                if provider == "gemini":
                    return self._gemini_call(prompt, temperature, max_tokens)
                return self._openai_compatible_call(provider, prompt, temperature, max_tokens)
            except Exception as exc:
                # Quota limits are not fixed by waiting; switch providers immediately.
                if self._is_quota_error(exc) or not self._is_transient(exc) or attempt == attempts:
                    raise
                log.warning("%s transient failure (%s/%s); one fixed 10-second retry: %s",
                            provider, attempt, attempts, exc)
                time.sleep(10)
        raise RuntimeError(f"{provider} retry loop ended unexpectedly")

    def ask(
        self,
        task: str,
        prompt: str,
        preferred: str = "gemini",
        temperature: float = 0.25,
        max_tokens: int = 12000,
    ) -> tuple[str, str]:
        start = self.order.index(preferred) if preferred in self.order else 0
        chain = self.order[start:] + self.order[:start]
        failures: list[str] = []
        for provider in chain:
            if not self.keys[provider]:
                failures.append(f"{provider}: key missing")
                continue
            try:
                log.info("%s: requesting %s", task, provider)
                answer = self._call_one(provider, prompt, temperature, max_tokens)
                log.info("%s: generated by %s", task, provider)
                return answer, provider
            except Exception as exc:
                failures.append(f"{provider}: {exc}")
                log.warning("%s: %s failed; falling back: %s", task, provider, exc)
        raise RuntimeError(f"{task}: all AI providers failed. " + " | ".join(failures))


def parse_json(text: str) -> Any:
    raw = (text or "").strip()
    raw = re.sub(r"^\s*```(?:json)?\s*", "", raw, flags=re.I)
    raw = re.sub(r"\s*```\s*$", "", raw)
    start_candidates = [p for p in (raw.find("{"), raw.find("[")) if p >= 0]
    if not start_candidates:
        raise ValueError("AI response contains no JSON object or array")
    start = min(start_candidates)
    end = max(raw.rfind("}"), raw.rfind("]"))
    if end < start:
        raise ValueError("AI response contains incomplete JSON")
    return json.loads(raw[start:end + 1])
