# GOT Z-Image Turbo + optional Chatterbox production

This is an isolated production copy, including a separate copy of the existing science-reel research/script engine in `z_image_base_pipeline.py`. It does not replace or edit the existing Space Reel, IndicF5, or Chatterbox workflows.

## Workflow
Run **GOT Z-Image Turbo + Chatterbox — Separate Production** from the `z-image-chatterbox-production` branch.

1. Exa researches the selected science topic (or discovers a fresh one).
2. Gemini creates the Hindi narration and then converts the complete narration into a scene-by-scene storyboard. It writes a detailed English image prompt for every scene, including subject, action, environment, composition, camera angle, lighting, atmosphere, textures, and cinematic treatment.
3. GitHub Actions transfers only the compact JSON package and a 12-second voice reference to a private Kaggle input dataset.
4. Kaggle GPU loads `Tongyi-MAI/Z-Image-Turbo`, generates each scene image, unloads the image model, and renders the complete vertical MP4 with per-shot zoom/pan motion and fade transitions using FFmpeg on Kaggle.
5. If the workflow input `chatterbox` is enabled, Kaggle generates Hindi narration using the pinned Hindi Chatterbox loader and the repository's first 12 seconds of `aavaj.mp3`. It muxes the narration into the video. The default is OFF to keep the first image/render test faster.
6. GitHub Actions downloads the finished video and scene images as a workflow artifact. No Facebook/Instagram publishing exists in this workflow.

## Suggested first run
- Duration: 30 seconds
- Scenes: 6
- Chatterbox: OFF

This first run is deliberately small to validate Kaggle GPU compatibility, model download, image generation, FFmpeg rendering, and artifact return before spending time on a longer video. Then test 60 seconds / 10 scenes. Enable Chatterbox only after the silent visual render succeeds.

## Prompt quality
The workflow does not send a short generic prompt. Gemini is instructed to create a detailed prompt per scene and the Kaggle notebook rejects prompts shorter than 120 characters. Generated images contain no captions or logos; text overlays can be added later in the renderer.

## Important validation status
The files and workflow are a new implementation, but the first Kaggle GPU run has not yet been executed. Kaggle GPU model compatibility, VRAM headroom, cold model-download time, Chatterbox loader compatibility, and visual quality therefore remain to be verified by a private test run. Z-Image Turbo is a 6B-parameter model; its official Diffusers example uses `ZImagePipeline`, 9 inference steps, and guidance scale 0.0. It is advertised as fitting 16 GB consumer GPUs, but actual Kaggle hardware and runtime still matter.

## Existing secrets used
- `EXA_AI`
- `GEMINI_API_KEY`
- `KAGGLE_USERNAME`
- `KAGGLE_KEY1`

All are read from the existing `YT_TOKEN_ID` GitHub Environment. No new secrets are intended. Publishing is not implemented.
