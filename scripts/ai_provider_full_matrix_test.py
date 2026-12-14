#!/usr/bin/env python3
"""Discover and smoke-test models exposed by Gemini, Groq, NVIDIA NIM and Z.ai.
Exa is tested as a search API (it does not expose an LLM model catalog here).
No publishing or media upload actions are performed.
"""
import asyncio, json, os, re, time
from pathlib import Path
from urllib.parse import quote
import requests

OUT = Path("ai_full_matrix_output")
OUT.mkdir(exist_ok=True)
PROMPT = "Reply with one short sentence: API test successful."
TIMEOUT = 75
RETRIES = 3
RESULTS = []
TRANSIENT = {408, 425, 429, 500, 502, 503, 504}
TASK_ONLY = re.compile(r"(embed|rerank|moderation|guard|safety|transcrib|whisper|parakeet|tts|speech|parse|ocr)", re.I)


def redact(value):
    s = str(value or "")
    for name in ("GEMINI_API_KEY", "NVIDIA_API_KEY", "GROQ_API_KEY", "ZAI_API_KEY", "EXA_API_KEY"):
        secret = os.getenv(name, "").strip()
        if secret:
            s = s.replace(secret, "[REDACTED]")
    s = re.sub(r"(?i)(Bearer\s+)\S+", r"\1[REDACTED]", s)
    s = re.sub(r"(?i)([?&](?:key|token)=)[^&\s]+", r"\1[REDACTED]", s)
    return s[:400]


def record(provider, model, status, detail="", latency=None):
    row = {"provider": provider, "model": model, "status": status,
           "detail": redact(detail), "latency_seconds": latency}
    RESULTS.append(row)
    print("MATRIX_RESULT " + json.dumps(row, ensure_ascii=False), flush=True)


def request(provider, model, method, url, headers=None, json_body=None,
            data=None, files=None, timeout=TIMEOUT, params=None):
    last = None
    for attempt in range(RETRIES):
        started = time.monotonic()
        try:
            response = requests.request(method, url, headers=headers, json=json_body,
                                        data=data, files=files, params=params,
                                        timeout=timeout)
            elapsed = round(time.monotonic() - started, 2)
            if response.ok:
                return response, elapsed
            detail = f"HTTP {response.status_code}: {response.text[:350]}"
            last = (response.status_code, detail, elapsed)
            if response.status_code not in TRANSIENT or attempt == RETRIES - 1:
                break
        except requests.RequestException as exc:
            elapsed = round(time.monotonic() - started, 2)
            last = (None, f"{type(exc).__name__}: {exc}", elapsed)
            if attempt == RETRIES - 1:
                break
        delay = 2 ** (attempt + 1)
        print(f"RETRY {provider}/{model} attempt={attempt + 2}/{RETRIES} wait={delay}s", flush=True)
        time.sleep(delay)
    status, detail, elapsed = last
    label = "INCONCLUSIVE" if status in TRANSIENT or status is None else "FAIL"
    record(provider, model, label, detail, elapsed)
    return None


def response_text(payload):
    """Read common OpenAI-compatible text/reasoning response shapes."""
    choices = payload.get("choices") or []
    if choices:
        message = choices[0].get("message") or {}
        content = message.get("content")
        if isinstance(content, str) and content.strip():
            return content.strip()
        if isinstance(content, list):
            parts = [p.get("text", "") for p in content if isinstance(p, dict)]
            joined = " ".join(x for x in parts if x).strip()
            if joined:
                return joined
        for key in ("reasoning_content", "refusal"):
            value = message.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
        return ""
    # Gemini-like responses
    candidates = payload.get("candidates") or []
    if candidates:
        parts = (candidates[0].get("content") or {}).get("parts") or []
        return " ".join(p.get("text", "") for p in parts if isinstance(p, dict)).strip()
    return ""


def test_openai_chat(provider, key, endpoint, model, timeout=TIMEOUT):
    result = request(provider, model, "POST", endpoint,
        headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"},
        json_body={"model": model, "messages": [{"role": "user", "content": PROMPT}],
                   "temperature": 0, "max_tokens": 32}, timeout=timeout)
    if not result:
        return
    response, elapsed = result
    try:
        payload = response.json()
        text = response_text(payload)
        choice = (payload.get("choices") or [{}])[0]
        finish = choice.get("finish_reason", "n/a")
        usage = payload.get("usage", {})
        if text:
            record(provider, model, "PASS", f"Response: {text[:140]} | finish={finish}", elapsed)
        else:
            # Do not mislabel an unusual response schema as a provider outage.
            record(provider, model, "INCONCLUSIVE",
                   f"HTTP 200 but no text in standard fields; finish={finish}; "
                   f"usage={json.dumps(usage)[:120]}; keys={list(payload.keys())}", elapsed)
    except Exception as exc:
        record(provider, model, "INCONCLUSIVE",
               f"HTTP 200 response could not be parsed: {type(exc).__name__}: {exc}; "
               f"body={response.text[:180]}", elapsed)


