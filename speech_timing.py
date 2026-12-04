"""Local speech alignment inspired by ShortGPT and MoneyPrinterTurbo.

Uses faster-whisper on the generated narration (no hosted transcription API).
If the model cannot load, the renderer falls back to its deterministic timing
heuristic so video creation remains possible.
"""
from __future__ import annotations

import re
from functools import lru_cache


def _tokens(text: str) -> list[str]:
    return re.findall(r"[\w]+", text, flags=re.UNICODE)


@lru_cache(maxsize=2)
def _load_model(model_size: str, device: str, compute_type: str):
    from faster_whisper import WhisperModel
    return WhisperModel(model_size, device=device, compute_type=compute_type)


def align_narration(audio_path: str, script: str, model_size: str = "base") -> dict:
    """Return sentence scene timings and compact word-timed subtitle cues."""
    from hardware import detect_device
    selected = detect_device()
    try:
        model = _load_model(model_size, "cuda", "float16") if selected == "cuda" else _load_model(model_size, "cpu", "int8")
    except Exception as exc:
        print(f"Whisper {selected} initialization failed; using CPU/int8: {exc}")
        model = _load_model(model_size, "cpu", "int8")
    segments, _info = model.transcribe(
        str(audio_path),
        language="hi",
        beam_size=3,
        word_timestamps=True,
        vad_filter=True,
        vad_parameters={"min_silence_duration_ms": 350},
        condition_on_previous_text=False,
    )

    words = []
    for segment in segments:
        for word in (segment.words or []):
            value = (word.word or "").strip()
            if value and word.start is not None and word.end is not None:
                words.append({
                    "text": value,
                    "start": float(word.start),
                    "end": float(word.end),
                })
    if not words:
        raise RuntimeError("Whisper did not return word timestamps")

    sentences = [
        part.strip()
        for part in re.split(r"(?<=[।!?])\s+", script.strip())
        if part.strip()
    ] or [script.strip()]

    counts = [max(1, len(_tokens(sentence))) for sentence in sentences]
    total = sum(counts)
    total_words = len(words)
    timings = []
    cursor = 0
    cumulative = 0
    for index, (sentence, count) in enumerate(zip(sentences, counts)):
        cumulative += count
        end_index = (
            total_words if index == len(sentences) - 1
            else max(cursor + 1, round(total_words * cumulative / total))
        )
        end_index = min(total_words, end_index)
        chunk = words[cursor:end_index]
        if not chunk:
            chunk = [words[min(cursor, total_words - 1)]]
        timings.append({
            "sentence": sentence,
            "start": chunk[0]["start"],
            "end": chunk[-1]["end"],
        })
        cursor = end_index

    # ShortGPT-style compact caption blocks: usually 3–5 words, with punctuation
    # allowed to close a cue early. The cue times come from Whisper word timestamps.
    captions = []
    group = []
    for word in words:
        group.append(word)
        punctuation = bool(re.search(r"[।.!?]$", word["text"]))
        if len(group) >= 5 or punctuation:
            captions.append({
                "start": group[0]["start"],
                "end": group[-1]["end"],
                "text": " ".join(item["text"] for item in group).strip(),
            })
            group = []
    if group:
        captions.append({
            "start": group[0]["start"],
            "end": group[-1]["end"],
            "text": " ".join(item["text"] for item in group).strip(),
        })

    return {"sentences": timings, "captions": captions}
