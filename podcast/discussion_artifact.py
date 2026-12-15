#!/usr/bin/env python3
"""Create a two-speaker Gemini/NVIDIA Hindi farmer-insurance roundtable."""
import json
import os
import re
from pathlib import Path

from worker import (
    available_ai_providers,
    generate_question_plan,
    make_turn,
    research_bundle,
    provider_model_candidates,
    provider_text,
    parse_turn,
    spoken_turn_is_complete,
)

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "discussion_artifact"
TOPIC_FILE = ROOT / "podcast" / "topics" / "kisan-virodhi-nitiyan-fasal-bima-satellite-vs-field.md"
ORDER = ["GEMINI", "NVIDIA"]


def benchmark_and_select(provider, topic):
    """Compare configured provider models on the same Hindi prompt and retain the best valid response."""
    prompt = (
        "किसान फसल बीमा पर रेडियो चर्चा के लिए F5 TTS हेतु 40-50 शब्दों का एक प्रभावशाली लिखित संवाद, "
        "तथ्य-सावधान हिंदी वक्तव्य लिखें। इसमें खेत की वास्तविकता, आंकड़ों की सीमा और "
        "किसान की जवाबदेही का सवाल स्वाभाविक रूप से आए। केवल JSON लौटाएं: "
        '{"speech":"पूरा बोला जाने वाला वक्तव्य","search_query":""}.'
    )
    report, valid = [], []
    candidates = provider_model_candidates(provider)
    for position, model in enumerate(candidates, 1):
        try:
            raw = provider_text(provider, prompt, [], model=model)
            speech, _ = parse_turn(raw)
            if not spoken_turn_is_complete(speech):
                raise ValueError("incomplete Hindi speech")
            words = len(re.findall(r"\S+", speech))
            score = 100 - (2 * abs(words - 46))
            if any(term in speech for term in ("किसान", "बीमा", "खेत")):
                score += 5
            report.append({"model": model, "status": "valid", "words": words, "score": score, "speech": speech})
            valid.append((score, -position, model))
            print(f"MODEL_BENCHMARK_VALID: provider={provider}; model={model}; words={words}; score={score}", flush=True)
        except Exception as exc:
            report.append({"model": model, "status": "failed", "error": type(exc).__name__})
            print(f"MODEL_BENCHMARK_FAILED: provider={provider}; model={model}; error={type(exc).__name__}", flush=True)
    if not valid:
        raise RuntimeError(f"No model passed the Hindi response benchmark for {provider}.")
    selected = max(valid)[2]
    os.environ[provider + "_MODEL"] = selected
    print(f"MODEL_SELECTED: provider={provider}; model={selected}", flush=True)
    return selected, report


