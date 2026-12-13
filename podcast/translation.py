"""Reliable English-to-Hindi translation for live captions.

Gemini is the primary translator for natural, context-aware Hindi.  The local
Argos model is retained as an offline fallback so captions never depend on a
single external service.
"""
import os
import re
import threading
import time

import requests

_TRANSLATOR = None
_TRANSLATOR_LOCK = threading.Lock()


def _is_valid_hindi(value):
    value = str(value or "").strip()
    if not value or not re.search(r"[\\u0900-\\u097F]", value):
        return False
    devanagari = len(re.findall(r"[\\u0900-\\u097F]", value))
    letters = len(re.findall(r"[\\w\\u0900-\\u097F]", value))
    return letters > 0 and devanagari / letters >= 0.20


def _clean_translation(value):
    text = str(value or "").strip()
    text = re.sub(r"^\\s*(?:Hindi translation|Translation|अनुवाद)\\s*[:：-]\\s*", "", text, flags=re.I)
    text = text.strip().strip('"“”')
    if not _is_valid_hindi(text):
        raise ValueError("Translator returned empty or non-Hindi output.")
    return text


def _gemini_translation(source):
    """Translate one complete speaker turn using the configured Gemini text model."""
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not configured for live Hindi translation.")
    model = (os.getenv("GEMINI_TRANSLATION_MODEL") or
             os.getenv("GEMINI_MODEL") or "gemini-3.5-flash-lite").strip()
    prompt = (
        "Translate the complete English podcast speech below into fluent, natural, "
        "conversational Indian Hindi for on-screen captions. Write in Devanagari. "
        "Preserve the full meaning, facts, names, numbers, emphasis, and sentence order. "
        "Do not summarize, explain, add commentary, or omit anything. Use natural Hindi "
        "rather than word-for-word English syntax. Keep established proper nouns and "
        "unavoidable technical terms in their commonly recognized form. Do not add a "
        "heading, quotation marks, speaker label, or notes. Return only the Hindi translation.\n\n"
        "ENGLISH SPEECH:\n" + source
    )
    endpoint = "https://generativelanguage.googleapis.com/v1beta/models/" + model + ":generateContent"
    response = requests.post(
        endpoint + "?key=" + api_key,
        json={
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.2, "maxOutputTokens": 2200},
        },
        timeout=60,
    )
    response.raise_for_status()
    payload = response.json()
    parts = payload.get("candidates", [{}])[0].get("content", {}).get("parts", [])
    translated = "".join(str(part.get("text", "")) for part in parts if part.get("text"))
    return _clean_translation(translated)


def _load_translation_model():
    """Load an installed en->hi Argos package or download/install it once."""
    import argostranslate.package
    import argostranslate.translate

    def find_translation():
        languages = argostranslate.translate.get_installed_languages()
        source = next((item for item in languages if item.code == "en"), None)
        target = next((item for item in languages if item.code == "hi"), None)
        if source and target:
            try:
                return source.get_translation(target)
            except Exception:
                pass
        return None

    translator = find_translation()
    if translator:
        return translator

    argostranslate.package.update_package_index()
    packages = [
        package for package in argostranslate.package.get_available_packages()
        if package.from_code == "en" and package.to_code == "hi"
    ]
    if not packages:
        raise RuntimeError("Argos package index has no English-to-Hindi model.")
    package = packages[0]
    print(
        "ARGOS_HINDI_MODEL_INSTALL: package={} version={}".format(
            getattr(package, "package_name", "translate-en_hi"),
            getattr(package, "package_version", "unknown"),
        ),
        flush=True,
    )
    argostranslate.package.install_from_path(package.download())
    translator = find_translation()
    if not translator:
        raise RuntimeError("Argos English-to-Hindi model installed but could not be loaded.")
    print("ARGOS_HINDI_MODEL_READY: direction=en->hi; device=CPU", flush=True)
    return translator


def _argos_translation(source):
    global _TRANSLATOR
    with _TRANSLATOR_LOCK:
        if _TRANSLATOR is None:
            _TRANSLATOR = _load_translation_model()
        translator = _TRANSLATOR
    translated = _clean_translation(translator.translate(source))
    return translated


def translate_english_to_hindi(text):
    """Prefer high-quality Gemini Hindi; fall back to local Argos on provider failure."""
    source = str(text or "").strip()
    if not source:
        return ""

    # Bounded retries prevent a temporary translation API outage from stalling
    # the whole live show indefinitely. Argos remains an offline safety net.
    last_error = None
    for attempt in range(1, 3):
        try:
            translated = _gemini_translation(source)
            print(
                "GEMINI_HINDI_TRANSLATION_OK: input_chars={}; output_chars={}; attempt={}".format(
                    len(source), len(translated), attempt
                ),
                flush=True,
            )
            return translated
        except Exception as exc:
            last_error = exc
            print(
                "GEMINI_HINDI_TRANSLATION_RETRY: attempt={}; error={}".format(
                    attempt, type(exc).__name__
                ),
                flush=True,
            )
            if attempt < 2:
                time.sleep(2)

    print(
        "GEMINI_HINDI_TRANSLATION_FALLBACK: provider_error={}".format(
            type(last_error).__name__ if last_error else "unknown"
        ),
        flush=True,
    )
    try:
        translated = _argos_translation(source)
        print(
            "ARGOS_HINDI_TRANSLATION_OK: input_chars={}; output_chars={}; provider=fallback".format(
                len(source), len(translated)
            ),
            flush=True,
        )
        return translated
    except Exception as exc:
        raise RuntimeError(
            "Both Gemini and offline Argos Hindi translation failed: " + type(exc).__name__
        ) from exc
