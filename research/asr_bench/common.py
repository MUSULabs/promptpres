"""Shared paths, config loading and run-folder rules for the ASR benchmark (D-079)."""
from __future__ import annotations

import json
from pathlib import Path

import yaml

from research.private_output import PRIVATE_D071, VAULT, new_private_output

CODE = Path(__file__).resolve().parents[2]          # Code/promptpres
HERE = Path(__file__).resolve().parent
AREA = "asr_bench"


def load_bench(path: Path = HERE / "candidates.yaml") -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def asr_settings(bench: dict) -> dict:
    """The pipeline's own ASR settings (config/pipeline-v0.yaml asr): every local model is decoded the same way."""
    return yaml.safe_load((CODE / bench["pipeline_config"]).read_text(encoding="utf-8"))["asr"]


def condition_settings(bench: dict, condition: str) -> dict:
    """Pipeline ASR settings under one decoding condition of candidates.yaml (prompt / noprompt)."""
    cfg = asr_settings(bench)
    if bench["conditions"][condition]["initial_prompt"] == "none":
        cfg["initial_prompt"] = ""
    return cfg


def condition_folder(run: Path, cid: str, data_set: str, bench: dict, condition: str) -> Path:
    """<run>/<candidate>/<set><suffix>: a (with the prompt) or a-noprompt."""
    return run / cid / f"{data_set}{bench['conditions'][condition]['folder_suffix']}"


def filler_spec(bench: dict) -> dict:
    return yaml.safe_load((CODE / bench["filler_spec"]).read_text(encoding="utf-8"))["criteria"]["S3"]


def candidate(bench: dict, cid: str) -> dict:
    for c in bench["candidates"]:
        if c["id"] == cid:
            return c
    raise ValueError(f"unknown candidate {cid}")


def set_a_root(bench: dict) -> Path:
    return VAULT / bench["set_a"]["root"]


def set_b_manifest(bench: dict) -> Path:
    return CODE / bench["set_b"]["manifest"]


def run_folder(path: Path, bench: dict) -> Path:
    """A new folder under Data/Research_Private/D071/asr_bench/, or an earlier run folder made by this tool
    (results are added to it; files already written are kept)."""
    out = path.resolve()
    marker = out / "bench.json"
    if out.exists():
        if not marker.exists() or not out.is_relative_to(PRIVATE_D071 / AREA):
            raise ValueError(f"{out} exists and is not an earlier asr_bench run folder")
        return out
    out = new_private_output(out, AREA)
    out.mkdir(parents=True)
    marker.write_text(json.dumps({"version": bench["version"]}, indent=1), encoding="utf-8")
    return out


def read_transcripts(folder: Path) -> dict[str, list[dict]]:
    """clip_id -> words, from <run>/<candidate>/<set>/<clip_id>.json."""
    out = {}
    for f in sorted(folder.glob("*.json")):
        if f.name == "run.json":
            continue
        out[f.stem] = json.loads(f.read_text(encoding="utf-8"))["words"]
    return out
