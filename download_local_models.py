"""Download public SDXL-Turbo weights for offline local inference."""
from pathlib import Path
from huggingface_hub import snapshot_download

ROOT = Path(__file__).parent
DESTINATION = ROOT / "models" / "sdxl-turbo"


def main() -> None:
    DESTINATION.parent.mkdir(parents=True, exist_ok=True)
    print("Downloading SDXL-Turbo weights (several GB) for local offline use...")
    snapshot_download(
        repo_id="stabilityai/sdxl-turbo",
        local_dir=str(DESTINATION),
        local_dir_use_symlinks=False,
    )
    print(f"Model ready: {DESTINATION}")


if __name__ == "__main__":
    main()
