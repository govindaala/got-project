#!/usr/bin/env python3
"""Safe live API/model smoke tests for GOT. Never publishes or starts a broadcast."""
import asyncio
import base64
import json
import os
import re
import time
from pathlib import Path

import requests

OUT = Path("ai_test_output")
OUT.mkdir(exist_ok=True)
PROMPT = "Reply with exactly one short sentence confirming this API model is responding."
RESULTS = []

def safe_detail(value):
    message = str(value or "")
    for name in ("GEMINI_API_KEY", "NVIDIA_API_KEY", "GROQ_API_KEY", "ZAI_API_KEY",
                 "OPENROUTER_API_KEY", "META_API_KEY", "EXA_API_KEY",
                 "MICROSOFT_TRANSLATOR_KEY"):
        secret = os.getenv(name, "").strip()
        if secret:
            message = message.replace(secret, "[REDACTED]")
    message = re.sub(r"(?i)([?&](?:key|access_token|token)=)[^&\s]+", r"\1[REDACTED]", message)
    message = re.sub(r"(?i)(Bearer\s+)\S+", r"\1[REDACTED]", message)
    return message[:350]

def record(provider, model, status, detail="", latency=None):
    item = {"provider": provider, "model": model, "status": status,
            "detail": safe_detail(detail), "latency_seconds": latency}
    RESULTS.append(item)
    print("AI_TEST_RESULT " + json.dumps(item, ensure_ascii=False), flush=True)

def request_json(provider, model, method, url, *, headers=None, body=None, files=None, timeout=45):
    start = time.monotonic()
    try:
        response = requests.request(method, url, headers=headers, json=body, files=files, timeout=timeout)
        latency = round(time.monotonic() - start, 2)
        if not response.ok:
            detail = re.sub(r"(?i)(Bearer\s+)\S+", r"\1[REDACTED]", response.text[:350])
            record(provider, model, "FAIL", f"HTTP {response.status_code}: {detail}", latency)
            return None
        return response, latency
    except Exception as exc:
        record(provider, model, "FAIL", f"{type(exc).__name__}: {exc}", round(time.monotonic()-start, 2))
        return None

def test_gemini():
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key:
        record("Gemini", "-", "SKIP", "GEMINI_API_KEY not configured"); return
    for model in ["gemini-3.5-flash-lite", "gemini-3.8-flash"]:
        result = request_json("Gemini", model, "POST",
            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}",
            headers={"Content-Type":"application/json"},
            body={"contents":[{"parts":[{"text":PROMPT}]}],
                  "generationConfig":{"maxOutputTokens":80,"temperature":0.1}})
        if result:
            response, latency = result
            try:
                text = response.json()["candidates"][0]["content"]["parts"][0]["text"]
                record("Gemini", model, "PASS" if text.strip() else "FAIL", text[:180], latency)
            except Exception as exc: record("Gemini", model, "FAIL", f"Invalid response: {exc}", latency)

def test_openai_compatible(provider, key, endpoint, models):
    if not key:
        record(provider, "-", "SKIP", "API key not configured"); return
    for model in models:
        result = request_json(provider, model, "POST", endpoint,
            headers={"Authorization":"Bearer "+key,"Content-Type":"application/json"},
            body={"model":model,"messages":[{"role":"user","content":PROMPT}],
                  "temperature":0.1,"max_tokens":80})
        if result:
            response, latency = result
            try:
                text = response.json()["choices"][0]["message"]["content"]
                record(provider, model, "PASS" if str(text).strip() else "FAIL", str(text)[:180], latency)
            except Exception as exc: record(provider, model, "FAIL", f"Invalid response: {exc}", latency)

def test_meta():
    key = (os.getenv("META_API_KEY") or os.getenv("META_AI") or
           os.getenv("META_AI_API_KEY") or os.getenv("META_AI_KEY") or "").strip()
    model = os.getenv("META_AI_MODEL", "muse-ember-1.1")
    if not key:
        record("Meta Muse", model, "SKIP", "META_API_KEY/META_AI not configured"); return
    result = request_json("Meta Muse", model, "POST", "https://api.meta.ai/v1/responses",
        headers={"Authorization":"Bearer "+key,"Content-Type":"application/json"},
        body={"model":model,"input":PROMPT,"max_output_tokens":100,"store":False}, timeout=90)
    if result:
        response, latency = result
        data = response.json()
        text = data.get("output_text") or ""
        if not text:
            text = json.dumps(data)[:180]
        record("Meta Muse", model, "PASS" if text.strip() else "FAIL", text[:180], latency)

def test_exa():
    key = os.getenv("EXA_API_KEY", "").strip()
    if not key:
        record("Exa Search", "search", "SKIP", "EXA_API_KEY not configured"); return
    result = request_json("Exa Search", "search", "POST", "https://api.exa.ai/search",
        headers={"x-api-key":key,"Content-Type":"application/json"},
        body={"query":"latest official AI technology news","type":"auto","numResults":1,
              "contents":{"text":{"maxCharacters":500}}})
    if result:
        response, latency = result
        count = len(response.json().get("results",[]))
        record("Exa Search", "search", "PASS" if count else "FAIL", f"results={count}", latency)

