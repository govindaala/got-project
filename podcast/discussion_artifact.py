#!/usr/bin/env python3
"""Generate a Hindi multi-provider discussion transcript and browser-ready speaker panels.

This stage is text-only: it must never create or publish a live broadcast.
"""
import json
import os
import re
from pathlib import Path

from worker import (
    available_ai_providers,
    choose_next_speaker,
    generate_question_plan,
    make_turn,
    research_bundle,
)

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "discussion_artifact"
TOPIC_FILE = ROOT / "podcast" / "topics" / "kisan-virodhi-nitiyan-fasal-bima-satellite-vs-field.md"


def read_brief():
    return TOPIC_FILE.read_text(encoding="utf-8")


def main():
    providers = available_ai_providers()
    if len(providers) < 4:
        raise RuntimeError(
            "Hindi roundtable needs at least 4 configured providers; found: "
            + ", ".join(providers)
        )

    topic = "किसान विरोधी नीतियां और फसल बीमा का सच: सैटेलाइट के आंकड़े बनाम खेत की हकीकत"
    brief = read_brief()
    OUT.mkdir(parents=True, exist_ok=True)

    print("TEXT_ONLY_MODE: no TTS, no video publishing, no Live APIs.")
    print("ROUND_TABLE_PROVIDERS: " + ", ".join(providers), flush=True)

    research = json.dumps(research_bundle(topic), ensure_ascii=False)
    full_context = "उपयोगकर्ता का विस्तृत केस ब्रीफ:\n" + brief + "\n\nवेब/प्राथमिक स्रोत शोध:\n" + research
    moderator = "GEMINI" if "GEMINI" in providers else providers[0]
    beats = generate_question_plan(topic, full_context, count=10, language="hi-IN")

    history = []
    records = []
    target_minutes = max(1, int(os.getenv("DISCUSSION_DURATION_MINUTES", "10")))
    target_seconds = target_minutes * 60
    estimated_seconds = 0.0
    max_turns = int(os.getenv("DISCUSSION_MAX_TURNS", "240"))
    turn_seconds_min = int(os.getenv("TURN_MIN_SECONDS", "15"))
    turn_seconds_max = int(os.getenv("TURN_MAX_SECONDS", "30"))
    print(f"DISCUSSION_TARGET: minutes={target_minutes}; turn_target={turn_seconds_min}-{turn_seconds_max}s; max_turns={max_turns}", flush=True)
    for index in range(max_turns):
        if estimated_seconds >= target_seconds:
            break
        preferred = providers[index % len(providers)]
        preferred_index = providers.index(preferred)
        candidates = [preferred] + providers[preferred_index + 1:] + providers[:preferred_index]
        speech = ""
        speaker = preferred
        last_error = None
        for candidate in candidates:
            try:
                speech = make_turn(
                    speaker=candidate,
                    topic=topic,
                    history=history[-2:],
                    research=full_context[:5000],
                    host_model=moderator,
                    host_instructions="आप संचालक/प्रतिभागी हैं। दस्तावेजों के आधार पर तीखे लेकिन निष्पक्ष सवाल उठाएं।",
                    guest_instructions="अपनी निर्धारित विशेषज्ञ भूमिका निभाएं। पिछले वक्ता की बात का जवाब दें, केवल नया कोण जोड़ें।",
                    research_instructions=(
                        "साझा केस फाइल में दिए RTI नंबर/उत्तर उपयोगकर्ता द्वारा बताए गए हैं। "
                        "उन्हें मूल दस्तावेज से स्वतंत्र सत्यापन न होने पर 'उपलब्ध कराए गए RTI सार के अनुसार' कहें। "
                        "कानूनी पैरा नंबरों की पुष्टि करें; जीत की संभावना या दोषसिद्धि का प्रतिशत न बताएं। "
                        "जिला/तहसील/गांव का नाम न लें; केवल मध्य प्रदेश कहें।"
                    ),
                    discussion_mode="debate",
                    host_ideology="किसान-केंद्रित आलोचनात्मक दृष्टिकोण; प्रशासन और नीति की जवाबदेही पर सवाल",
                    guest_ideology="सरकार/बीमा कंपनी के संभावित तर्क ईमानदारी से रखें; फिर रिकॉर्ड से जांचें",
                    language="hi-IN",
                    tone="debate",
                    main_questions=beats,
                )
                if speech:
                    speaker = candidate
                    break
            except Exception as exc:
                last_error = exc
                print(f"DISCUSSION_PROVIDER_FAILOVER: provider={candidate}; error={type(exc).__name__}", flush=True)
        if not speech:
            raise RuntimeError(f"All configured providers failed at turn {index + 1}: {last_error}")
        word_count = len(re.findall(r"\S+", speech))
        estimated_turn_seconds = max(turn_seconds_min, min(turn_seconds_max, word_count / 2.2))
        if estimated_seconds + estimated_turn_seconds > target_seconds and estimated_seconds > 0:
            print(f"DURATION_TARGET_REACHED: estimated_seconds={estimated_seconds:.1f}; next_turn_skipped", flush=True)
            break
        estimated_seconds += estimated_turn_seconds
        record = {
            "turn": index + 1,
            "word_count": word_count,
            "estimated_duration_seconds": round(estimated_turn_seconds, 2),
            "speaker": speaker,
            "speaker_label": {
                "GEMINI": "संचालक",
                "GROQ": "किसान की आवाज",
                "NVIDIA": "तकनीकी विश्लेषक",
                "OPENROUTER": "सरकार/बीमा पक्ष का विश्लेषक",
                "ZAI": "नीति और कानून विश्लेषक",
            }.get(speaker, speaker),
            "language": "hi-IN",
            "text": speech,
        }
        records.append(record)
        history.append({"speaker": speaker, "text": speech, "hindi_text": speech})
        print(f"DIALOGUE_TURN_READY: {index + 1}/{max_turns}; speaker={speaker}; chars={len(speech)}", flush=True)

    transcript = {
        "title": topic,
        "language": "hi-IN",
        "providers": providers,
        "moderator": moderator,
        "turn_count": len(records),
        "target_duration_minutes": target_minutes,
        "estimated_dialogue_duration_seconds": round(estimated_seconds, 2),
        "duration_is_estimate_until_tts": True,
        "speaker_rotation": "round_robin_all_configured_ai_providers",
        "editorial_lens": "left, farmer-centred, evidence-led and non-partisan",
        "turns": records,
        "research_note": "RTI dossier supplied by user; verify original documents before publication.",
    }
    (OUT / "discussion.json").write_text(
        json.dumps(transcript, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    md = ["# " + topic, "", "**भाषा:** हिंदी | **AI प्रतिभागी:** " + ", ".join(providers), ""]
    for item in records:
        md.extend([f"## {item['turn']}. {item['speaker_label']} ({item['speaker']})", "", item["text"], ""])
    (OUT / "discussion.md").write_text("\n".join(md), encoding="utf-8")

    # Reel candidates are suggestions only; final in/out points are calculated after F5 audio exists.
    reel_terms = ("क्लेम", "ग्राउंड", "सीसीई", "सैटेलाइट", "जवाबदेही", "बीमा")
    candidates = []
    for item in records:
        text = item["text"]
        score = sum(text.count(term) for term in reel_terms)
        if score:
            candidates.append({"turn": item["turn"], "speaker": item["speaker"], "score": score, "reason": "मुख्य दावा/तकनीकी विरोधाभास"})
    candidates.sort(key=lambda x: (-x["score"], x["turn"]))
    (OUT / "reel_candidates.json").write_text(
        json.dumps(candidates[:6], ensure_ascii=False, indent=2), encoding="utf-8"
    )

    print(f"DISCUSSION_JSON_READY: {OUT / 'discussion.json'}", flush=True)
    print(f"DISCUSSION_MARKDOWN_READY: {OUT / 'discussion.md'}", flush=True)
    print(f"REEL_CANDIDATES_READY: {min(6, len(candidates))}", flush=True)
    print(f"DISCUSSION_ESTIMATED_DURATION: {estimated_seconds:.1f}s; turns={len(records)}", flush=True)


if __name__ == "__main__":
    main()
