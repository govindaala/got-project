#!/usr/bin/env python3
"""Create provider-native Gemini/NVIDIA dialogue, then batch-translate it for Hindi production."""
import json
import os
import re
from pathlib import Path

from worker import available_ai_providers, generate_question_plan, make_turn, research_bundle, provider_model_candidates, PROVIDER_MODEL_FALLBACKS
from translation import translate_dialogue_to_hindi

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "discussion_artifact"
TOPIC_FILE = ROOT / "podcast" / "topics" / "kisan-virodhi-nitiyan-fasal-bima-satellite-vs-field.md"
ORDER = ["GEMINI", "NVIDIA"]
DISPLAY_TITLE = "किसान और फसल बीमा का सच: सैटेलाइट के आंकड़े बनाम खेत की हकीकत"
SOURCE_TOPIC = "Crop insurance reality: satellite estimates versus actual field conditions in Madhya Pradesh"


def main():
    configured = available_ai_providers()
    providers = [name for name in ORDER if name in configured]
    if providers != ORDER:
        raise RuntimeError(
            "Exactly GEMINI_API_KEY and NVIDIA_API_KEY are required for this two-speaker discussion. "
            "Detected: " + ", ".join(providers)
        )

    # Keep the two requested participants, but allow each provider's configured
    # model candidates to fail over. A single degraded model must not kill the episode.
    selected_models = {
        provider: provider_model_candidates(provider)[0]
        for provider in ORDER
        if provider_model_candidates(provider)
    }
    if len(selected_models) != 2:
        raise RuntimeError("Both Gemini and NVIDIA must have at least one model candidate.")
    brief = TOPIC_FILE.read_text(encoding="utf-8")
    OUT.mkdir(parents=True, exist_ok=True)
    print("ROUND_TABLE_PROVIDERS: GEMINI, NVIDIA", flush=True)
    print("DISCUSSION_LANGUAGE: provider-native language; Hindi translation is a downstream production step", flush=True)
    print("SPEAKER_ROTATION: GEMINI -> NVIDIA -> GEMINI -> NVIDIA", flush=True)

    # Skip the redundant model benchmark and cross-judge API calls. Runtime model fallback
    # handles temporary provider/model errors while generating the actual discussion.
    selected_models = {p: locked_models[p] for p in ORDER}
    if len(selected_models) != 2:
        raise RuntimeError("Both Gemini and NVIDIA must have at least one configured model candidate.")
    (OUT / "model_selection_report.json").write_text(json.dumps({
        "selected": selected_models,
        "selection": "provider model candidates with automatic per-provider fallback",
        "candidates": {p: provider_model_candidates(p) for p in ORDER},
        "benchmark": "skipped to avoid redundant API calls before discussion",
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    research_items = research_bundle(SOURCE_TOPIC)
    research = json.dumps(research_items, ensure_ascii=False)
    full_context = (
        "Farmer-centred editorial brief (the source document may be in Hindi):\n" + brief
        + "\n\nFresh web and primary-source research:\n" + research
    )
    beats = generate_question_plan(SOURCE_TOPIC, full_context, count=10, language="en-IN")

    target_minutes = max(1, int(os.getenv("DISCUSSION_DURATION_MINUTES", "5")))
    target_seconds = target_minutes * 60
    max_turns = int(os.getenv("DISCUSSION_MAX_TURNS", "120"))
    turn_min = int(os.getenv("TURN_MIN_SECONDS", "18"))
    turn_max = int(os.getenv("TURN_MAX_SECONDS", "32"))
    progress_path = OUT / "discussion_progress.json"
    records = []
    if progress_path.exists():
        try:
            saved = json.loads(progress_path.read_text(encoding="utf-8"))
            if saved.get("source_topic") == SOURCE_TOPIC and saved.get("target_duration_minutes") == target_minutes:
                records = saved.get("turns", [])
                print(f"DISCUSSION_RESUME: recovered_turns={len(records)}", flush=True)
            else:
                print("DISCUSSION_RESUME: ignoring checkpoint for a different topic/duration.", flush=True)
        except Exception as exc:
            print(f"DISCUSSION_RESUME: checkpoint unreadable; starting fresh: {type(exc).__name__}", flush=True)
    history = [{"speaker": item["speaker"], "text": item["text"]} for item in records]
    model_stats = {}
    for item in records:
        model_stats.setdefault(item["speaker"], {})
        model_stats[item["speaker"]][item["model"]] = model_stats[item["speaker"]].get(item["model"], 0) + 1
    elapsed = sum(float(item.get("estimated_duration_seconds", 0)) for item in records)
    print(f"DISCUSSION_TARGET: minutes={target_minutes}; turn={turn_min}-{turn_max}s; max_turns={max_turns}", flush=True)

    for index in range(len(records), max_turns):
        if elapsed >= target_seconds:
            break
        preferred = "GEMINI" if not history or history[-1]["speaker"] == "NVIDIA" else "NVIDIA"
        candidates = [preferred, ORDER[1] if preferred == ORDER[0] else ORDER[0]]
        speech, speaker, last_error = "", preferred, None
        for candidate in candidates:
            try:
                os.environ.pop("GOT_LAST_MODEL", None)
                speech = make_turn(
                    speaker=candidate, topic=SOURCE_TOPIC, history=history[-8:],
                    research=full_context[:12000], host_model="GEMINI",
                    host_instructions=(
                        "You are a farmer-centred moderator. Ask for evidence behind claims, move the discussion forward, "
                        "and fairly examine government and insurer perspectives."
                    ),
                    guest_instructions=(
                        "You are a technical co-analyst. Respond directly to the previous speaker and explain satellite "
                        "estimates, CCE, YES-TECH, insurance calculations and data limitations clearly."
                    ),
                    research_instructions=(
                        "Use Madhya Pradesh as general context; do not name a specific village or tehsil. "
                        "Do not present user-provided RTI summaries as officially verified without independent checking. "
                        "Separate facts, allegations and opinion; examine farmer interests, accountability and strong counterarguments."
                    ),
                    discussion_mode="debate",
                    host_ideology="farmer-centred, people-first critical perspective; never compromise factual accuracy",
                    guest_ideology="technical and administrative perspective; fairly consider valid policy and insurer arguments",
                    language="en-IN", tone="natural, thoughtful, conversational and radio-ready", main_questions=beats,
                )
                if speech:
                    speaker = candidate
                    break
            except Exception as exc:
                last_error = exc
                print(f"TURN_PROVIDER_FAILOVER: requested={preferred}; tried={candidate}; error={type(exc).__name__}", flush=True)
        if not speech:
            raise RuntimeError(f"Both Gemini and NVIDIA failed at turn {index + 1}: {last_error}")

        model = os.getenv("GOT_LAST_MODEL", selected_models.get(speaker, "unknown"))
        source_words = len(re.findall(r"\S+", speech))
        seconds = max(turn_min, min(turn_max, source_words / 2.15))
        if elapsed and elapsed + seconds > target_seconds:
            break
        elapsed += seconds
        label = "संचालक" if speaker == "GEMINI" else "तकनीकी सह-विश्लेषक"
        records.append({
            "turn": index + 1, "speaker": speaker, "speaker_label": label, "model": model,
            "source_language": "provider_native_auto", "source_word_count": source_words,
            "word_count": source_words,
            "estimated_duration_seconds": round(seconds, 2),
            "text": speech,
        })
        history.append({"speaker": speaker, "text": speech})
        progress_path.write_text(json.dumps({
            "source_topic": SOURCE_TOPIC,
            "target_duration_minutes": target_minutes,
            "turns": records,
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        model_stats.setdefault(speaker, {})
        model_stats[speaker][model] = model_stats[speaker].get(model, 0) + 1
        print(f"DIALOGUE_TURN_READY: {index + 1}/{max_turns}; speaker={speaker}; model={model}; source_words={source_words}", flush=True)

    if len(records) < 4:
        raise RuntimeError("Too few valid turns; refusing to package an incomplete discussion.")

    # Translate only after the complete source-language discussion is finished.
    hindi_translations = translate_dialogue_to_hindi(records, batch_size=10)
    for item, hindi_text in zip(records, hindi_translations):
        if not hindi_text or not re.search(r"[\u0900-\u097F]", hindi_text):
            raise RuntimeError(f"Hindi translation failed for turn {item['turn']}; refusing mismatched production assets.")
        item["hindi_text"] = hindi_text
        item["hindi_word_count"] = len(re.findall(r"\S+", hindi_text))
        item["word_count"] = item["hindi_word_count"]
        item["estimated_duration_seconds"] = round(max(turn_min, min(turn_max, item["hindi_word_count"] / 2.15)), 2)
    elapsed = sum(item["estimated_duration_seconds"] for item in records)

    transcript = {
        "title": DISPLAY_TITLE, "source_topic": SOURCE_TOPIC,
        "source_language": "provider_native_auto", "production_language": "hi-IN",
        "providers": providers, "moderator": "GEMINI", "turn_count": len(records),
        "target_duration_minutes": target_minutes,
        "estimated_dialogue_duration_seconds": round(elapsed, 2),
        "duration_is_estimate_until_tts": True,
        "speaker_rotation": "strict_gemini_nvidia_alternation_with_provider_failover",
        "model_usage": model_stats, "selected_models": selected_models,
        "editorial_lens": "left, farmer-centred, evidence-led and non-partisan",
        "turns": records,
        "research_note": "User-provided RTI summary; verify original documents before publication.",
    }
    (OUT / "discussion.json").write_text(json.dumps(transcript, ensure_ascii=False, indent=2), encoding="utf-8")

    md = [
        "# " + DISPLAY_TITLE, "", "**AI participants:** Gemini and NVIDIA", "",
        "**Source discussion language:** Native language chosen by each AI provider", "", "**Production language:** Hindi", "",
        "**Selected models:** " + json.dumps(selected_models, ensure_ascii=False), "",
        "**Model usage:** " + json.dumps(model_stats, ensure_ascii=False), "",
    ]
    for item in records:
        md.extend([
            f"## {item['turn']}. {item['speaker_label']} ({item['speaker']} · {item['model']})",
            "", "**Original discussion:**", item["text"], "",
            "**Hindi production translation:**", item["hindi_text"], "",
        ])
    (OUT / "discussion.md").write_text("\n".join(md), encoding="utf-8")

    reel_terms = ("क्लेम", "ग्राउंड", "सीसीई", "सैटेलाइट", "जवाबदेही", "बीमा", "किसान")
    candidates = []
    for item in records:
        score = sum(item["hindi_text"].count(term) for term in reel_terms)
        if score:
            candidates.append({"turn": item["turn"], "speaker": item["speaker"], "score": score, "reason": "मुख्य दावा/तकनीकी विरोधाभास"})
    candidates.sort(key=lambda x: (-x["score"], x["turn"]))
    (OUT / "reel_candidates.json").write_text(json.dumps(candidates[:6], ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT / "model_usage.json").write_text(json.dumps(model_stats, ensure_ascii=False, indent=2), encoding="utf-8")
    if progress_path.exists():
        progress_path.unlink()
    print(f"DISCUSSION_JSON_READY: turns={len(records)}; duration_estimate={elapsed:.1f}s", flush=True)


if __name__ == "__main__":
    main()
