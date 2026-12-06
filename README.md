# Daily India News & Hindi Shorts

This repository builds vertical Hindi YouTube Shorts. The scheduled workflow is configured for 09:00 Asia/Kolkata.

## Daily India news mode

The scheduled run selects `daily_news`. The first-pass news engine reads:
- BBC Hindi RSS
- Dainik Bhaskar national RSS
- Amar Ujala breaking-news RSS
- Aaj Tak home RSS
- Live Hindustan RSS
- Google News India, The Indian Express and The Hindu RSS
- Press Information Bureau (PIB) RSS

A non-official story must have a similar headline reported by at least two distinct publisher domains. A single PIB primary-source item is allowed as an official-source exception. If the source threshold is not met, the news engine stops instead of inventing a story. Source links are included in the video description.

This is a conservative RSS-based first pass, not a complete editorial fact-check. Feed summaries may be incomplete, and the generated narration is template-based. Human review is still recommended for allegations, legal matters, communal issues, elections, casualties, and other high-impact claims.

## CPU/GPU hybrid execution

- `EXECUTION_DEVICE=auto` prefers CUDA when PyTorch detects it, then Apple MPS, then an NVIDIA `nvidia-smi` probe for CTranslate2/Faster-Whisper, otherwise CPU.
- Faster-Whisper uses CUDA/float16 when available and retries CPU/int8 if GPU initialization fails.
- FFmpeg uses NVIDIA NVENC only when both the encoder and NVIDIA hardware are detected.
- If final NVENC encoding fails, the same final render is retried with CPU/libx264.
- GitHub-hosted `ubuntu-latest` is treated as CPU-only unless a GPU is actually exposed. Do not assume a hosted runner has a GPU.
- PIL scene drawing and the current cartoon animation renderer remain CPU work. This change does not yet make every rendering stage GPU accelerated.

## Current video renderer limitation

The current renderer still creates illustrated/cartoon scenes with Pillow. The `visual_scenes` prompts from the news payload are not yet connected to a photorealistic image/video generation provider. A cinematic photo/video scene engine is a separate next milestone; do not mistake this first news automation pass for completed photorealistic video generation.

## Run manually

Open **Actions → Daily Hindi Facts Short → Run workflow**:
- `connection_check`: checks YouTube OAuth only.
- `preview`: creates an artifact without uploading.
- `publish`: uploads publicly.
- Content preset `daily_news` creates a daily India news Short; `daily_fact` retains the facts mode.

The scheduled job currently uploads Public automatically when successful. Review the first news outputs and source quality before relying on unattended publication.

## Required GitHub Actions secrets

The workflow maps:
- `JSON1` → `YT_CLIENT_SECRETS_JSON` (Google OAuth client JSON)
- `YT_TOKEN_JSON` → `YT_TOKEN_JSON` (OAuth refresh token JSON or raw refresh token)

The job uses the GitHub Environment named `YT_TOKEN_ID`. Add both secrets to that same environment. Never commit OAuth credentials or paste them into chat.

## Local checks

```bash
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
```

## YouTube API setup

1. Create/select a Google Cloud project and enable YouTube Data API v3.
2. Configure OAuth consent and create a Desktop app OAuth client.
3. Authorize the target channel with the `youtube.upload` scope using the repository's `authorize_youtube.py` script.
4. Store the OAuth client JSON in GitHub Environment secret `JSON1` and the token JSON in `YT_TOKEN_JSON`.
5. Run `connection_check` before any public upload.

Keep OAuth files private. GitHub Environment secret values cannot be read back after saving; retain a secure local copy.


## Local, zero-paid-API AI cinematic mode

The paid OpenAI text and image API integrations have been removed from the video
pipeline. The project does not require an AI API key, paid inference credits, or a
hosted AI provider.

Optional local components:
- **Ollama + Qwen 2.5 7B Instruct**: local Hindi editorial rewrite, when installed.
- **SDXL-Turbo + Diffusers**: local 9:16 cinematic editorial still generation on a
  CUDA or Apple MPS device.
- **Piper**: local Hindi narration.
- **Faster-Whisper**: local word-level Hindi caption timing.
- **Pillow + FFmpeg**: scene composition, transitions, camera motion, audio mix,
  and final 1080x1920 MP4 encoding.
- **CPU/GPU auto selection**: local inference and NVENC encoding use available
  hardware and fall back to CPU when required.

