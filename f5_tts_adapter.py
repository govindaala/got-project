"""Hindi F5-TTS adapter for the SPRINGLab F5-Hindi-24KHz checkpoint."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

MODEL_ID = "SPRINGLab/F5-Hindi-24KHz"


def synthesize_hindi(
    text: str,
    output_path: str | Path,
    reference_audio: str | Path,
    reference_text: str,
    work_dir: str | Path,
) -> Path:
    from huggingface_hub import hf_hub_download

    output = Path(output_path).resolve()
    work = Path(work_dir).resolve()
    work.mkdir(parents=True, exist_ok=True)
    output.parent.mkdir(parents=True, exist_ok=True)
    ref = Path(reference_audio).resolve()

    if not ref.is_file():
        raise FileNotFoundError(f"F5-TTS reference audio missing: {ref}")
    if not text.strip() or not reference_text.strip():
        raise ValueError("F5-TTS needs non-empty Hindi text and reference transcript.")

    print("Downloading SPRINGLab Hindi checkpoint and vocabulary...", flush=True)
    checkpoint = hf_hub_download(
        repo_id=MODEL_ID,
        filename="model_2500000.safetensors",
        cache_dir=os.getenv("HF_HOME") or None,
    )
    vocab = hf_hub_download(
        repo_id=MODEL_ID,
        filename="vocab.txt",
        cache_dir=os.getenv("HF_HOME") or None,
    )

    # Convert the trusted SafeTensors state dict: this F5-TTS CLI path uses torch.load().
    from safetensors.torch import load_file
    import torch

    converted_checkpoint = work / "model_2500000_converted.pt"
    if not converted_checkpoint.is_file():
        print("Converting SPRINGLab SafeTensors checkpoint for F5-TTS...", flush=True)
        state_dict = load_file(str(checkpoint), device="cpu")
        torch.save(state_dict, converted_checkpoint)
        del state_dict

    # SPRINGLab F5-TTS Small architecture (151M parameters).
    cfg = work / "f5_hindi_small.yaml"
    cfg.write_text(
        """model:
  backbone: DiT
  arch:
    dim: 768
    depth: 18
    heads: 12
    ff_mult: 2
    text_dim: 512
    text_mask_padding: false
    conv_layers: 4
    pe_attn_head: 1
    attn_backend: torch
    attn_mask_enabled: false
    checkpoint_activations: false
  mel_spec:
    target_sample_rate: 24000
    n_mel_channels: 100
    hop_length: 256
    win_length: 1024
    n_fft: 1024
    mel_spec_type: vocos
  vocoder:
    is_local: false
    local_path: null
""",
        encoding="utf-8",
    )

    text_file = work / "f5_generation_text.txt"
    text_file.write_text(text.strip(), encoding="utf-8")

    # JSON string escaping is valid TOML basic-string escaping too.
    config = work / "f5_hindi_infer.toml"
    config.write_text(
        'model = "F5TTS_Base"\n'
        f"ref_audio = {json.dumps(ref.as_posix(), ensure_ascii=False)}\n"
        f"ref_text = {json.dumps(reference_text.strip(), ensure_ascii=False)}\n"
        f"gen_file = {json.dumps(text_file.as_posix(), ensure_ascii=False)}\n"
        f"output_dir = {json.dumps(output.parent.as_posix(), ensure_ascii=False)}\n"
        f"output_file = {json.dumps(output.name, ensure_ascii=False)}\n"
        "remove_silence = true\n"
        'vocoder_name = "vocos"\n'
        "nfe_step = 24\n"
        f"model_cfg = {json.dumps(cfg.as_posix(), ensure_ascii=False)}\n"
        f"ckpt_file = {json.dumps(converted_checkpoint.resolve().as_posix(), ensure_ascii=False)}\n"
        f"vocab_file = {json.dumps(Path(vocab).resolve().as_posix(), ensure_ascii=False)}\n",
        encoding="utf-8",
    )

    command = [
        sys.executable,
        "-m",
        "f5_tts.infer.infer_cli",
        "-c",
        str(config),
    ]
    print("Starting F5-Hindi inference; CUDA is unavailable, so PyTorch will use CPU.", flush=True)
    subprocess.run(
        command,
        check=True,
        timeout=int(os.getenv("F5_TTS_TIMEOUT", "5400")),
    )

    if not output.is_file() or output.stat().st_size < 10_000:
        raise RuntimeError("F5-TTS finished without producing a valid WAV file.")
    return output
