from __future__ import annotations

import base64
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
    """Gemini/NVIDIA scene generation plus mandatory Meta Muse visual review."""

    def __init__(self) -> None:
        self.keys = {
            "gemini": os.getenv("GEMINI_API_KEY", "").strip(),
            "nvidia": os.getenv("NVIDIA_API_KEY", "").strip(),
            "meta": (
                os.getenv("META_AI_API_KEY") or os.getenv("META_AI")
                or os.getenv("META_AI_KEY") or os.getenv("MODEL_API_KEY", "")
            ).strip(),
        }
        self.gemini_model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
        self.meta_model = os.getenv("META_AI_MODEL", "muse-ember-1.1")
        self.nvidia_models = [
            os.getenv("NVIDIA_CODING_MODEL", "nvidia/nemotron-3.5-bolt-e4b")
        ]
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
            timeout=120,
            max_retries=1,
        ) if self.keys["meta"] else None
        self.order = ("gemini", "nvidia")
        log.info("AI providers available: %s", ", ".join(k for k, v in self.keys.items() if v) or "none")
        if self.meta:
            log.info("Mandatory visual reviewer configured: Meta %s", self.meta_model)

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

    def _nvidia_call(self, prompt: str, temperature: float, max_tokens: int) -> str:
        if not self.nvidia:
            raise RuntimeError("NVIDIA_API_KEY missing")
        last: Exception | None = None
        for model in self.nvidia_models:
            try:
                response = self.nvidia.chat.completions.create(
                    model=model,
                    messages=[{"role": "user", "content": prompt}],
                    temperature=temperature,
                    max_tokens=max_tokens,
                    extra_body={"chat_template_kwargs": {"enable_thinking": False}},
                )
                result = (response.choices[0].message.content or "").strip()
                if not result:
                    raise RuntimeError(f"NVIDIA {model} returned empty content")
                return result
            except Exception as exc:
                last = exc
                log.warning("NVIDIA model %s failed: %s", model, exc)
                if self._is_quota_error(exc):
                    break
        raise RuntimeError(f"NVIDIA models unavailable: {last}") from last

    def review_scene(self, prompt: str, image_paths: list[Path]) -> str:
        """Review rendered scene frames with Meta Muse Ember 1.1 vision."""
        if not self.meta:
            raise RuntimeError("Meta visual reviewer key missing; configure GitHub secret META_AI.")
        content: list[dict[str, Any]] = [{"type": "input_text", "text": prompt}]
        for image_path in image_paths:
            encoded = base64.b64encode(image_path.read_bytes()).decode("ascii")
            content.append({
                "type": "input_image",
                "image_url": f"data:image/jpeg;base64,{encoded}",
                "detail": "high",
            })
        response = self.meta.responses.create(
            model=self.meta_model,
            reasoning={"effort": "high"},
            max_output_tokens=3500,
            store=False,
            input=[{"role": "user", "content": content}],
        )
        result = (response.output_text or "").strip()
        if not result:
            raise RuntimeError("Meta Muse reviewer returned an empty response")
        return result

    def _call_one(self, provider: str, prompt: str, temperature: float, max_tokens: int) -> str:
        attempts = 2
        for attempt in range(1, attempts + 1):
            try:
                if provider == "gemini":
                    return self._gemini_call(prompt, temperature, max_tokens)
                if provider == "nvidia":
                    return self._nvidia_call(prompt, temperature, max_tokens)
                raise ValueError(f"Unknown provider: {provider}")
            except Exception as exc:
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
                log.info("%s: requesting %s (%s)", task, provider,
                         self.gemini_model if provider == "gemini" else self.nvidia_models[0])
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
