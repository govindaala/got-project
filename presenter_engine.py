"""Audio-driven AI presenter adapter for Tencent MuseTalk 1.5.

Use only a synthetic presenter portrait or a real person's image/voice with
their informed permission. The output must be disclosed as AI-generated.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def render_talking_presenter(
    audio_path: str | Path,
    output_dir: str | Path,
    portrait_path: str | Path | None = None,
) -> Path:
    """Render a Hindi-speaking presenter with MuseTalk 1.5.

    MuseTalk accepts an image as video_path. Its upstream repository and
    checkpoints must be installed separately; no still-image fallback occurs.
    """
    root = Path(os.getenv("MUSETALK_DIR", "third_party/MuseTalk")).resolve()
    portrait_value = portrait_path or os.getenv("PRESENTER_IMAGE", "")
    if not portrait_value:
        raise RuntimeError("PRESENTER_IMAGE is required for a talking presenter.")
    portrait = Path(portrait_value).expanduser().resolve()
    audio = Path(audio_path).resolve()
    out = Path(output_dir).resolve()
    out.mkdir(parents=True, exist_ok=True)

    if not portrait.is_file():
        raise FileNotFoundError(f"Presenter portrait not found: {portrait}")
    if not audio.is_file():
        raise FileNotFoundError(f"Narration audio not found: {audio}")
    if not (root / "scripts" / "inference.py").is_file():
        raise RuntimeError(
            f"MuseTalk repository not found at {root}. Clone "
            "https://github.com/TMElyralab/MuseTalk and install its documented dependencies."
        )

    model = root / "models" / "musetalkV15" / "unet.pth"
    config = root / "models" / "musetalkV15" / "musetalk.json"
    if not model.is_file() or not config.is_file():
        raise RuntimeError(
            "MuseTalk 1.5 checkpoints are missing. Run the upstream download_weights.sh "
            "and verify all third-party model licenses."
        )

    task_config = out / "musetalk_task.yaml"
    task_config.write_text(
        "task_0:\n"
        f'  video_path: "{portrait.as_posix()}"\n'
        f'  audio_path: "{audio.as_posix()}"\n',
        encoding="utf-8",
    )
    result_dir = out / "musetalk_result"
    result_dir.mkdir(parents=True, exist_ok=True)
    command = [
        sys.executable, "-m", "scripts.inference",
        "--inference_config", str(task_config),
        "--result_dir", str(result_dir),
        "--unet_model_path", str(model),
        "--unet_config", str(config),
        "--version", "v15",
        "--ffmpeg_path", os.getenv("FFMPEG_PATH", "ffmpeg"),
    ]
    subprocess.run(command, cwd=root, check=True, timeout=7200)

    candidates = sorted(
        (p for p in result_dir.rglob("*.mp4") if p.is_file()),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    if not candidates or candidates[0].stat().st_size < 50_000:
        raise RuntimeError("MuseTalk finished without a valid talking-presenter MP4.")
    target = out / "talking_presenter.mp4"
    if candidates[0].resolve() != target.resolve():
        target.write_bytes(candidates[0].read_bytes())
    print(f"AI presenter ready: {target}")
    return target
