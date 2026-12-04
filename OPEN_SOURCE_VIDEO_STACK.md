# Open-source cinematic video stack

## Important: Sora is not open source

OpenAI Sora is a proprietary product/model, not a public source-code and weights
package that can be copied into this repository. We must not claim to embed Sora.
The project instead uses independently released open models and their own
licenses/checkpoints.

## Pipeline roles

| Stage | Project | Role |
|---|---|---|
| Script/story structure | MoneyPrinterTurbo, MoneyPrinter, ShortGPT | Reuse ideas/modules for script-to-video orchestration; keep our Hindi fact-checking and source gates |
| Main moving B-roll | CogVideoX 2B (current Kaggle T4 target) | Practical first backend for short generated shots |
| Higher-quality B-roll upgrade | Wan 2.2 TI2V-5B | Optional backend when VRAM and runtime support it; do not assume it fits a 16 GB T4 |
| Research / high-memory backend | Open-Sora | Optional high-memory experiments, not the T4 default |
| Presenter lip-sync | Tencent MuseTalk 1.5 | Audio-driven mouth movement on a portrait/video; separate stage from B-roll |
| Alternative lip-sync research | ByteDance LatentSync 1.5 | Evaluate separately; upstream README reports 8 GB minimum for 1.5 and 18 GB for 1.6 |
| Hindi voice | Piper | Local narration; no paid voice API |
| Captions | Faster-Whisper + SRT | Speech alignment and Hindi subtitles |
| Finishing | FFmpeg | Scene edit, colour, sound mix, transitions, 1080x1920 H.264 |

## Five repository integration policy

MoneyPrinterTurbo, ShortGPT, MoneyPrinter, Open-Sora and CogVideo are not five
interchangeable video models. The first three are workflow/application codebases;
Open-Sora and CogVideo provide video-generation model code/checkpoints. Reuse
modules only after license and dependency review. Do not copy whole repositories
or install every requirements file into one Python environment: conflicting
PyTorch/CUDA/dependency versions are likely. Keep each heavy model in an isolated
environment or container and exchange MP4/WAV/JSON artifacts.

## Current runtime plan

1. Kaggle kernel metadata selects the accelerator. The CLI push command must not
   pass undocumented accelerator flags; machine_shape belongs in kernel-metadata.json.
2. Verify torch.cuda.is_available(), device name, VRAM and a real CUDA tensor
   operation before loading a video model.
3. Run CogVideoX B-roll clips and write a manifest containing model, prompt,
   seed, GPU name and file hashes.
4. Create narration with Piper and align captions with Whisper.
5. Run MuseTalk 1.5 as a separate audio-driven presenter stage. Set
   MUSETALK_DIR and PRESENTER_IMAGE; install upstream checkpoints and
   dependencies separately. The image must be a synthetic fictional presenter
   or a real person whose permission has been obtained.
6. Composite the presenter with the generated B-roll, mix narration/music/SFX,
   render vertical 1080x1920 and run duration/audio/video validation.
7. Only publish after the MP4 passes validation and the preview is inspected.

## Licensing and disclosure

- Check the exact code and weight license for each model revision before
  monetized publication. Code license and checkpoint license can differ.
- MuseTalk's upstream README states the code is MIT and discusses commercial
  use of its trained weights, while also requiring compliance with licenses
  for its other model components and datasets.
- AI-generated presenter footage must be disclosed as synthetic. Never animate
  a real public figure or another identifiable person without permission.
- Generated B-roll is illustrative, not documentary evidence. Preserve source
  links and attribution for factual claims and any external assets.

## Not yet a completed feature

This file documents the intended modular stack. It does not mean that Wan,
Open-Sora or MuseTalk has already been installed, benchmarked, or successfully
run on the current Kaggle kernel. The first acceptance milestone must be five returned CogVideoX clips. The
presenter stage is only an adapter at this point: it must be installed on the
same GPU execution host, configured with a portrait, and validated before a
photorealistic talking-presenter upload can be claimed.
