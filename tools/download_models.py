"""Provision official model assets into persistent storage; never upload presentation data."""
import os
from pathlib import Path
from urllib.request import urlretrieve

import yaml

ASSETS = {
    "pose.task": "https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_full/float16/1/pose_landmarker_full.task",
    "hand.task": "https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task",
    "face.task": "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task",
}
# VISAI OpenSpeech Flash (D-090): only what the engine loads in ctc mode without word boost or alignment
# (the CTC-only encoder graph, ~1.1 GB of the 3.55 GB package) plus the model card (CC BY-SA 4.0 attribution).
VISAI_FILES = ["spec.json", "config.json", "mel_stats.json", "tokenizer.model", "encoder5_ctc.fp32.onnx", "README.md"]
CONFIG = Path(__file__).resolve().parents[1] / "config" / "pipeline-v0.yaml"


def asr_settings() -> dict:
    return yaml.safe_load(CONFIG.read_text(encoding="utf-8"))["asr"]


def download():
    from huggingface_hub import snapshot_download
    root = Path(os.environ.get("PROMPTPRES_MODELS", Path(__file__).resolve().parents[1] / "models"))
    root.mkdir(parents=True, exist_ok=True)
    for name, url in ASSETS.items():
        dest = root / name
        if not dest.exists():
            temporary = dest.with_suffix(".download")
            urlretrieve(url, temporary)
            temporary.replace(dest)
    asr = asr_settings()
    snapshot_download(asr["hf_repo"], revision=asr["revision"], allow_patterns=VISAI_FILES,
                      local_dir=str(root / asr["model_dir"]))


if __name__ == "__main__":
    download()