See [LOCAL_AI_SETUP.md](LOCAL_AI_SETUP.md) for one-time installation. SDXL-Turbo
weights are downloaded from the public Hugging Face model repository without an
API key. The image model is optional: if it is absent or the machine has no
supported accelerator, the existing offline graphics renderer is used.

The GitHub-hosted Actions runner is CPU-only; it cannot access the GPU in your
personal computer. For the best local cinematic render, run the project on the
computer where the model weights and GPU are installed. SDXL-Turbo produces still
images, not generated moving footage; the renderer animates them with scene cuts,
Ken Burns movement, captions, narration and FFmpeg. Generated images are illustrative,
not actual footage or documentary evidence.

Run tests:
```bash
python -m unittest discover -s tests -v
```


## Image-first characters, ComfyUI/LTX-2.5 and Hindi F5-TTS

The new experimental pipeline order is recorded in `film_stack.json`:

1. Create a reusable character bible and a character reference sheet.
2. Generate individual 9:16 scene stills from the same character descriptions.
3. Animate those stills with the ComfyUI LTX-2.5 Image-to-Video workflow.
4. Generate Hindi narration with the SPRINGLab F5-TTS Hindi Small model.
5. Align captions with Faster-Whisper and compose with FFmpeg.

### Image-first generation

Install the local image dependencies and place SDXL-Turbo weights at `models/sdxl-turbo`.
Set `GENERATE_IMAGE_FIRST=true` to create a character sheet followed by scene images.
Set `REQUIRE_IMAGE_FIRST=true` to fail rather than fall back to licensed Commons images.
The current character matching is prompt-level only; the generated sheet is saved as a
reference artifact, but is not yet wired as an IP-Adapter/identity-conditioning input.
Do not treat this as guaranteed face identity consistency.

### Hindi F5-TTS

Install PyTorch/torchaudio for the target runtime, then install
`requirements-f5tts.txt` in a separate environment. The selected Hindi model is
`SPRINGLab/F5-Hindi-24KHz` (CC-BY-4.0). The pipeline uses the repository-root `aavaj.mp3` recording as the F5-TTS reference
voice. It extracts a short mono 24 kHz segment, transcribes that exact segment with
Faster-Whisper (Hindi), and passes both the recording and its transcript to F5-TTS.
The narration build fails closed if the reference file, transcription, or F5-TTS
inference fails; it will not silently publish using Piper or another voice.
Configure `F5_REFERENCE_AUDIO`, `F5_REFERENCE_SECONDS` (6–20 seconds), and
`F5_REFERENCE_WHISPER_MODEL` only when needed. The reference recording must be
used with the speaker's permission.

### Kaggle LTX-Video generation

The active Kaggle cinematic path uses the Lightricks LTX-Video Diffusers pipeline
(`Lightricks/LTX-Video`) with FP16 and model CPU offload. It renders 15-25 separate
portrait clips (512x896, 49 frames at 12 fps), targeting 3-4 seconds per cut, on the Kaggle T4 GPU. This is the
smaller LTX-Video model family, selected for the T4 memory budget; it is not the
22B LTX-2.5 workflow. LTX-2.5's full two-stage ComfyUI workflow is a different,
substantially larger model stack and is not enabled on a 16-GiB-class T4.

### Optional ComfyUI LTX-2.5 animation adapter

The optional adapter can submit generated scene images to a separately running ComfyUI server.
Export the LTX-2.5 Image-to-Video graph in **API format** and configure:

- `COMFYUI_LTX_ENABLED=true`
- `COMFYUI_URL=http://127.0.0.1:8188`
- `COMFYUI_LTX_WORKFLOW=/path/to/ltx_i2v_api.json`
- `COMFYUI_IMAGE_NODE_ID` — API workflow node ID for the Load Image node
- `COMFYUI_PROMPT_NODE_ID` — node ID containing the motion prompt
- `COMFYUI_PROMPT_INPUT=text` (change only if the selected node uses another input name)

The adapter uploads each scene still, queues one I2V generation per image, waits for completion,
and downloads the MP4 clips into `output/ai_scenes`. Keep the ComfyUI server on a trusted,
private network; do not expose it publicly without authentication and network restrictions.

This adapter is wired, but the official LTX workflow's exact node IDs and a real T4 run have
not yet been validated. Do not enable it in scheduled publishing until a short Kaggle T4
smoke clip, audio/video decode checks and identity review pass.