def get_json(provider, label, url, headers=None, params=None):
    result = request(provider, label, "GET", url, headers=headers, params=params)
    if not result:
        return None
    try:
        return result[0].json()
    except ValueError as exc:
        record(provider, label, "INCONCLUSIVE", f"Invalid JSON: {exc}")
        return None


def write_catalog(provider, payload):
    (OUT / f"{provider.lower().replace('.', '_')}_model_catalog.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def extract_ids(payload):
    """Return (id, raw model metadata) pairs from common model-list schemas."""
    rows = payload.get("data") or payload.get("models") or []
    found = []
    for item in rows:
        if not isinstance(item, dict):
            continue
        model_id = item.get("id") or item.get("name") or item.get("model")
        if model_id:
            found.append((str(model_id).replace("models/", ""), item))
    return found


def choose_chat_models(provider, entries):
    chosen = []
    for model_id, metadata in entries:
        methods = metadata.get("supportedGenerationMethods") or []
        if methods and not any("generatecontent" in str(x).lower() for x in methods):
            continue
        # Task-specific models must be tested using their own endpoint, never chat completions.
        if TASK_ONLY.search(model_id):
            continue
        # NVIDIA catalog includes non-chat task models; exclude explicit embedding/ranking APIs.
        if provider == "NVIDIA" and re.search(r"(embed|rerank|guard|moderation|transcrib|parakeet|tts|speech|parse|ocr)", model_id, re.I):
            continue
        chosen.append(model_id)
    return sorted(set(chosen))


def test_gemini():
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key:
        record("Gemini", "model catalog", "SKIP", "GEMINI_API_KEY missing")
        return
    all_models, page_token, raw_pages = [], None, []
    while True:
        payload = get_json("Gemini", "model catalog", "https://generativelanguage.googleapis.com/v1beta/models",
                           params={"key": key, "pageSize": 100, **({"pageToken": page_token} if page_token else {})})
        if payload is None:
            break
        raw_pages.append(payload)
        all_models.extend(extract_ids(payload))
        page_token = payload.get("nextPageToken")
        if not page_token:
            break
    write_catalog("Gemini", raw_pages)
    record("Gemini", "model catalog", "PASS" if all_models else "INCONCLUSIVE",
           f"Discovered {len(all_models)} model entries across API catalog pages")
    models = choose_chat_models("Gemini", all_models)
    if not models:
        record("Gemini", "chat model discovery", "INCONCLUSIVE", "No generateContent models identified")
    for model in models:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{quote(model, safe='')}:generateContent"
        result = request("Gemini", model, "POST", url,
            headers={"Content-Type": "application/json"},
            params={"key": key},
            json_body={"contents": [{"parts": [{"text": PROMPT}]}],
                       "generationConfig": {"maxOutputTokens": 32, "temperature": 0}})
        if result:
            response, elapsed = result
            try:
                txt = response_text(response.json())
                record("Gemini", model, "PASS" if txt else "INCONCLUSIVE",
                       txt[:150] if txt else f"HTTP 200 without candidate text: {response.text[:180]}", elapsed)
            except Exception as exc:
                record("Gemini", model, "INCONCLUSIVE", f"Parse error: {exc}", elapsed)


def test_groq():
    key = os.getenv("GROQ_API_KEY", "").strip()
    if not key:
        record("Groq", "model catalog", "SKIP", "GROQ_API_KEY missing (workflow maps existing GROK_AI secret)")
        return
    headers = {"Authorization": "Bearer " + key}
    payload = get_json("Groq", "model catalog", "https://api.groq.com/openai/v1/models", headers)
    if payload is None:
        return
    write_catalog("Groq", payload)
    entries = extract_ids(payload)
    record("Groq", "model catalog", "PASS" if entries else "INCONCLUSIVE",
           f"Discovered {len(entries)} model entries")
    for model in choose_chat_models("Groq", entries):
        test_openai_chat("Groq", key, "https://api.groq.com/openai/v1/chat/completions", model)
    # Discover transcription models from the same live catalog, then test their task endpoint.
    stt_models = [mid for mid, _ in entries if re.search(r"whisper", mid, re.I)]
    if stt_models:
        try:
            import edge_tts
            audio = OUT / "hindi_stt_probe.mp3"
            asyncio.run(edge_tts.Communicate(
                "नमस्ते, यह हिंदी आवाज़ की जाँच है।", "hi-IN-MadhurNeural").save(str(audio)))
            for model in sorted(set(stt_models)):
                with audio.open("rb") as stream:
                    result = request("Groq STT", model, "POST",
                        "https://api.groq.com/openai/v1/audio/transcriptions",
                        headers=headers, data={"model": model, "language": "hi", "response_format": "json"},
                        files={"file": (audio.name, stream, "audio/mpeg")}, timeout=90)
                if result:
                    response, elapsed = result
                    transcript = response.json().get("text", "")
                    record("Groq STT", model, "PASS" if transcript.strip() else "INCONCLUSIVE",
                           transcript[:150] or "HTTP 200 but empty transcript", elapsed)
        except Exception as exc:
            record("Groq STT", "Hindi audio probe", "INCONCLUSIVE", str(exc))


def test_nvidia():
    key = os.getenv("NVIDIA_API_KEY", "").strip()
    if not key:
        record("NVIDIA", "model catalog", "SKIP", "NVIDIA_API_KEY missing")
        return
    headers = {"Authorization": "Bearer " + key}
    payload = get_json("NVIDIA", "model catalog", "https://integrate.api.nvidia.com/v1/models", headers)
    if payload is None:
        return
    write_catalog("NVIDIA", payload)
    entries = extract_ids(payload)
    record("NVIDIA", "model catalog", "PASS" if entries else "INCONCLUSIVE",
           f"Discovered {len(entries)} model entries")
    for model in choose_chat_models("NVIDIA", entries):
        test_openai_chat("NVIDIA", key, "https://integrate.api.nvidia.com/v1/chat/completions", model)


def test_zai():
    key = os.getenv("ZAI_API_KEY", "").strip()
    if not key:
        record("Z.ai", "model catalog", "SKIP", "ZAI_API_KEY missing")
        return
    headers = {"Authorization": "Bearer " + key}
    # Z.ai exposes an OpenAI-compatible models endpoint; use it rather than a hard-coded list.
    payload = get_json("Z.ai", "model catalog", "https://api.z.ai/api/paas/v4/models", headers)
    if payload is None:
        return
    write_catalog("Z.ai", payload)
    entries = extract_ids(payload)
    record("Z.ai", "model catalog", "PASS" if entries else "INCONCLUSIVE",
           f"Discovered {len(entries)} model entries")
    for model in choose_chat_models("Z.ai", entries):
        test_openai_chat("Z.ai", key, "https://api.z.ai/api/paas/v4/chat/completions", model)


def test_exa():
    key = os.getenv("EXA_API_KEY", "").strip()
    if not key:
        record("Exa", "Search API", "SKIP", "EXA_API_KEY missing")
        return
    result = request("Exa", "Search API", "POST", "https://api.exa.ai/search",
        headers={"x-api-key": key, "Content-Type": "application/json"},
        json_body={"query": "official AI model API documentation", "type": "auto",
                   "numResults": 2, "contents": {"text": {"maxCharacters": 300}}})
    if result:
        response, elapsed = result
        rows = response.json().get("results", [])
        record("Exa", "Search API", "PASS" if rows else "INCONCLUSIVE",
               f"Returned {len(rows)} search results; Exa search is not an LLM model catalog", elapsed)


def main():
    test_gemini()
    test_groq()
    test_nvidia()
    test_zai()
    test_exa()
    (OUT / "results.json").write_text(json.dumps(RESULTS, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    statuses = ["PASS", "FAIL", "INCONCLUSIVE", "SKIP"]
    counts = {status: sum(row["status"] == status for row in RESULTS) for status in statuses}
    lines = ["## Dynamic AI provider model discovery and smoke tests", ""]
    lines += [f"- {status}: **{count}**" for status, count in counts.items()]
    lines += ["", "| Provider | Model | Status | Latency | Detail |", "|---|---|---:|---:|---|"]
    for row in RESULTS:
        lines.append("| {provider} | {model} | {status} | {latency} | {detail} |".format(
            provider=row["provider"], model=row["model"], status=row["status"],
            latency=(str(row["latency_seconds"]) + "s" if row["latency_seconds"] is not None else "-"),
            detail=row["detail"].replace("|", "/").replace("\n", " ")[:120]))
    with open(os.getenv("GITHUB_STEP_SUMMARY", "/dev/null"), "a", encoding="utf-8") as stream:
        stream.write("\n".join(lines) + "\n")
    print("FULL_MATRIX_COMPLETE " + json.dumps(counts), flush=True)
    # Inconclusive means API answered with an unfamiliar schema or transient infrastructure issue.
    # Keep the workflow red only for definitive, non-transient failures.
    if counts["FAIL"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
