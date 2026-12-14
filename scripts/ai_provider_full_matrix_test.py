#!/usr/bin/env python3
"""Provider-scoped live smoke tests: Gemini, NVIDIA NIM, Groq, Z.ai, Exa. No publishing."""
import asyncio, base64, json, os, re, time, wave, struct
from pathlib import Path
import requests

OUT=Path("ai_full_matrix_output"); OUT.mkdir(exist_ok=True)
PROMPT="Reply with one short sentence: API test successful."
RESULTS=[]
TIMEOUT=40

def redact(s):
    s=str(s or "")
    for k in ("GEMINI_API_KEY","NVIDIA_API_KEY","GROQ_API_KEY","ZAI_API_KEY","EXA_API_KEY"):
        v=os.getenv(k,"").strip()
        if v: s=s.replace(v,"[REDACTED]")
    s=re.sub(r"(?i)(Bearer\\s+)\\S+",r"\\1[REDACTED]",s)
    s=re.sub(r"(?i)([?&](?:key|token)=)[^&\\s]+",r"\\1[REDACTED]",s)
    return s[:240]

def record(provider,model,status,detail="",latency=None):
    x={"provider":provider,"model":model,"status":status,"detail":redact(detail),
       "latency_seconds":latency}
    RESULTS.append(x); print("MATRIX_RESULT "+json.dumps(x,ensure_ascii=False),flush=True)

def call(provider,model,method,url,headers=None,json_body=None,data=None,files=None,timeout=TIMEOUT):
    t=time.monotonic()
    try:
        r=requests.request(method,url,headers=headers,json=json_body,data=data,files=files,timeout=timeout)
        dt=round(time.monotonic()-t,2)
        if not r.ok:
            record(provider,model,"FAIL",f"HTTP {r.status_code}: {r.text[:240]}",dt); return None
        return r,dt
    except Exception as e:
        record(provider,model,"FAIL",f"{type(e).__name__}: {e}",round(time.monotonic()-t,2)); return None

def chat_test(provider,key,endpoint,models,auth_header="Authorization",prefix="Bearer "):
    if not key:
        record(provider,"API key","SKIP","Secret not configured"); return
    headers={auth_header:prefix+key,"Content-Type":"application/json"}
    for model in models:
        result=call(provider,model,"POST",endpoint,headers=headers,json_body={
            "model":model,"messages":[{"role":"user","content":PROMPT}],
            "temperature":0,"max_tokens":40})
        if result:
            r,dt=result
            try:
                msg=r.json()["choices"][0]["message"]["content"]
                record(provider,model,"PASS" if str(msg).strip() else "FAIL",str(msg)[:120],dt)
            except Exception as e: record(provider,model,"FAIL",f"Unexpected response: {e}",dt)

def model_catalog(provider,key,url,headers):
    if not key: return set()
    result=call(provider,"model catalog","GET",url,headers=headers)
    if not result: return set()
    try:
        data=result[0].json()
        ids={str(x.get("id","")).replace("models/","") for x in data.get("data",[])}
        ids.update(str(x.get("name","")).replace("models/","") for x in data.get("models",[]))
        record(provider,"model catalog","PASS",f"{len(ids)} model IDs visible")
        (OUT/f"{provider.lower()}_model_catalog.json").write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf-8")
        return ids
    except Exception as e:
        record(provider,"model catalog","FAIL",f"Could not parse catalog: {e}"); return set()

def test_gemini():
    key=os.getenv("GEMINI_API_KEY","").strip()
    if not key: record("Gemini","API key","SKIP","GEMINI_API_KEY missing"); return
    ids=model_catalog("Gemini",key,"https://generativelanguage.googleapis.com/v1beta/models?key="+key,{})
    candidates=["gemini-3.8-flash","gemini-3.6-flash","gemini-3.5-flash-lite",
                "gemini-3.1-flash-lite","gemini-4-hydrogen","gemma-4-31b","gemma-4-26b-a4b"]
    for model in candidates:
        if ids and model not in ids:
            record("Gemini",model,"NOT_LISTED","Not returned by this API key's model catalog"); continue
        result=call("Gemini",model,"POST",
            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}",
            headers={"Content-Type":"application/json"},
            json_body={"contents":[{"parts":[{"text":PROMPT}]}],"generationConfig":{"maxOutputTokens":40,"temperature":0}})
        if result:
            r,dt=result
            try:
                txt=r.json()["candidates"][0]["content"]["parts"][0]["text"]
                record("Gemini",model,"PASS" if txt.strip() else "FAIL",txt[:120],dt)
            except Exception as e: record("Gemini",model,"FAIL",f"Unexpected response: {e}",dt)

