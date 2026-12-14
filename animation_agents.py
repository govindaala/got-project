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
    """Z.AI scene coding, Gemini visual advice, Groq text advice and NVIDIA final review."""

    def __init__(self) -> None:
        self.keys = {
            "gemini": os.getenv("GEMINI_API_KEY", "").strip(),
            "groq": os.getenv("GROQ_API_KEY", "").strip(),
            "nvidia": os.getenv("NVIDIA_API_KEY", "").strip(),
            "zai": (
                os.getenv("Z_AI_API") or os.getenv("ZAI_API_KEY")
                or os.getenv("Z_AI_API_KEY") or os.getenv("ZAI_API", "")
            ).strip(),
        }
        self.gemini_model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
        self.groq_model = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
        self.nvidia_model = os.getenv("NVIDIA_MODEL", "nvidia/nemotron-3.5-super-vl-120b-a12b")
        self.zai_model = os.getenv("ZAI_MODEL", "glm-4.7-flash")
        self.gemini = genai.Client(api_key=self.keys["gemini"]) if self.keys["gemini"] else None
        self.groq = OpenAI(
            api_key=self.keys["groq"],
            base_url="https://api.groq.com/openai/v1",
            timeout=120,
            max_retries=0,
        ) if self.keys["groq"] else None
        self.nvidia = OpenAI(
            api_key=self.keys["nvidia"],
            base_url="https://integrate.api.nvidia.com/v1",
            timeout=180,
            max_retries=0,
        ) if self.keys["nvidia"] else None
        self.zai = OpenAI(
            api_key=self.keys["zai"],
            base_url="https://api.z.ai/api/paas/v4",
            timeout=120,
            max_retries=0,
        ) if self.keys["zai"] else None
        self.order = ("zai", "groq", "gemini")
        configured = [name for name, value in self.keys.items() if value]
        log.info("AI providers configured: %s", ", ".join(configured) or "none")
        if self.zai:
            log.info("Scene code generator configured: Z.AI %s", self.zai_model)
        if self.gemini:
            log.info("Advisory scene reviewer configured: Gemini %s", self.gemini_model)
        if self.groq:
            log.info("Text-only advisory scene reviewer configured: Groq %s", self.groq_model)
        if self.nvidia:
            log.info("Final scene reviewer configured: NVIDIA %s", self.nvidia_model)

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

    def review_scene_groq(self, prompt: str) -> str:
        """Groq GPT-OSS provides a text-only, non-binding review of scene requirements and source."""
        if not self.groq:
            raise RuntimeError("GROQ_API_KEY missing")
        response = self.groq.chat.completions.create(
            model=self.groq_model,
            messages=[{
                "role": "user",
                "content": (
                    "You are an independent text-only technical reviewer. You cannot see rendered images. "
                    "Review the supplied scene brief, character bible, JavaScript source and other text "
                    "for requirement coverage, continuity risks, unsafe or undefined references, animation "
                    "logic, and likely runtime problems. Do not claim to have inspected images or executed "
                    "the code. Return one JSON object with decision (ADVISE or NO_ISSUES), critical_issues, "
                    "fixes, suggestions, and reason. This is advisory only; do not act as an approval gate.\\n\\n"
                    + prompt
                ),
            }],
            temperature=0.1,
            max_tokens=3500,
        )
        result = (response.choices[0].message.content or "").strip()
        if not result:
            raise RuntimeError("Groq " + self.groq_model + " returned empty content")
        return result

    def final_review_scene(self, prompt: str, image_paths: list[Path]) -> str:
        """NVIDIA makes the binding final decision from source and rendered frames."""
        if not self.nvidia:
            raise RuntimeError("NVIDIA_API_KEY missing; configure it in GitHub Actions environment YT_TOKEN_ID.")
        content: list[dict[str, Any]] = [{"type": "text", "text": prompt}]
        for image_path in image_paths:
            encoded = base64.b64encode(image_path.read_bytes()).decode("ascii")
            content.append({
                "type": "image_url",
                "image_url": {"url": "data:image/jpeg;base64," + encoded},
            })
        attempt = 0
        while True:
            attempt += 1
            try:
                response = self.nvidia.chat.completions.create(
                    model=self.nvidia_model,
                    messages=[{"role": "user", "content": content}],
                    temperature=0.1,
                    max_tokens=6000,
                    extra_body={"chat_template_kwargs": {"enable_thinking": False}},
                )
                result = (response.choices[0].message.content or "").strip()
                if not result:
                    raise RuntimeError("NVIDIA final reviewer returned empty content")
                return result
            except Exception as exc:
                message = str(exc).lower()
                hard_failure = any(term in message for term in (
                    "401", "403", "unauthorized", "invalid api key",
                    "insufficient balance", "billing", "payment required",
                    "model not found", "unknown model",
                ))
                retryable = any(term in message for term in (
                    "429", "rate limit", "503", "502", "504", "overloaded",
                    "temporarily unavailable", "timed out", "timeout",
                    "connection reset", "server error",
                ))
                if hard_failure or not retryable:
                    log.error("NVIDIA final review failed: %s", exc)
                    raise
                log.warning("NVIDIA final review temporary failure (%s); retrying in 5s: %s",
                            attempt, exc)
                time.sleep(5)

    def _call_one(self, provider: str, prompt: str, temperature: float, max_tokens: int) -> str:
        """Make one bounded provider attempt so overload can fail over immediately."""
        if provider == "gemini":
            return self._gemini_call(prompt, temperature, max_tokens)
        if provider == "zai":
            return self._zai_call(prompt, temperature, max_tokens)
        if provider == "groq":
            if not self.groq:
                raise RuntimeError("GROQ_API_KEY missing")
            response = self.groq.chat.completions.create(
                model=self.groq_model,
                messages=[{"role": "user", "content": prompt}],
                temperature=temperature,
                max_tokens=max_tokens,
            )
            result = (response.choices[0].message.content or "").strip()
            if not result:
                raise RuntimeError("Groq " + self.groq_model + " returned empty content")
            return result
        raise ValueError("Unknown provider: " + provider)

    def _ask_chain(self, task: str, prompt: str, chain: tuple[str, ...],
                   temperature: float, max_tokens: int) -> tuple[str, str]:
        failures: list[str] = []
        for provider in chain:
            if not self.keys.get(provider):
                failures.append(provider + ": key missing")
                continue
            model = {
                "zai": self.zai_model, "groq": self.groq_model,
                "gemini": self.gemini_model,
            }.get(provider, provider)
            try:
                log.info("%s: trying provider %s (%s)", task, provider, model)
                answer = self._call_one(provider, prompt, temperature, max_tokens)
                log.info("%s: request completed by %s (%s)", task, provider, model)
                return answer, provider
            except Exception as exc:
                failures.append(provider + ": " + str(exc))
                if self._is_quota_error(exc) or self._is_transient(exc):
                    log.warning("%s: %s is busy/rate-limited; routing this request to next provider: %s",
                                task, provider, exc)
                else:
                    log.warning("%s: %s failed; trying next compatible provider: %s",
                                task, provider, exc)
        raise RuntimeError(task + ": all compatible AI providers failed. " + " | ".join(failures))

    def ask_zai(self, task: str, prompt: str, temperature: float = 0.25, max_tokens: int = 12000) -> tuple[str, str]:
        """Prefer Z.AI, then route overloaded/failed generation requests to Groq and Gemini."""
        return self._ask_chain(task, prompt, ("zai", "groq", "gemini"), temperature, max_tokens)

    def ask(self, task: str, prompt: str, preferred: str = "gemini", temperature: float = 0.25, max_tokens: int = 12000) -> tuple[str, str]:
        chains = {
            "zai": ("zai", "groq", "gemini"),
            "groq": ("groq", "zai", "gemini"),
            "gemini": ("gemini", "groq", "zai"),
        }
        return self._ask_chain(task, prompt, chains.get(preferred, chains["gemini"]),
                               temperature, max_tokens)

def parse_json(text: str) -> Any:
    """Parse the first complete JSON value, allowing harmless surrounding prose."""
    raw = (text or "").strip()
    raw = re.sub(r"^\s*```(?:json)?\s*", "", raw, flags=re.I)
    raw = re.sub(r"\s*```\s*$", "", raw)
    start_candidates = [p for p in (raw.find("{"), raw.find("[")) if p >= 0]
    if not start_candidates:
        raise ValueError("AI response contains no JSON object or array")

    start = min(start_candidates)
    try:
        value, _end = json.JSONDecoder().raw_decode(raw[start:])
        return value
    except json.JSONDecodeError as exc:
        # Preserve the precise parser location for the story-generation repair prompt.
        raise json.JSONDecodeError(
            exc.msg, raw, start + exc.pos
        ) from exc
