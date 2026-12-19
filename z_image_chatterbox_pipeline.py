#!/usr/bin/env python3
"""Separate Z-Image Turbo + optional Chatterbox science-reel production pipeline."""
from __future__ import annotations
import json, os, re
from pathlib import Path
from google import genai
from google.genai import types
import space_reel_chatterbox_pipeline as base

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "z_image_output"

def gemini_json(prompt: str) -> dict:
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key:
        raise RuntimeError("GEMINI_API_KEY is missing.")
    client = genai.Client(api_key=key)
    models = ["gemini-3.7-flash", "gemini-3.6-flash", "gemini-3.5-flash", "gemini-3.5-flash-lite"]
    last = None
    for cycle in range(1, 4):
        for model in models:
            for attempt in range(1, 3):
                try:
                    response = client.models.generate_content(
                        model=model, contents=prompt,
                        config=types.GenerateContentConfig(response_mime_type="application/json")
                    )
                    obj = json.loads((response.text or "").strip())
                    if not isinstance(obj, dict):
                        raise ValueError("Gemini response was not a JSON object.")
                    print("GEMINI_JSON_OK", model, "cycle", cycle, "attempt", attempt, flush=True)
                    return obj
                except Exception as exc:
                    last = exc
                    print("GEMINI_JSON_RETRY", model, cycle, attempt, type(exc).__name__, str(exc)[:180], flush=True)
    raise RuntimeError("Gemini failed to produce valid storyboard JSON.") from last

def create_package(topic: str = "", duration_seconds: int = 60, scene_count: int = 10,
                   enable_chatterbox: bool = False) -> Path:
    OUT.mkdir(parents=True, exist_ok=True)
    history = base.load_published_history()
    if topic.strip():
        research = base.exa_topic(history, selected_branch={"science_branch":"user topic","science_subbranch":topic.strip()})
        script = base.make_script(research, history)
        # Preserve user topic intent while allowing Gemini to make a precise title.
    else:
        research, script = base.discover_unique_script(history)
    prompt = f"""
आप एक अनुभवी सिनेमैटिक डॉक्यूमेंट्री निर्देशक, विजुअल स्टोरीबोर्ड आर्टिस्ट और AI image-prompt engineer हैं।
नीचे दी गई हिंदी narration को पढ़कर ठीक {scene_count} क्रमबद्ध दृश्यों का storyboard बनाएं।
कुल वीडियो अवधि लगभग {duration_seconds} सेकंड हो। हर दृश्य narration के उसी हिस्से को दिखाए जो उसमें दिया गया है।
हर image_prompt अंग्रेज़ी में विस्तृत, production-ready और Z-Image Turbo के लिए स्पष्ट हो। हल्के/सामान्य prompts न लिखें।
हर prompt में मुख्य subject, उसकी क्रिया, environment, foreground/midground/background, composition, camera angle,
lens/look, lighting, atmosphere, realistic material/texture, color grade और documentary-cinematic visual quality बताएं।
फोटो-रियलिस्टिक सिनेमैटिक still image; believable physics/anatomy; natural details; strong composition.
एक ही recurring व्यक्ति/स्थान हो तो उसकी appearance और कपड़ों की continuity हर दृश्य में बनाए रखें।
हर दृश्य अलग meaningful shot हो; एक ही तस्वीर के मामूली variations न बनाएं। हर image_prompt लगभग 80 से 120 अंग्रेज़ी शब्दों का हो और ठोस दृश्य विवरण दे। पूरे वीडियो के recurring characters, कपड़े, उम्र, चेहरे, props और color palette के लिए continuity_guide बनाएं; जहाँ पात्र दोबारा आएँ, उसी पहचान को दोहराएँ।
Image के भीतर कोई text, caption, logo, watermark, UI या अक्षर न बनवाएं।
भ्रामक दृश्य न बनाएं: वैज्ञानिक तथ्य या समाचार के लिए illustrative reconstruction हो तो prompt में editorial illustration/reconstruction का संकेत दें।
JSON schema:
{{"visual_style":"...","continuity_guide":"recurring character and visual continuity details","aspect_ratio":"9:16","total_duration_seconds":{duration_seconds},
"scenes":[{{"scene_no":1,"duration_seconds":6,"narration_segment":"...","image_prompt":"...","camera_motion":"slow push-in","transition":"crossfade"}}]}}
duration_seconds का कुल योग लगभग {duration_seconds} हो; सभी fields अनिवार्य हों; scene_count ठीक {scene_count} हो।
SCRIPT:
{json.dumps(script, ensure_ascii=False)}
RESEARCH:
{json.dumps(research, ensure_ascii=False)}
"""
    storyboard = gemini_json(prompt)
    scenes = storyboard.get("scenes")
    if not isinstance(scenes, list) or len(scenes) != scene_count:
        raise RuntimeError(f"Storyboard must contain exactly {scene_count} scenes.")
    for i, scene in enumerate(scenes, 1):
        if int(scene.get("scene_no", 0)) != i or not str(scene.get("image_prompt","")).strip() or not str(scene.get("narration_segment","")).strip():
            raise RuntimeError(f"Invalid storyboard scene {i}: missing prompt/narration or wrong numbering.")
    storyboard["visual_style"] = str(storyboard.get("visual_style") or "photorealistic cinematic documentary")
    storyboard["aspect_ratio"] = "9:16"
    storyboard["total_duration_seconds"] = duration_seconds
    package = {"script": script, "research": research, "storyboard": storyboard,
               "settings": {"enable_chatterbox": bool(enable_chatterbox), "duration_seconds": duration_seconds}}
    target = OUT / "production_input.json"
    target.write_text(json.dumps(package, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT / "storyboard.json").write_text(json.dumps(storyboard, ensure_ascii=False, indent=2), encoding="utf-8")
    print("STORYBOARD_READY scenes=", len(scenes), "duration=", duration_seconds, "voice=", enable_chatterbox, flush=True)
    return target

if __name__ == "__main__":
    import argparse
    ap=argparse.ArgumentParser()
    ap.add_argument("--topic",default="")
    ap.add_argument("--duration",type=int,default=60)
    ap.add_argument("--scenes",type=int,default=10)
    ap.add_argument("--chatterbox",action="store_true")
    args=ap.parse_args()
    create_package(args.topic,args.duration,args.scenes,args.chatterbox)
