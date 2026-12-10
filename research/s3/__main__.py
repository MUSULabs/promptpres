"""Compare S3 filled-pause detectors on synthetic audio (--smoke) or on the private labelled clips."""
from __future__ import annotations

import argparse
from importlib.metadata import version
from pathlib import Path

import yaml

from promptpres_shared.json_files import atomic_json
from research.collector_intake import read_register
from research.features.provenance import params_hash, sha256_file
from research.model.speakers import load_speaker_map

from .data import load_clips
from .experiment import run
from .report import costs, decide, evaluate, markdown
from .synthetic import examples

CONFIG = Path(__file__).with_name("s3-experiment-v1.yaml")
THRESHOLDS = Path(__file__).resolve().parents[2] / "config" / "thresholds-v0.yaml"
SMOKE = {"inner_folds": 2, "bootstrap_replicates": 200, "logistic_c": [1.0], "forest_estimators": 30,
         "forest_min_samples_leaf": [5], "tree_estimators": 30, "tree_leaves": [7], "tree_min_child_samples": [20],
         "decision_thresholds": [0.4, 0.5, 0.6], "synthetic_speakers": 6, "synthetic_seconds": 30.0}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--smoke", action="store_true", help="invented audio only")
    mode.add_argument("--manifest", type=Path, help="private clip manifest (see research/s3/data.py)")
    parser.add_argument("--events", type=Path, help="private human events CSV in the gt_events.csv format")
    parser.add_argument("--speaker-map", type=Path, help="private CSV source_id,speaker_key joining new and SC02 IDs")
    parser.add_argument("--register", type=Path, help="collector register.csv for D071 main takes")
    parser.add_argument("--config", type=Path, default=CONFIG, help="private locked YAML for the real run")
    parser.add_argument("--out", required=True, type=Path, help="new private output directory")
    args = parser.parse_args(argv)
    if args.manifest and not args.events:
        parser.error("a real run needs --manifest and --events")
    if args.smoke and (args.events or args.speaker_map):
        parser.error("--smoke uses invented data only")
    if args.out.exists():
        parser.error("--out must be a new directory")
    config = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    spec = yaml.safe_load(THRESHOLDS.read_text(encoding="utf-8"))["criteria"]["S3"]
    inputs = {"thresholds_sha256": sha256_file(THRESHOLDS)}
    if args.smoke:
        config = config | SMOKE
        clips, extra = examples(config), {"lexical_events_left_out": 0}
    else:
        mapping = load_speaker_map(args.speaker_map) if args.speaker_map else {}
        register = read_register(args.register) if args.register else {}
        clips, extra = load_clips(args.manifest, args.events, spec["filler_tokens"], mapping, register=register)
        if args.register:
            inputs["register_sha256"] = sha256_file(args.register)
        inputs |= {"manifest_sha256": sha256_file(args.manifest), "events_sha256": sha256_file(args.events)}
        if args.speaker_map:
            inputs["speaker_map"] = {"sha256": sha256_file(args.speaker_map), "merged_ids": len(mapping)}
    if len({clip.speaker for clip in clips}) < 3:
        parser.error("speaker-disjoint evaluation needs at least 3 speakers")
    rows, fits, info = run(clips, spec, config)
    info |= extra
    results = evaluate(rows, config)
    decision = decide(results, rows, config)
    cost = costs(rows, fits, info)
    report = {"dataset": "synthetic" if args.smoke else "labelled", "experiment": config["version"],
              "config_sha256": params_hash(config), "inputs": inputs, "info": info,
              "versions": {name: version(name) for name in ("scikit-learn", "lightgbm", "numpy", "pandas")},
              "results": results, "decision": decision, "costs": cost}
    args.out.mkdir(parents=True)
    rows.assign(predicted=rows["predicted"].map(str)).to_csv(args.out / "clip_events.csv", index=False)
    atomic_json(args.out / "folds.json", fits)
    atomic_json(args.out / "report.json", report)
    (args.out / "comparison.md").write_text(markdown(results, decision, cost, info, synthetic=args.smoke), encoding="utf-8")
    print(f"Saved {report['dataset']} S3 comparison for {len(clips)} clips: {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