def main():
    configured = available_ai_providers()
    providers = [name for name in ORDER if name in configured]
    if providers != ORDER:
        raise RuntimeError(
            "Exactly GEMINI_API_KEY and NVIDIA_API_KEY are required for this two-speaker discussion. "
            "Detected: " + ", ".join(providers)
        )

    topic = "किसान और फसल बीमा का सच: सैटेलाइट के आंकड़े बनाम खेत की हकीकत"
    brief = TOPIC_FILE.read_text(encoding="utf-8")
    OUT.mkdir(parents=True, exist_ok=True)
    print("ROUND_TABLE_PROVIDERS: GEMINI, NVIDIA", flush=True)
    print("SPEAKER_ROTATION: GEMINI -> NVIDIA -> GEMINI -> NVIDIA", flush=True)

    model_selection = {}
    selected_models = {}
    for provider in ORDER:
        selected, report = benchmark_and_select(provider, topic)
        selected_models[provider] = selected
        model_selection[provider] = report
    judge_results = {}
    for provider in ORDER:
        judge_provider = "NVIDIA" if provider == "GEMINI" else "GEMINI"
        valid_candidates = [x for x in model_selection[provider] if x.get("status") == "valid"]
        if len(valid_candidates) < 2:
            judge_results[provider] = {"status": "skipped", "reason": "fewer than two valid model responses"}
            continue
        judge_prompt = (
            "आप हिंदी रेडियो चर्चा के संपादकीय गुणवत्ता-जज हैं। नीचे एक ही प्रश्न पर अलग मॉडलों के उत्तर हैं। "
            "सबसे स्वाभाविक, स्पष्ट, विषय-संगत, तथ्य-सावधान और सुनने में प्रभावशाली उत्तर चुनें। "
            "केवल लंबाई देखकर चयन न करें। किसी उत्तर में मनगढ़ंत तथ्य दिखें तो उसे कम अंक दें। "
            + 'JSON लौटाएं: {"best_model":"exact model id","reason":"short Hindi reason"}.\n'
            + json.dumps(valid_candidates, ensure_ascii=False)
        )
        try:
            raw = provider_text(judge_provider, judge_prompt, [], model=selected_models[judge_provider])
            cleaned = re.sub(r"^\s*" + re.escape(chr(96) * 3) + r"(?:json)?|\s*" + re.escape(chr(96) * 3) + r"\s*$", "", raw.strip(), flags=re.I).strip()
            try:
                verdict = json.loads(cleaned)
            except json.JSONDecodeError:
                match = re.search(r'"best_model"\s*:\s*"([^"]+)"', cleaned)
                verdict = {"best_model": match.group(1) if match else "", "reason": "parsed from model output"}
            choice = str(verdict.get("best_model", "")).strip()
            allowed = {x["model"] for x in valid_candidates}
            if choice in allowed:
                selected_models[provider] = choice
                os.environ[provider + "_MODEL"] = choice
                judge_results[provider] = {
                    "status": "cross_judged",
                    "judge": judge_provider,
                    "judge_model": selected_models[judge_provider],
                    "selected": choice,
                    "reason": str(verdict.get("reason", ""))[:500],
                }
            else:
                judge_results[provider] = {"status": "heuristic_fallback", "reason": "judge returned an unknown model id"}
        except Exception as exc:
            judge_results[provider] = {"status": "heuristic_fallback", "error": type(exc).__name__}
        print(f"MODEL_FINAL_SELECTION: provider={provider}; model={selected_models[provider]}; judge={judge_results[provider]['status']}", flush=True)

    (OUT / "model_selection_report.json").write_text(
        json.dumps({"selected": selected_models, "tests": model_selection, "cross_judges": judge_results}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    research_items = research_bundle(topic)
    research = json.dumps(research_items, ensure_ascii=False)
    full_context = (
        "किसान-केंद्रित संपादकीय ब्रीफ:\n" + brief
        + "\n\nताज़ा वेब/प्राथमिक स्रोत शोध:\n" + research
    )
    beats = generate_question_plan(topic, full_context, count=10, language="hi-IN")

    history, records, model_stats = [], [], {}
    target_minutes = max(1, int(os.getenv("DISCUSSION_DURATION_MINUTES", "5")))
    target_seconds = target_minutes * 60
    max_turns = int(os.getenv("DISCUSSION_MAX_TURNS", "120"))
    turn_min = int(os.getenv("TURN_MIN_SECONDS", "18"))
    turn_max = int(os.getenv("TURN_MAX_SECONDS", "32"))
    elapsed = 0.0
    print(
        f"DISCUSSION_TARGET: minutes={target_minutes}; turn={turn_min}-{turn_max}s; max_turns={max_turns}",
        flush=True,
    )

    for index in range(max_turns):
        if elapsed >= target_seconds:
            break
        preferred = "GEMINI" if not history or history[-1]["speaker"] == "NVIDIA" else "NVIDIA"
        # Keep the two-person exchange alive if one provider is temporarily unavailable.
        candidates = [preferred, ORDER[1] if preferred == ORDER[0] else ORDER[0]]
        speech, speaker, last_error = "", preferred, None
        for candidate in candidates:
            try:
                os.environ.pop("GOT_LAST_MODEL", None)
                speech = make_turn(
                    speaker=candidate,
                    topic=topic,
                    history=history[-8:],
                    research=full_context[:9000],
                    host_model="GEMINI",
                    host_instructions=(
                        "आप किसान-केंद्रित संचालक हैं। हर दावे का स्रोत पूछें, चर्चा को आगे बढ़ाएं "
                        "और सरकारी/बीमा पक्ष के तर्क को भी ईमानदारी से परखें।"
                    ),
                    guest_instructions=(
                        "आप तकनीकी सह-विश्लेषक हैं। पिछले वक्ता को सीधे जवाब दें; सैटेलाइट, "
                        "CCE, YES-TECH, बीमा गणना और डेटा की सीमाएं सरल भाषा में समझाएं।"
                    ),
                    research_instructions=(
                        "मध्य प्रदेश का सामान्य संदर्भ दें, किसी खास गांव/तहसील का नाम न लें। "
                        "उपयोगकर्ता के RTI सार को स्वतंत्र सत्यापन के बिना आधिकारिक रूप से प्रमाणित न बताएं। "
                        "तथ्य, आरोप और राय अलग रखें; किसान के हित, जवाबदेही और मजबूत प्रतितर्क दोनों जांचें।"
                    ),
                    discussion_mode="debate",
                    host_ideology="किसान-केंद्रित, वाम/जनपक्षीय आलोचनात्मक दृष्टिकोण; तथ्य से समझौता नहीं",
                    guest_ideology="तकनीकी और प्रशासनिक दृष्टिकोण; नीति/बीमा पक्ष के वैध तर्क भी रखें",
                    language="hi-IN",
                    tone="भावपूर्ण, संवादात्मक, गंभीर लेकिन सहज; रेडियो चर्चा जैसी स्वाभाविक लय",
                    main_questions=beats,
                )
                if speech:
                    speaker = candidate
                    break
            except Exception as exc:
                last_error = exc
                print(
                    f"TURN_PROVIDER_FAILOVER: requested={preferred}; tried={candidate}; "
                    f"error={type(exc).__name__}",
                    flush=True,
                )
        if not speech:
            raise RuntimeError(f"Both Gemini and NVIDIA failed at turn {index + 1}: {last_error}")

        model = os.getenv("GOT_LAST_MODEL", "unknown")
        words = len(re.findall(r"\S+", speech))
        seconds = max(turn_min, min(turn_max, words / 2.15))
        if elapsed and elapsed + seconds > target_seconds:
            break
        elapsed += seconds
        label = "संचालक" if speaker == "GEMINI" else "तकनीकी सह-विश्लेषक"
        records.append({
            "turn": index + 1,
            "speaker": speaker,
            "speaker_label": label,
            "model": model,
            "word_count": words,
            "estimated_duration_seconds": round(seconds, 2),
            "language": "hi-IN",
            "text": speech,
        })
        history.append({"speaker": speaker, "text": speech, "hindi_text": speech})
        model_stats.setdefault(speaker, {})
        model_stats[speaker][model] = model_stats[speaker].get(model, 0) + 1
        print(
            f"DIALOGUE_TURN_READY: {index + 1}/{max_turns}; speaker={speaker}; "
            f"model={model}; words={words}",
            flush=True,
        )

    if len(records) < 4:
        raise RuntimeError("Too few valid turns; refusing to package an incomplete discussion.")

    transcript = {
        "title": topic,
        "language": "hi-IN",
        "providers": providers,
        "moderator": "GEMINI",
        "turn_count": len(records),
        "target_duration_minutes": target_minutes,
        "estimated_dialogue_duration_seconds": round(elapsed, 2),
        "duration_is_estimate_until_tts": True,
        "speaker_rotation": "strict_gemini_nvidia_alternation_with_provider_failover",
        "model_usage": model_stats,
        "selected_models": selected_models,
        "model_selection": model_selection,
        "model_cross_judges": judge_results,
        "editorial_lens": "left, farmer-centred, evidence-led and non-partisan",
        "turns": records,
        "research_note": "User-provided RTI summary; verify original documents before publication.",
    }
    (OUT / "discussion.json").write_text(
        json.dumps(transcript, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    md = [
        "# " + topic, "",
        "**AI प्रतिभागी:** Gemini और NVIDIA", "",
        "**चुने गए मॉडल:** " + json.dumps(selected_models, ensure_ascii=False), "",
        "**मॉडल उपयोग:** " + json.dumps(model_stats, ensure_ascii=False), "",
    ]
    for item in records:
        md.extend([
            f"## {item['turn']}. {item['speaker_label']} ({item['speaker']} · {item['model']})",
            "", item["text"], "",
        ])
    (OUT / "discussion.md").write_text("\n".join(md), encoding="utf-8")

    reel_terms = ("क्लेम", "ग्राउंड", "सीसीई", "सैटेलाइट", "जवाबदेही", "बीमा", "किसान")
    candidates = []
    for item in records:
        score = sum(item["text"].count(term) for term in reel_terms)
        if score:
            candidates.append({
                "turn": item["turn"], "speaker": item["speaker"],
                "score": score, "reason": "मुख्य दावा/तकनीकी विरोधाभास",
            })
    candidates.sort(key=lambda x: (-x["score"], x["turn"]))
    (OUT / "reel_candidates.json").write_text(
        json.dumps(candidates[:6], ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (OUT / "model_usage.json").write_text(
        json.dumps(model_stats, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"DISCUSSION_JSON_READY: turns={len(records)}; duration_estimate={elapsed:.1f}s", flush=True)


if __name__ == "__main__":
    main()
