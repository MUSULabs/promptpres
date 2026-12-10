"""Gather per-speaker feature folders into one flat folder for `--features` / `--sc02-features` (D-089).

The runner reads `<clip>.parquet` + `<clip>.meta.json` from one folder. Field features are stored one folder
per speaker (`field_reading/N01/<hash>/features/`). This links (or copies) every pair into `--out` and checks
that all clips came from the same landmark model files, so a pose lite run and a pose full run cannot mix.

    python -m research.model.stage_features --src <D071>/field_reading --out <private>/staged/pose_full
    python -m research.model.stage_features --src <D071>/superseded_20261210_features_pose_lite --out <private>/staged/pose_lite

`data/research_features/v2.0.0` holds SC02 clips of both pose models, so stage SC02 with `--manifest` (the runner's
SC02 CSV): only its `source_clip_id` clips are taken.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
from pathlib import Path

from .windows import landmark_models, read_manifest


def _find(src: Path, expect: int | None, manifest: Path | None) -> list[Path]:
    """Every clip's .meta.json under src (only the manifest's clips if given), checked once each."""
    metas = sorted(src.rglob("*.meta.json"))
    if manifest is not None:
        wanted = {row["source_clip_id"] for row in read_manifest(manifest).values()}
        metas = [m for m in metas if m.name.removesuffix(".meta.json") in wanted]
        if missing := wanted - {m.name.removesuffix(".meta.json") for m in metas}:
            raise ValueError(f"{len(missing)} manifest clips have no features, e.g. {min(missing)}")
    names = [m.name.removesuffix(".meta.json") for m in metas]
    if not metas:
        raise ValueError(f"No feature files under {src}")
    if len(set(names)) != len(names):
        raise ValueError("The same clip appears in more than one folder")
    if expect is not None and len(metas) != expect:
        raise ValueError(f"Expected {expect} clips, found {len(metas)}")
    return metas


def _one_model(metas: list[Path]) -> str:
    """The landmark model files every clip was extracted with; a mixed set is refused (D-089)."""
    keys = {}
    for meta in metas:
        if not meta.with_name(meta.name.replace(".meta.json", ".parquet")).is_file():
            raise ValueError(f"{meta.name}: parquet file missing")
        keys.setdefault(landmark_models(json.loads(meta.read_text(encoding="utf-8"))), []).append(meta.name)
    if len(keys) != 1:
        raise ValueError("Mixed landmark model files: " + "; ".join(f"{k} ({len(v)})" for k, v in keys.items()))
    return next(iter(keys))


def stage(src: Path, out: Path, *, expect: int | None = None, manifest: Path | None = None) -> tuple[int, str]:
    metas = _find(src, expect, manifest)
    names = [m.name.removesuffix(".meta.json") for m in metas]
    key = _one_model(metas)
    out.mkdir(parents=True, exist_ok=False)
    for meta, name in zip(metas, names):
        for file in (meta, meta.with_name(f"{name}.parquet")):
            try:
                os.link(file, out / file.name)
            except OSError:
                shutil.copy2(file, out / file.name)
    return len(metas), key


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--src", type=Path, required=True, help="folder searched recursively for *.meta.json")
    parser.add_argument("--out", type=Path, required=True, help="new flat folder (must not exist)")
    parser.add_argument("--expect", type=int, help="number of clips that must be found, e.g. 105")
    parser.add_argument("--manifest", type=Path, help="take only this CSV's source_clip_id clips (SC02)")
    args = parser.parse_args(argv)
    count, key = stage(args.src, args.out, expect=args.expect, manifest=args.manifest)
    print(f"Staged {count} clips into {args.out}\nLandmark models: {key}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
