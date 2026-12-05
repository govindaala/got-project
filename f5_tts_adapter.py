"""Hindi F5-TTS adapter using the SPRINGLab Hindi Small checkpoint.

The model is downloaded only when this backend is selected. A short Piper-generated
Hindi reference is used as the voice prompt when the caller does not provide one.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

MODEL_ID = "SPRINGLab/F5-Hindi-24KHz"


def synthesize_hindi(text: str, output_path: str | Path, reference_audio: str | Path,
                     reference_text: str, work_dir: str | Path) -> Path:
    from huggingface_hub import hf_hub_download

    output = Path(output_path).resolve()
    work = Path(work_dir).resolve()
    work.mkdir(parents=True, exist_ok=True)
    ref = Path(reference_audio).resolve()
    if not ref.is_file():
        raise FileNotFoundError(f"F5-TTS reference audio missing: {ref}")
    if not text.strip() or not reference_text.strip():
        raise ValueError("F5-TTS requires non-empty Hindi generation and reference text.")

    checkpoint = hf_hub_download(
        repo_id=MODEL_ID, filename="model_2500000.safetensors",
        cache_dir=os.getenv("HF_HOME") or None,
    )
    vocab = hf_hub_download(
        repo_id=MODEL_ID, filename="vocab.txt",
        cache_dir=os.getenv("HF_HOME") or None,
    )
    cfg = work / "f5_hindi_small.yaml"
    cfg.write_text("""model:
  name: F5TTS_Base
  tokenizer: custom
  tokenizer_path: REPLACE_VOCAB
  backbone: DiT
  arch:
    dim: 768
    depth: 18
    heads: 12
    ff_mult: 2
    text_dim: 512
    text_mask_padding: False
    conv_layers: 4
    pe_attn_head: 1
    attn_backend: torch
    attn_mask_enabled: False
    checkpoint_activations: False
  mel_spec:
    target_sample_rate: 24000
    n_mel_channels: 100
    hop_length: 256
    win_length: 1024
    n_fft: 1024
    mel_spec_type: vocos
  vocoder:
    is_local: False
    local_path: null
""".replace("REPLACE_VOCAB", str(Path(vocab).resolve())), encoding="utf-8")
    text_file = work / "f5_generation_text.txt"
    text_file.write_text(text.strip(), encoding="utf-8")
    config = work / "f5_hindi_infer.toml"
    config.write_text(
        'model = "F5TTS_Base"\n'
        f'ref_audio = "{ref.as_posix()}"\n'
        f'ref_text = {reference_text.strip()!r}\n'
        f'gen_file = "{text_file.as_posix()}"\n'
        f'output_dir = "{output.parent.as_posix()}"\n'
        f'output_file = "{output.name}"\n'
        'remove_silence = true\n'
        'vocoder_name = "vocos"\n'
        'nfe_step = 24\n'
        'model_cfg = "' + cfg.as_posix() + '"\n'
        f'ckpt_file = "{Path(checkpoint).resolve().as_posix()}"\n'
        f'vocab_file = "{Path(vocab).resolve().as_posix()}"\n',
        encoding="utf-8",
    )
    command = [sys.executable, "-m", "f5_tts.infer.infer_cli", "-c", str(config)]
    subprocess.run(command, check=True, timeout=int(os.getenv("F5_TTS_TIMEOUT", "3600")))
    if not output.is_file() or output.stat().st_size < 10_000:
        raise RuntimeError("F5-TTS completed without producing a valid WAV file.")
    return output
