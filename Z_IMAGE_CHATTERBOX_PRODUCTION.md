# GOT Z-Image Turbo — full existing production, GitHub rendering

This isolated workflow uses the existing science-reel research and story system: Exa research, published-topic history, Gemini Hindi narration, and Gemini's full scene/shot storyboard. It does not set an artificial video-duration or scene-count limit.

Only the media acquisition step changes. Instead of searching/downloading images or videos, Gemini writes a detailed cinematic English prompt for every storyboard shot and Z-Image Turbo generates one image per shot on Kaggle GPU. The workflow does not fall back to image search.

Kaggle is used for GPU image generation and optional Hindi Chatterbox narration only. **The final complete video is rendered on GitHub Actions** using the existing renderer from `z_image_base_pipeline.py` (FFmpeg, 1080x1920, shot durations, camera motion, transitions, and narration audio). Facebook/Instagram publishing is not part of this workflow.

Run `.github/workflows/z-image-chatterbox-production.yml` from branch `z-image-chatterbox-production`. There are no duration or scene-count inputs; all scenes and shots from the generated full storyboard are processed. Chatterbox narration is enabled by default; if disabled, the renderer uses a silent audio track so the visual test still completes.

Required existing secrets in GitHub Environment `YT_TOKEN_ID`: `EXA_AI`, `GEMINI_API_KEY`, `KAGGLE_USERNAME`, and `KAGGLE_KEY1`. The existing repository-root `aavaj.mp3` is used as the Chatterbox voice reference.

The new flow has not yet completed an end-to-end Kaggle GPU run. Z-Image model availability, actual Kaggle VRAM/runtime, Chatterbox loader compatibility, and final render quality remain unverified. The existing production workflow and files are not modified.
