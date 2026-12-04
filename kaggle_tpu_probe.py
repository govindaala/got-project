#!/usr/bin/env python3
"""Submit a small Kaggle TPU v5e-8 hardware smoke test.

This verifies TPU allocation and an XLA tensor operation only. The current
video pipeline is CUDA-based; TPU video inference must not be claimed until
the model is ported to PyTorch/XLA and separately benchmarked.
"""
from __future__ import annotations
import json, os, shutil, subprocess, sys, tempfile, time
from pathlib import Path

KERNEL_SLUG = "got-project-tpu-v5e8-probe"
MAX_QUEUE_WAIT_SECONDS = 30 * 60

def run(command: list[str], *, env: dict[str, str], timeout: int = 180) -> str:
    result = subprocess.run(command, env=env, text=True, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, timeout=timeout)
    print(result.stdout, flush=True)
    if result.returncode:
        raise RuntimeError(f"Command failed ({result.returncode}): {' '.join(command)}")
    return result.stdout

def main() -> None:
    username = os.environ.get("KAGGLE_USERNAME", "").strip()
    token = os.environ.get("KAGGLE_API_TOKEN", "").strip()
    if not username or not token:
        raise RuntimeError("Set KAGGLE_USERNAME and KAGGLE_API_TOKEN in the GitHub environment.")
    env = os.environ.copy()
    env["KAGGLE_USERNAME"], env["KAGGLE_API_TOKEN"] = username, token

    with tempfile.TemporaryDirectory(prefix="kaggle-tpu-v5e8-") as tmp:
        folder = Path(tmp)
        probe = r'''import json, platform, sys
from pathlib import Path
print("PYTHON:", sys.version)
print("PLATFORM:", platform.platform())
import torch
import torch_xla
import torch_xla.core.xla_model as xm
devices = xm.get_xla_supported_devices()
print("TORCH:", torch.__version__)
print("TORCH_XLA:", getattr(torch_xla, "__version__", "unknown"))
print("XLA_DEVICES:", devices)
if len(devices) < 8:
    raise RuntimeError(f"Expected 8 TPU devices for v5e-8; detected {len(devices)}")
device = xm.xla_device()
values = torch.arange(4096, dtype=torch.float32, device=device)
result = (values * values).sum()
xm.mark_step()
result_value = result.cpu().item()
expected = sum(i * i for i in range(4096))
if abs(result_value - expected) > 1:
    raise RuntimeError(f"XLA computation mismatch: {result_value} != {expected}")
report = {
    "status": "TPU_V5E8_HARDWARE_OK", "torch": torch.__version__,
    "torch_xla": getattr(torch_xla, "__version__", "unknown"),
    "device_count": len(devices), "devices": devices,
    "test_result": result_value, "model_tested": False
}
Path("/kaggle/working/tpu_probe.json").write_text(json.dumps(report, indent=2))
print("TPU_PROBE_RESULT:", json.dumps(report))
'''
        (folder / "probe.py").write_text(probe, encoding="utf-8")
        metadata = {
            "id": f"{username}/{KERNEL_SLUG}",
            # Kaggle derives the kernel slug from title; keep them identical to avoid 409 Conflict.
            "title": KERNEL_SLUG,
            "code_file": "probe.py", "language": "python", "kernel_type": "script",
            "is_private": True, "enable_gpu": False, "enable_tpu": True,
            "machine_shape": "TpuV5E8", "enable_internet": False,
            "docker_image_pinning_type": "latest", "dataset_sources": [],
            "competition_sources": [], "kernel_sources": [], "model_sources": []
        }
        (folder / "kernel-metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
        run([sys.executable, "-m", "pip", "install", "--quiet", "--upgrade", "six", "kaggle"], env=env, timeout=300)
        handle = f"{username}/{KERNEL_SLUG}"
        run(["kaggle", "kernels", "push", "-p", str(folder), "--accelerator", "TpuV5E8"], env=env, timeout=300)
        deadline = time.monotonic() + MAX_QUEUE_WAIT_SECONDS
        while time.monotonic() < deadline:
            status = run(["kaggle", "kernels", "status", handle], env=env, timeout=90)
            lower = status.lower()
            if "complete" in lower or "success" in lower:
                break
            if "error" in lower or "failed" in lower:
                run(["kaggle", "kernels", "logs", handle], env=env, timeout=120)
                raise RuntimeError("Kaggle TPU probe failed.")
            time.sleep(30)
        else:
            raise TimeoutError("TPU v5e-8 remained queued/running for 30 minutes; no hardware failure inferred.")
        run(["kaggle", "kernels", "logs", handle], env=env, timeout=120)
        output_dir = folder / "output"
        output_dir.mkdir()
        run(["kaggle", "kernels", "output", handle, "-p", str(output_dir), "--force"], env=env, timeout=300)
        report_path = output_dir / "tpu_probe.json"
        if not report_path.exists():
            raise RuntimeError("Kernel completed but tpu_probe.json was not returned.")
        report = json.loads(report_path.read_text(encoding="utf-8"))
        print("VERIFIED_TPU_REPORT:", json.dumps(report, indent=2), flush=True)
        shutil.copy2(report_path, Path(os.environ.get("GITHUB_WORKSPACE", ".")) / "tpu_probe_report.json")
        if report.get("device_count", 0) < 8:
            raise RuntimeError("TPU v5e-8 verification failed: fewer than 8 devices.")

if __name__ == "__main__":
    main()
