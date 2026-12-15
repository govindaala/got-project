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
            response = requests.post(url, headers=headers, json=[{"text": source}], timeout=8)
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


def translate_dialogue_to_hindi(records, batch_size=10):
    """Translate provider-native dialogue to Hindi in ordered batches with auto-detection."""
    import json
    import os

    if not records:
        return []
    output = []
    key = os.getenv("MICROSOFT_TRANSLATOR_KEY", "").strip()
    region = os.getenv("MICROSOFT_TRANSLATOR_REGION", "").strip()
    endpoint = os.getenv(
        "MICROSOFT_TRANSLATOR_ENDPOINT",
        "https://api.cognitive.microsofttranslator.com",
    ).rstrip("/")
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()

    for offset in range(0, len(records), max(1, batch_size)):
        batch = records[offset:offset + max(1, batch_size)]
        values = None

        # Omitting "from" asks Microsoft Translator to detect each input language.
        if key and region:
            try:
                response = requests.post(
                    endpoint + "/translate?api-version=3.0&to=hi",
                    headers={
                        "Ocp-Apim-Subscription-Key": key,
                        "Ocp-Apim-Subscription-Region": region,
                        "Content-Type": "application/json; charset=UTF-8",
                    },
                    json=[{"text": str(item["text"])} for item in batch],
                    timeout=60,
                )
                response.raise_for_status()
                rows = response.json()
                candidate = [str(row["translations"][0]["text"]).strip() for row in rows]
                if len(candidate) == len(batch) and all(
                    re.search(r"[\u0900-\u097F]", value) for value in candidate
                ):
                    values = candidate
                    print("MULTILINGUAL_TRANSLATOR_OK: provider=Microsoft; turns={}".format(len(batch)), flush=True)
            except Exception as exc:
                print("MULTILINGUAL_TRANSLATOR_FALLBACK: provider=Microsoft; error={}".format(type(exc).__name__), flush=True)

        # Gemini fallback handles mixed source languages in one request per batch.
        if values is None and gemini_key:
            inputs = [{"id": int(item["turn"]), "text": str(item["text"])} for item in batch]
            prompt = (
                "Detect the language of each input independently and translate every contribution "
                "into natural spoken Hindi for an Indian audience. Preserve meaning, names, figures, "
                "dates, uncertainty, allegations and counterarguments. Do not add facts or commentary. "
                "Return JSON only: {\"translations\":[{\"id\":1,\"text\":\"Hindi translation\"}]}. "
                "Return exactly one item for every input ID in the same order.\nINPUT:\n"
                + json.dumps(inputs, ensure_ascii=False)
            )
            for attempt in range(1, 4):
                try:
                    response = requests.post(
                        "https://generativelanguage.googleapis.com/v1beta/models/"
                        + os.getenv("GEMINI_TRANSLATION_MODEL", "gemini-2.5-flash")
                        + ":generateContent?key=" + gemini_key,
                        json={
                            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                            "generationConfig": {
                                "temperature": 0.1,
                                "responseMimeType": "application/json",
                                "maxOutputTokens": 8192,
                            },
                        },
                        timeout=120,
                    )
                    response.raise_for_status()
                    raw = response.json()["candidates"][0]["content"]["parts"][0]["text"]
                    parsed = json.loads(raw)
                    by_id = {
                        int(row["id"]): str(row["text"]).strip()
                        for row in parsed.get("translations", [])
                    }
                    candidate = [by_id.get(int(item["turn"]), "") for item in batch]
                    if len(candidate) == len(batch) and all(
                        re.search(r"[\u0900-\u097F]", value) for value in candidate
                    ):
                        values = candidate
                        print("MULTILINGUAL_TRANSLATOR_OK: provider=Gemini; turns={}; attempt={}".format(
                            len(batch), attempt
                        ), flush=True)
                        break
                    raise ValueError("Gemini returned missing IDs or non-Hindi translation.")
                except Exception as exc:
                    print("GEMINI_TRANSLATION_RETRY: attempt={}/3; error={}".format(
                        attempt, type(exc).__name__
                    ), flush=True)
                    if attempt < 3:
                        time.sleep(5 * attempt)

        # Argos is a final local fallback only when the source is clearly English.
        if values is None:
            ascii_source = all(
                sum(ord(char) < 128 for char in str(item["text"]))
                / max(1, len(str(item["text"]))) > 0.85
                for item in batch
            )
            if not ascii_source:
                raise RuntimeError(
                    "Hindi translation failed for mixed/non-English source batch beginning at turn {}."
                    .format(batch[0]["turn"])
                )
            values = [translate_english_to_hindi(item["text"]) for item in batch]
            if not all(value and re.search(r"[\u0900-\u097F]", value) for value in values):
                raise RuntimeError("English-to-Hindi fallback returned incomplete translations.")
            print("MULTILINGUAL_TRANSLATOR_OK: provider=Argos; turns={}".format(len(batch)), flush=True)

        output.extend(values)
    return output
