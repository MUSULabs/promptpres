"""Run a synthetic smoke or evaluate the locked, private GOLD dataset locally."""
from __future__ import annotations

import argparse
from importlib.metadata import version
from pathlib import Path

import pandas as pd
import yaml

from promptpres_shared.json_files import atomic_json
from research.agreement_report import LAYERS
from research.features.provenance import params_hash, sha256_file

from .compare import compare_layers, markdown
from .experiment import run_layer
from .report import class_coverage, layer_report
from .speakers import load_speaker_map, merge_speakers
from .synthetic import examples
from .windows import load_gold

CONFIG = Path(__file__).with_name("experiment-v1.yaml")


def run(config: dict, clips: list, *, synthetic: bool) -> tuple[dict, list[dict], pd.DataFrame]:
    report, folds, predictions = {}, [], []
    for layer in LAYERS:
        coverage = class_coverage(clips, layer, config)
        short = [name for name, row in coverage.items() if row["speakers"] < config["min_speakers_per_class"]]
        if short:
            report[layer] = {"status": "descriptive_only", "coverage": coverage, "low_coverage_classes": short}
            continue
        rows, runs = run_layer(clips, layer, config)
        report[layer] = {"status": "evaluated", "coverage": coverage,
                         "models": layer_report(rows, clips, layer, config, synthetic=synthetic)}
        predictions.append(rows)
        folds.extend(runs)
    return report, folds, pd.concat(predictions, ignore_index=True) if predictions else pd.DataFrame()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--smoke", action="store_true", help="invented data only")
    mode.add_argument("--manifest", type=Path, help="private manifest for GOLD items")
    parser.add_argument("--labels", nargs="+", type=Path, help="private independent and consensus JSONL records")
    parser.add_argument("--features", type=Path, help="private directory of extractor v2 Parquets and metadata")
    parser.add_argument("--config", type=Path, default=CONFIG, help="private locked YAML for GOLD runs")
    parser.add_argument("--speaker-map", type=Path, help="private CSV source_id,speaker_key joining new and SC02 IDs")
    parser.add_argument("--out", required=True, type=Path, help="new private output directory")
    args = parser.parse_args(argv)
    if not args.smoke and not (args.labels and args.features):
        parser.error("GOLD needs --manifest, --labels and --features")
    if args.smoke and (args.labels or args.features):
        parser.error("--smoke uses invented data only")
    if args.out.exists():
        parser.error("--out must be a new directory")
    config = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    if args.smoke:
        config = config | {"primary_speakers": 6, "inner_folds": 3, "bootstrap_replicates": 80,
                           "logistic_c": [1.0], "tree_leaves": [7], "tree_min_child_samples": [4],
                           "tree_estimators": 8, "minimum_coverage": 0.8, "forest_estimators": 20,
                           "forest_min_samples_leaf": [4], "svm_c": [1.0], "synthetic_noise": 3.0,
                           "synthetic_speaker_shift": 0.6, "synthetic_rule_noise": 0.3}
        clips = examples(config)
        inputs = {"feature_set_sha256": "synthetic"}
    else:
        clips, feature_hash = load_gold(args.manifest, args.labels, args.features, config)
        inputs = {"feature_set_sha256": feature_hash, "manifest_sha256": sha256_file(args.manifest),
                  "label_files_sha256": [sha256_file(path) for path in args.labels]}
    if args.speaker_map:
        mapping = load_speaker_map(args.speaker_map)
        clips = merge_speakers(clips, mapping)
        inputs["speaker_map"] = {"sha256": sha256_file(args.speaker_map), "merged_ids": len(mapping)}
    result, folds, predictions = run(config, clips, synthetic=args.smoke)
    comparison = compare_layers(result, predictions, folds, config)
    report = {"dataset": "synthetic" if args.smoke else "gold", "protocol": config["protocol_version"],
              "manual": config["manual_version"], "config_sha256": params_hash(config),
              "versions": {name: version(name) for name in ("scikit-learn", "lightgbm", "numpy", "pandas")},
              "inputs": inputs, "layers": result}
    args.out.mkdir(parents=True)
    predictions.to_csv(args.out / "predictions.csv", index=False)
    atomic_json(args.out / "folds.json", folds)
    atomic_json(args.out / "report.json", report)
    atomic_json(args.out / "comparison.json", comparison)
    (args.out / "comparison.md").write_text(markdown(result, comparison, config, synthetic=args.smoke), encoding="utf-8")
    print(f"Saved {report['dataset']} results for {len(result)} layers: {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
