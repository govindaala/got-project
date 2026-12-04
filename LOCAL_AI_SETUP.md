# Local, zero-paid-API AI setup

This project now has a local-only AI path. It does not call OpenAI, Gemini, Groq,
Replicate, or another hosted inference API. No AI API key or paid credits are used.

## One-time setup on the rendering computer

1. Install Python 3.11 and FFmpeg.
2. Install PyTorch matching your OS/GPU from https://pytorch.org/get-started/locally/.
   Choose the CUDA build if using an NVIDIA GPU.
3. Install optional local image-model dependencies:

   python -m pip install -r requirements-local-ai.txt

4. Download SDXL-Turbo weights once (several GB; public model download, no API key):

   python download_local_models.py

5. For local Hindi script editing, install Ollama from https://ollama.com/ and run:

   ollama pull qwen2.5:7b-instruct

6. Set environment variables:

   LOCAL_IMAGE_MODEL_PATH=models/sdxl-turbo
   LOCAL_LLM_MODEL=qwen2.5:7b-instruct
   EXECUTION_DEVICE=auto

The image model runs locally on CUDA or Apple MPS. CPU image generation is disabled
by default because it can take an impractically long time. To explicitly allow it,
set ALLOW_CPU_DIFFUSION=1. The local LLM is optional; without Ollama/model, the
conservative source-based Hindi script remains in use.

## Quality and hardware limits

- SDXL-Turbo creates still images, not fully generated moving video. The renderer
  adds scene changes, motion, Ken Burns camera movement, captions, narration,
  transitions, and final FFmpeg encoding.
- Around 8 GB VRAM is recommended for practical local image generation. Lower VRAM
  may work with CPU offload but will be slower. Actual speed depends on GPU, RAM,
  and storage.
- GitHub-hosted Actions runners are CPU-only. They use the built-in offline scene
  renderer unless a local model is available. They cannot use the GPU in your PC.
- Review the model license and use conditions before commercial publication.
  Generated scenes are illustrative, not documentary evidence or actual footage.
- YouTube OAuth remains necessary only to upload to your channel; it is not an
  AI inference API or AI charge. Preview rendering does not require YouTube OAuth.