def test_gemini_tts():
    key = os.getenv("GEMINI_API_KEY", "").strip()
    model = os.getenv("GEMINI_TTS_MODEL", "gemini-3.8-flash-lite-tts")
    if not key:
        record("Gemini TTS", model, "SKIP", "GEMINI_API_KEY not configured"); return
    body={"model":model,"input":[{"type":"user_input","content":[{"type":"text","text":"नमस्ते, यह आवाज़ की जाँच है।"}]}],
          "response_format":{"type":"audio"},"generation_config":{"speech_config":[{"voice":"Kore"}]}}
    result=request_json("Gemini TTS",model,"POST","https://generativelanguage.googleapis.com/v1beta/interactions",
        headers={"x-goog-api-key":key,"Content-Type":"application/json"},body=body,timeout=90)
    if result:
        response,latency=result
        data=response.json()
        audio=(data.get("output_audio") or {}).get("data")
        if not audio:
            for step in data.get("steps") or []:
                for part in step.get("content") or []:
                    if part.get("type")=="audio" and part.get("data"): audio=part["data"]
        try:
            wav=base64.b64decode(audio,validate=True) if audio else b""
            if wav.startswith(b"RIFF"): (OUT/"gemini_tts_sample.wav").write_bytes(wav)
            record("Gemini TTS",model,"PASS" if wav.startswith(b"RIFF") else "FAIL",
                   f"WAV bytes={len(wav)}",latency)
        except Exception as exc: record("Gemini TTS",model,"FAIL",str(exc),latency)

def test_nvidia_tts():
    key=os.getenv("NVIDIA_API_KEY","").strip()
    function_id=os.getenv("NVIDIA_TTS_FUNCTION_ID","877104f7-e885-42b9-8de8-f6e4c6303969")
    model="Magpie Multilingual"
    if not key:
        record("NVIDIA TTS",model,"SKIP","NVIDIA_API_KEY not configured"); return
    spoken="Namaste, yah awaaz ki jaanch hai."
    files={"text":(None,spoken),"language":(None,"hi-IN"),"voice":(None,"Magpie-Multilingual.HI-IN.Sofia"),
           "encoding":(None,"LINEAR_PCM"),"sample_rate_hz":(None,"22050")}
    result=request_json("NVIDIA TTS",model,"POST",
        f"https://{function_id}.invocation.api.nvcf.nvidia.com/v1/audio/synthesize",
        headers={"Authorization":"Bearer "+key},files=files,timeout=90)
    if result:
        response,latency=result
        valid=response.content.startswith(b"RIFF")
        if valid: (OUT/"nvidia_magpie_sample.wav").write_bytes(response.content)
        record("NVIDIA TTS",model,"PASS" if valid else "FAIL",f"WAV bytes={len(response.content)}",latency)

async def test_edge_tts():
    try:
        import edge_tts
        path=OUT/"edge_tts_sample.mp3"
        start=time.monotonic()
        await asyncio.wait_for(edge_tts.Communicate("नमस्ते, यह आवाज़ की जाँच है।","hi-IN-MadhurNeural").save(str(path)), timeout=25)
        size=path.stat().st_size
        record("Microsoft Edge TTS","hi-IN-MadhurNeural","PASS" if size>1000 else "FAIL",
               f"MP3 bytes={size}",round(time.monotonic()-start,2))
    except Exception as exc: record("Microsoft Edge TTS","hi-IN-MadhurNeural","FAIL",f"{type(exc).__name__}: {exc}")

def main():
    test_gemini()
    test_openai_compatible("NVIDIA",os.getenv("NVIDIA_API_KEY","").strip(),
        "https://integrate.api.nvidia.com/v1/chat/completions",[
            "nvidia/nemotron-3.5-lightning-30b-a3b",
            "nvidia/nemotron-3.5-super-vl-120b-a12b",
            "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning"])
    test_openai_compatible("Z.ai",os.getenv("ZAI_API_KEY","").strip(),
        "https://api.z.ai/api/paas/v4/chat/completions",
        ["glm-4.7-flash","glm-4.5-flash","glm-4.6v-flash"])
    test_openai_compatible("Groq",os.getenv("GROQ_API_KEY","").strip(),
        "https://api.groq.com/openai/v1/chat/completions",
        ["openai/gpt-oss-20b","openai/gpt-oss-120b"])
    test_openai_compatible("OpenRouter",os.getenv("OPENROUTER_API_KEY","").strip(),
        "https://openrouter.ai/api/v1/chat/completions",
        ["openrouter/free","nvidia/nemotron-3.5-lightning-30b-a3b:free",
         "google/gemma-4-31b-it:free"])
    test_meta()
    test_exa()
    test_gemini_tts()
    test_nvidia_tts()
    asyncio.run(test_edge_tts())
    (OUT/"results.json").write_text(json.dumps(RESULTS,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    passed=sum(x["status"]=="PASS" for x in RESULTS)
    failed=sum(x["status"]=="FAIL" for x in RESULTS)
    skipped=sum(x["status"]=="SKIP" for x in RESULTS)
    summary=["## GOT AI API & model matrix", "",f"- Passed: **{passed}**",f"- Failed: **{failed}**",f"- Skipped (no key): **{skipped}**","",
             "| Provider | Model / feature | Result | Latency | Detail |","|---|---|---:|---:|---|"]
    for x in RESULTS:
        summary.append("| {provider} | {model} | {status} | {latency} | {detail} |".format(
            provider=x["provider"],model=x["model"],status=x["status"],
            latency=(str(x["latency_seconds"])+"s" if x["latency_seconds"] is not None else "-"),
            detail=x["detail"].replace("|","/").replace("\n"," ")[:100]))
    with open(os.getenv("GITHUB_STEP_SUMMARY","/dev/null"),"a",encoding="utf-8") as f: f.write("\n".join(summary)+"\n")
    print(f"AI_MATRIX_COMPLETE: pass={passed}; fail={failed}; skipped={skipped}",flush=True)
    if failed: raise SystemExit(1)

if __name__=="__main__": main()
