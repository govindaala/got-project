#!/usr/bin/env bash
set -euo pipefail

# ComfyUI + LTX-Video 2B v0.9.5 setup for a Linux machine with an NVIDIA CUDA GPU.
ROOT_DIR="${ROOT_DIR:-$PWD}"
COMFY_DIR="${COMFY_DIR:-$ROOT_DIR/ComfyUI}"
MODEL_DIR="$COMFY_DIR/models/checkpoints/LTXV"
PYTHON_BIN="${PYTHON_BIN:-python3}"

if ! command -v git >/dev/null 2>&1; then
  echo "Git is required." >&2
  exit 1
fi
if ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
  echo "Python 3 is required." >&2
  exit 1
fi

if [ ! -d "$COMFY_DIR/.git" ]; then
  git clone https://github.com/comfyanonymous/ComfyUI.git "$COMFY_DIR"
else
  git -C "$COMFY_DIR" pull --ff-only
fi

cd "$COMFY_DIR"
"$PYTHON_BIN" -m venv --system-site-packages .venv
# shellcheck disable=SC1091
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt

# Install ComfyUI Manager so LTX custom nodes can be installed from its UI.
MANAGER_DIR="$COMFY_DIR/custom_nodes/ComfyUI-Manager"
if [ ! -d "$MANAGER_DIR/.git" ]; then
  git clone https://github.com/Comfy-Org/ComfyUI-Manager.git "$MANAGER_DIR"
else
  git -C "$MANAGER_DIR" pull --ff-only
fi
if [ -f "$MANAGER_DIR/requirements.txt" ]; then
  python -m pip install -r "$MANAGER_DIR/requirements.txt"
fi

# Keep the LTX-Video 2B v0.9.5 checkpoint in ComfyUI's checkpoint directory.
mkdir -p "$MODEL_DIR"
MODEL_FILE="$MODEL_DIR/ltx-video-2b-v0.9.5.safetensors"
if [ ! -s "$MODEL_FILE" ]; then
  curl -fL --retry 5 --retry-delay 3 \
    "https://huggingface.co/Lightricks/LTX-Video/resolve/main/ltx-video-2b-v0.9.5.safetensors" \
    -o "$MODEL_FILE"
fi

echo
echo "ComfyUI and ComfyUI Manager are installed."
echo "LTX checkpoint: $MODEL_FILE"
echo "Start ComfyUI with:"
echo "  cd \"$COMFY_DIR\" && source .venv/bin/activate && python main.py --listen 0.0.0.0 --port 8188"
echo
echo "After the UI opens, use Manager -> Install Custom Nodes and search for ComfyUI-LTXVideo."
echo "Restart ComfyUI after installing the LTX nodes."
