"""English-to-Hindi translation with Microsoft Azure AI Translator and local Argos fallback."""
import re
import threading
import time
import requests

_TRANSLATOR = None
_TRANSLATOR_LOCK = threading.Lock()


def _load_translation_model():
    """Load an installed en->hi package or download/install it once on this runner."""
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



def _microsoft_translate(source, attempts=3):
    """Use Azure AI Translator when configured; retry at a fixed ten-second interval."""
    key = __import__("os").getenv("MICROSOFT_TRANSLATOR_KEY", "").strip()
    region = __import__("os").getenv("MICROSOFT_TRANSLATOR_REGION", "").strip()
    if not key or not region:
        return None
    endpoint = __import__("os").getenv(
        "MICROSOFT_TRANSLATOR_ENDPOINT",
        "https://api.cognitive.microsofttranslator.com",
    ).rstrip("/")
    url = endpoint + "/translate?api-version=3.0&from=en&to=hi"
    headers = {
        "Ocp-Apim-Subscription-Key": key,
        "Ocp-Apim-Subscription-Region": region,
        "Content-Type": "application/json; charset=UTF-8",
    }
    for attempt in range(1, attempts + 1):
        try:
            response = requests.post(url, headers=headers, json=[{"text": source}], timeout=20)
            response.raise_for_status()
            data = response.json()
            translated = str(data[0]["translations"][0]["text"]).strip()
            if not translated or not re.search(r"[\u0900-\u097F]", translated):
                raise ValueError("Microsoft Translator returned empty or non-Devanagari Hindi.")
            print("MICROSOFT_TRANSLATOR_OK: input_chars={}; output_chars={}; attempt={}".format(
                len(source), len(translated), attempt
            ), flush=True)
            return translated
        except Exception as exc:
            print("MICROSOFT_TRANSLATOR_RETRY: attempt={}/{}; error={}; waiting=10s".format(
                attempt, attempts, type(exc).__name__
            ), flush=True)
            if attempt < attempts:
                time.sleep(10)
    print("MICROSOFT_TRANSLATOR_UNAVAILABLE: falling back to local Argos.", flush=True)
    return None

def translate_english_to_hindi(text, attempts=3):
    """Translate locally; retry at fixed 10-second intervals, then fail open."""
    global _TRANSLATOR
    source = str(text or "").strip()
    if not source:
        return ""

    microsoft = _microsoft_translate(source)
    if microsoft:
        return microsoft

    for attempt in range(1, attempts + 1):
        try:
            with _TRANSLATOR_LOCK:
                if _TRANSLATOR is None:
                    _TRANSLATOR = _load_translation_model()
                translator = _TRANSLATOR
            translated = str(translator.translate(source)).strip()
            if not translated or not re.search(r"[\u0900-\u097F]", translated):
                raise ValueError("Argos returned empty or non-Devanagari Hindi output.")
            print(
                "ARGOS_HINDI_TRANSLATION_OK: input_chars={}; output_chars={}; attempt={}".format(
                    len(source), len(translated), attempt
                ),
                flush=True,
            )
            return translated
        except Exception as exc:
            with _TRANSLATOR_LOCK:
                _TRANSLATOR = None
            print(
                "ARGOS_HINDI_TRANSLATION_RETRY: attempt={}/{}; error={}; waiting=10s (fixed interval)".format(
                    attempt, attempts, type(exc).__name__
                ),
                flush=True,
            )
            if attempt < attempts:
                time.sleep(10)
    print("ARGOS_HINDI_TRANSLATION_SKIPPED: exhausted bounded retries; continuing show.", flush=True)
    return ""
