from __future__ import annotations

import json
import logging
import os
import re
import time
from pathlib import Path
from typing import Any

from google import genai
from google.genai import types
from openai import OpenAI

log = logging.getLogger("got.animation.agents")


class ProviderPool:
    """Z.AI GLM scene coding plus mandatory Gemini visual/code review."""

    def __init__(self) -> None:
        self.keys = {
            "gemini": os.getenv("GEMINI_API_KEY", "").strip(),
            "zai": (
                os.getenv("Z_AI_API") or os.getenv("ZAI_API_KEY")
                or os.getenv("Z_AI_API_KEY") or os.getenv("ZAI_API", "")
            ).strip(),
        }
        self.gemini_model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
        self.zai_model = os.getenv("ZAI_MODEL", "glm-4.7-flash")
        self.gemini = genai.Client(api_key=self.keys["gemini"]) if self.keys["gemini"] else None
        self.zai = OpenAI(
            api_key=self.keys["zai"],
            base_url="https://api.z.ai/api/paas/v4",
            timeout=120,
            max_retries=0,
        ) if self.keys["zai"] else None
        self.order = ("zai", "gemini")
        configured = [name for name, value in self.keys.items() if value]
        log.info("AI providers configured: %s", ", ".join(configured) or "none")
        if self.zai:
            log.info("Scene code generator configured: Z.AI %s", self.zai_model)
        if self.gemini:
            log.info("Mandatory scene reviewer configured: Gemini %s", self.gemini_model)

    @staticmethod
    def _is_quota_error(exc: Exception) -> bool:
        msg = str(exc).lower()
        return any(x in msg for x in ("429", "resource_exhausted", "quota exceeded", "rate limit"))

    @staticmethod
    def _is_transient(exc: Exception) -> bool:
        msg = str(exc).lower()
        return any(x in msg for x in ("503", "502", "504", "overloaded", "temporarily unavailable", "timed out", "timeout", "connection reset", "server error"))

    def _gemini_call(self, prompt: str, temperature: float, max_tokens: int) -> str:
        if not self.gemini:
            raise RuntimeError("GEMINI_API_KEY missing")
        response = self.gemini.models.generate_content(
            model=self.gemini_model,
            contents=prompt,
            config=types.GenerateContentConfig(temperature=temperature, max_output_tokens=max_tokens),
        )
        result = (response.text or "").strip()
        if not result:
            raise RuntimeError("Gemini returned an empty response")
        return result

    def _zai_call(self, prompt: str, temperature: float, max_tokens: int) -> str:
        if not self.zai:
            raise RuntimeError("Z_AI_API missing; add the Z.AI API key to GitHub Actions secrets.")
        response = self.zai.chat.completions.create(
            model=self.zai_model,
            messages=[{"role": "user", "content": prompt}],
            temperature=temperature,
            max_tokens=max_tokens,
        )
        result = (response.choices[0].message.content or "").strip()
        if not result:
            raise RuntimeError("Z.AI " + self.zai_model + " returned empty content")
        return result

    def review_scene(self, prompt: str, image_paths: list[Path]) -> str:
        """Gemini reviews scene source and actual early/middle/late rendered frames."""
        if not self.gemini:
            raise RuntimeError("Gemini reviewer key missing; configure GEMINI_API_KEY.")
        content: list[Any] = [prompt]
        for image_path in image_paths:
            content.append(types.Part.from_bytes(data=image_path.read_bytes(), mime_type="image/jpeg"))
        response = self.gemini.models.generate_content(
            model=self.gemini_model,
            contents=content,
            config=types.GenerateContentConfig(temperature=0.1, max_output_tokens=3500, response_mime_type="application/json"),
        )
        result = (response.text or "").strip()
        if not result:
            raise RuntimeError("Gemini scene reviewer returned an empty response")
        return result

    def _call_one(self, provider: str, prompt: str, temperature: float, max_tokens: int) -> str:
        # Z.AI rate limits (HTTP 429) and transient network/server failures get
        # bounded exponential backoff. Hard quota/billing failures fail immediately.
        max_attempts = max(1, min(6, int(os.getenv("ZAI_MAX_ATTEMPTS", "4")))) if provider == "zai" else 2
        for attempt in range(1, max_attempts + 1):
            try:
                if provider == "gemini":
                    return self._gemini_call(prompt, temperature, max_tokens)
                if provider == "zai":
                    return self._zai_call(prompt, temperature, max_tokens)
                raise ValueError("Unknown provider: " + provider)
            except Exception as exc:
                message = str(exc).lower()
                hard_quota = any(term in message for term in ("quota exceeded", "insufficient balance", "billing", "payment required"))
                retryable = self._is_transient(exc) or (
                    self._is_quota_error(exc) and not hard_quota
                )
                if not retryable or attempt >= max_attempts:
                    log.error("%s request failed after %s/%s attempt(s): %s",
                              provider, attempt, max_attempts, exc)
                    raise
                delay = min(120, 15 * (2 ** (attempt - 1)))
                log.warning(
                    "%s temporary/rate-limit failure (%s/%s); retrying in %ss: %s",
                    provider, attempt, max_attempts, delay, exc,
                )
                time.sleep(delay)
        raise RuntimeError(provider + " retry loop ended unexpectedly")

    def ask_zai(self, task: str, prompt: str, temperature: float = 0.25, max_tokens: int = 12000) -> tuple[str, str]:
        """Use Z.AI exclusively for code generation; never silently switch coders."""
        log.info("%s: requesting Z.AI %s", task, self.zai_model)
        answer = self._call_one("zai", prompt, temperature, max_tokens)
        log.info("%s: generated by Z.AI %s", task, self.zai_model)
        return answer, "zai"

    def ask(self, task: str, prompt: str, preferred: str = "gemini", temperature: float = 0.25, max_tokens: int = 12000) -> tuple[str, str]:
        start = self.order.index(preferred) if preferred in self.order else 0
        chain = self.order[start:] + self.order[:start]
        failures: list[str] = []
        for provider in chain:
            if not self.keys[provider]:
                failures.append(provider + ": key missing")
                continue
            try:
                model = self.gemini_model if provider == "gemini" else self.zai_model
                log.info("%s: requesting %s (%s)", task, provider, model)
                answer = self._call_one(provider, prompt, temperature, max_tokens)
                log.info("%s: generated by %s", task, provider)
                return answer, provider
            except Exception as exc:
                failures.append(provider + ": " + str(exc))
                log.warning("%s: %s failed; trying fallback: %s", task, provider, exc)
        raise RuntimeError(task + ": all AI providers failed. " + " | ".join(failures))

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
