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
from .d071 import load_d071
from .experiment import run_layer
from .report import class_coverage, layer_report
from .speakers import load_speaker_map, merge_speakers
from .synthetic import examples
from .windows import load_gold

CONFIG = Path(__file__).with_name("experiment-v1.yaml")


def run(config: dict, clips: list, *, synthetic: bool) -> tuple[dict, list[dict], pd.DataFrame]:
    report, folds, predictions = {}, [], []
    primary = [c for c in clips if c.collection == "D071"]
    for layer in LAYERS:
        coverage = class_coverage(primary or clips, layer, config)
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


def main(argv=None) -> int:  # noqa: C901, PLR0912, PLR0915 (CLI entry: one branch per option, read top to bottom)
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--smoke", action="store_true", help="invented data only")
    mode.add_argument("--manifest", type=Path, help="private manifest for GOLD items")
    mode.add_argument("--d071-manifest", type=Path, help="private selected N01–N30 visual takes")
    parser.add_argument("--register", type=Path, help="field intake register.csv alongside drafts/")
    parser.add_argument("--cue-reviews", nargs="+", type=Path, default=[], help="human-reviewed scripted visual JSONLs")
    parser.add_argument("--auto-reviews", nargs="+", type=Path, default=[],
                        help="human-reviewed auto-label JSONLs for T0 or SC02 clips (D-076)")
    parser.add_argument("--auto-drafts", nargs="+", type=Path, default=[],
                        help="the frozen auto-label draft JSONLs those reviews checked")
    parser.add_argument("--sc02-manifest", type=Path, help="selected rows of the screened supplement")
    parser.add_argument("--sc02-features", type=Path, help="supplement feature directory if stored separately")
    parser.add_argument("--labels", nargs="+", type=Path, help="private independent and consensus JSONL records")
    parser.add_argument("--features", type=Path, help="private directory of extractor v2 Parquets and metadata")
    parser.add_argument("--config", type=Path, default=CONFIG, help="private locked YAML for GOLD runs")
    parser.add_argument("--speaker-map", type=Path, help="private CSV source_id,speaker_key joining new and SC02 IDs")
    parser.add_argument("--out", required=True, type=Path, help="new private output directory")
    args = parser.parse_args(argv)
    if not args.smoke and not args.features:
        parser.error("a real run needs --features")
    if args.manifest and not args.labels:
        parser.error("GOLD needs --manifest, --labels and --features")
    if bool(args.auto_reviews) != bool(args.auto_drafts):
        parser.error("--auto-reviews and --auto-drafts go together")
    if args.smoke and (args.labels or args.features):
        parser.error("--smoke uses invented data only")
    if args.d071_manifest and not (args.register and args.speaker_map):
        parser.error("--d071-manifest needs --register and --speaker-map")
    if not args.d071_manifest and (args.register or args.cue_reviews or args.auto_reviews or args.sc02_manifest
                                   or args.sc02_features):
        parser.error("field input options require --d071-manifest")
    if args.sc02_features and not args.sc02_manifest:
        parser.error("--sc02-features requires --sc02-manifest")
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
    elif args.d071_manifest:
        args.labels = args.labels or []  # every clip may come from cue or auto-label reviews
        mapping = load_speaker_map(args.speaker_map)
        clips, feature_hash, cue_summary = load_d071(
            args.d071_manifest, args.labels, args.features, config, register_path=args.register,
            reviews=args.cue_reviews + args.auto_reviews, mapping=mapping, sc02_manifest=args.sc02_manifest,
            sc02_features=args.sc02_features, auto_drafts=args.auto_drafts)
        landmarks = cue_summary.pop("landmark_models")
        inputs = {"feature_set_sha256": feature_hash, "landmark_models": landmarks,
                  "manifest_sha256": sha256_file(args.d071_manifest),
                  "visual_cue_review": cue_summary,
                  "register_sha256": sha256_file(args.register), "speaker_map_sha256": sha256_file(args.speaker_map),
                  "label_files_sha256": [sha256_file(p) for p in args.labels],
                  "cue_reviews_sha256": [sha256_file(p) for p in args.cue_reviews],
                  "auto_reviews_sha256": [sha256_file(p) for p in args.auto_reviews],
                  "auto_drafts_sha256": [sha256_file(p) for p in args.auto_drafts]}
        if args.sc02_manifest:
            inputs["sc02_manifest_sha256"] = sha256_file(args.sc02_manifest)
    else:
        if str(config.get("protocol_version", "")).startswith("D071"):
            parser.error("use --d071-manifest with a D071 config")
        clips, feature_hash = load_gold(args.manifest, args.labels, args.features, config)
        inputs = {"feature_set_sha256": feature_hash, "manifest_sha256": sha256_file(args.manifest),
                  "label_files_sha256": [sha256_file(path) for path in args.labels]}
    if args.speaker_map and not args.d071_manifest:
        mapping = load_speaker_map(args.speaker_map)
        clips = merge_speakers(clips, mapping)
        inputs["speaker_map"] = {"sha256": sha256_file(args.speaker_map), "merged_ids": len(mapping)}
    result, folds, predictions = run(config, clips, synthetic=args.smoke)
    comparison = compare_layers(result, predictions, folds, config)
    dataset = "synthetic" if args.smoke else ("d071" if args.d071_manifest else "gold")
    report = {"dataset": dataset, "protocol": config["protocol_version"],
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
