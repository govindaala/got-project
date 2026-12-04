# Open-source video and image engine integration

## Integration status

The repository now contains a resource-aware registry and lazy Diffusers loader.
A registered backend is not proof that its weights are downloaded or that its
inference has passed on Kaggle. Heavy models are not installed together on the
GitHub CPU runner.

## Video engines

| Backend | Purpose | State |
|---|---|---|
| LTX-Video 0.9.8 2B distilled | Text-to-video | Enabled first-choice backend; requires an actual Kaggle smoke test |
| Wan 2.1 T2V 1.3B | Text-to-video | Enabled T4-class fallback; requires an actual Kaggle smoke test |
| CogVideoX-2B | Text-to-video | Enabled final fallback; prior inference ran, MP4 export validation failed |
| Wan 2.2 TI2V-5B | Text/image-to-video | Registered but disabled on T4; large checkpoint and high-memory target |
| HunyuanVideo 1.5 | Text-to-video | Registered; disabled pending isolated runtime and license verification |
| AnimateDiff + SD 1.5 | Image-to-video animation | Registered; disabled; needs a compatible base checkpoint and motion adapter |

The Kaggle generator tries LTX 0.9.8 distilled, then Wan 2.1 1.3B, then CogVideoX 2B, loading one model at a time. The manager selects only an enabled backend whose configured minimum VRAM fits the detected CUDA device. It does not silently run video diffusion on CPU. These are code-level integrations; only a GPU smoke test can certify each checkpoint/runtime combination.
Load one heavy video model at a time and release it before loading another.

## Image and conditioning engines

- SDXL-Turbo: existing local still-generation path in cinematic_visuals.py.
- ControlNet: optional SDXL Canny/edge conditioning when both a compatible local
  ControlNet checkpoint and a control image are configured.
- LoRA: optional Diffusers adapter loading; LoRA and base checkpoint families
  must match.

## Other stages

- Piper: Hindi narration.
- Faster-Whisper: transcription/alignment and captions.
- MuseTalk 1.5: optional synthetic presenter lip-sync, not B-roll generation.
- FFmpeg: CPU-first editing and final vertical 1080x1920 H.264 render; NVENC
  only when the runtime exposes it.
- GitHub Actions CPU: orchestration, script processing, TTS, subtitles, FFmpeg,
  tests, and artifact packaging.
- Kaggle GPU: diffusion inference. TPU is not treated as a CUDA GPU.

## Diagnostics

    from video_engine_manager import plan_video_engine, engine_status
    print(engine_status())
    print(plan_video_engine())

Set VIDEO_ENGINE to request an enabled engine. Disabled or under-memory models
are not loaded. The plan explains why no model was selected.

## Licensing

- Wan 2.2 code repository: Apache-2.0; verify selected checkpoint/model-card terms.
- LTX-Video v0.9.x code: Apache-2.0; weights have separate terms. LTX-2.x and
  LTX-2.5 use separate community-license terms.
- HunyuanVideo 1.5: Tencent community license, not Apache-2.0; verify territory
  and commercial-use terms before monetized publishing.
- AnimateDiff and ControlNet: inspect code, base checkpoint, and motion/control
  checkpoint terms independently.
- SDXL-Turbo and every LoRA: verify exact model-card terms before use.

## Validation

Unit tests validate registry, fallback selection, and VRAM gating. They do not
prove a model runs on Kaggle. Keep optional video backends disabled until each
has its own short smoke test that returns a valid MP4 and machine-readable report.