def test_groq():
    key=os.getenv("GROQ_API_KEY","").strip()
    if not key: record("Groq","API key","SKIP","GROK_AI secret not configured"); return
    h={"Authorization":"Bearer "+key}
    ids=model_catalog("Groq",key,"https://api.groq.com/openai/v1/models",h)
    chat=["openai/gpt-oss-120b","openai/gpt-oss-20b","qwen/qwen3.8-27b"]
    for m in chat:
        if ids and m not in ids: record("Groq",m,"NOT_LISTED","Not in account's /models catalog"); continue
        chat_test("Groq",key,"https://api.groq.com/openai/v1/chat/completions",[m])
    # Generate a short Hindi speech sample and test both transcription models.
    try:
        import edge_tts
        audio=OUT/"hindi_stt_probe.mp3"
        asyncio.run(edge_tts.Communicate("नमस्ते, यह हिंदी आवाज़ की जाँच है।","hi-IN-MadhurNeural").save(str(audio)))
        for m in ["whisper-large-v3","whisper-large-v3-turbo"]:
            with audio.open("rb") as f:
                result=call("Groq",m,"POST","https://api.groq.com/openai/v1/audio/transcriptions",
                    headers={"Authorization":"Bearer "+key},
                    data={"model":m,"language":"hi","response_format":"json"},
                    files={"file":(audio.name,f,"audio/mpeg")},timeout=90)
            if result:
                r,dt=result; txt=r.json().get("text","")
                record("Groq STT",m,"PASS" if txt.strip() else "FAIL",txt[:150],dt)
    except Exception as e: record("Groq STT","Hindi audio probe","FAIL",str(e))

def test_zai():
    key=os.getenv("ZAI_API_KEY","").strip()
    chat_test("Z.ai",key,"https://api.z.ai/api/paas/v4/chat/completions",
              ["glm-4.7-flash","glm-4.5-flash","glm-4.6v-flash"])

def test_nvidia():
    key=os.getenv("NVIDIA_API_KEY","").strip()
    if not key: record("NVIDIA","API key","SKIP","NVIDIA_API_KEY missing"); return
    h={"Authorization":"Bearer "+key}
    ids=model_catalog("NVIDIA",key,"https://integrate.api.nvidia.com/v1/models",h)
    candidates=[
      "nvidia/nemotron-3-ultra-550b-a55b","moonshotai/kimi-k3.1-pro",
      "deepseek-ai/deepseek-v4.1-flash","nvidia/nemotron-3.5-super-vl-120b-a12b",
      "nvidia/nemotron-3.5-lightning-30b-a3b","nvidia/nemotron-3.5-bolt-e4b",
      "thinkingmachines/inkling-2-small"]
    for m in candidates:
        if ids and m not in ids:
            record("NVIDIA",m,"NOT_LISTED","Not returned by NVIDIA /v1/models"); continue
        chat_test("NVIDIA",key,"https://integrate.api.nvidia.com/v1/chat/completions",[m])
    # Audio/OCR model IDs are not chat-completion models. Record catalog visibility
    # separately rather than sending an invalid chat request to task-specific APIs.
    for m in ["nemotron-3.5-parse","nemotron-transcribe"]:
        if ids and m in ids: record("NVIDIA",m,"LISTED_TASK_MODEL","Catalog lists it; task-specific API contract needs separate request")
        else: record("NVIDIA",m,"NOT_LISTED","Not returned by NVIDIA /v1/models; not assumed to be a chat model")

def test_exa():
    key=os.getenv("EXA_API_KEY","").strip()
    if not key: record("Exa","Search API","SKIP","EXA_AI secret not configured"); return
    result=call("Exa","search","POST","https://api.exa.ai/search",
        headers={"x-api-key":key,"Content-Type":"application/json"},
        json_body={"query":"official latest AI model API documentation","type":"auto","numResults":2,
                   "contents":{"text":{"maxCharacters":300}}})
    if result:
        r,dt=result; rows=r.json().get("results",[])
        record("Exa","Search API","PASS" if rows else "FAIL",f"returned {len(rows)} search results",dt)

def main():
    test_gemini(); test_groq(); test_nvidia(); test_zai(); test_exa()
    (OUT/"results.json").write_text(json.dumps(RESULTS,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    counts={s:sum(x["status"]==s for x in RESULTS) for s in ["PASS","FAIL","SKIP","NOT_LISTED","LISTED_TASK_MODEL"]}
    lines=["## Provider-only full AI model matrix",""]+[f"- {k}: **{v}**" for k,v in counts.items()]
    lines += ["","| Provider | Model | Status | Latency | Detail |","|---|---|---:|---:|---|"]
    for x in RESULTS:
        lines.append("| {provider} | {model} | {status} | {latency} | {detail} |".format(
          provider=x["provider"],model=x["model"],status=x["status"],
          latency=(str(x["latency_seconds"])+"s" if x["latency_seconds"] is not None else "-"),
          detail=x["detail"].replace("|","/").replace("\n"," ")[:100]))
    with open(os.getenv("GITHUB_STEP_SUMMARY","/dev/null"),"a",encoding="utf-8") as f: f.write("\n".join(lines)+"\n")
    print("FULL_MATRIX_COMPLETE "+json.dumps(counts),flush=True)
    if counts["FAIL"]: raise SystemExit(1)

if __name__=="__main__": main()
