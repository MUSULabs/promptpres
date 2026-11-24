# Local N1/N2 model experiments

D-069 preparation for the experiment in [the protocol](../EXPERIMENT_PROTOCOL_V1.md). The smoke test uses invented labels and features and marks all release gates `synthetic_only`.

## Verify the experiment before labelling finishes

Run from the repository root in the Python environment used by the feature extractor.

```powershell
python -m pip install -r research/model/requirements.txt
python -m research.model --smoke --out data/research/model-smoke
python -m pytest research/tests/test_model_experiment.py research/tests/test_agreement_report.py -q
```

## Run after the team locks GOLD

1. Finish the pilot and lock the manual. The custodian can read the three native ZIP exports in one run as shown below. Keep independent GOLD records and create separate consensus records. Run the GOLD agreement report on the independent records; the model runner checks consensus class coverage.
2. Freeze a private copy of `experiment-v1.yaml`. Set `manual_version` to the final version and record any class merges approved after the pilot in `label_map`. If the team uses the D-069 sampling fallback, remove S12 and then S09 from `gold_scenarios` to match the decision. Set the per-class F1 floor and clip error limits only from the approved decision record. A missing limit leaves that check pending. The default reports argmax results, and an approved `minimum_coverage` also enables inner-fold probability calibration and abstention.
3. Use the custodian GOLD manifest in the same format as [the manifest template](../manifests/pilot_manifest_TEMPLATE.csv), both independent JSONL files and the consensus JSONL, and the existing feature tables and their metadata. If the labels are stored in more files, list all of them after `--labels`.

```powershell
python -m research.pilot_intake A1_pilot_N1N2.zip A2_pilot_N1N2.zip A3_pilot_N1N2.zip --manifest <private-pilot.csv> --out data/research/pilot
python -m research.agreement_report <independent-A.jsonl> <independent-B.jsonl> --manifest <private-gold.csv> --stage gold --out data/research/gold-agreement
python -m research.model --manifest <private-gold.csv> --labels <independent-A.jsonl> <independent-B.jsonl> <consensus.jsonl> --features data/research_features/v2.0.0 --config <private-locked.yaml> --out data/research/model-gold-v1
```

The runner validates provenance, requires two independent raters per clip and layer, and evaluates only from consensus spans. It separates whole speakers in the outer and inner folds. Each outer fold uses the full learned model to select one of the configured window widths on its inner folds. Every model and baseline uses that width on the same held-out clips and windows. Windows whose GOLD spans include ambiguity, or lack a strict majority label, are counted separately from the primary metrics. Fold-local preprocessing fits only to training speakers. The manifest's scenario is used for the natural and induced report split. Estimators receive a fixed list of feature columns.

`report.json` contains class coverage, confusion, macro-F1 with speaker-cluster intervals, class and speaker results, and clip comparisons. For N2, `lightgbm_head_eye.window` metrics within each cohort include `delta_vs_head_only` and its paired 95% interval. Onset matches use the protocol tolerance. Clip summaries compare raw consensus spans with nearest-window predictions on the same reviewed time, excluding ambiguous spans. Event metrics are omitted when their target class is merged with another. `folds.json` records the chosen settings and training speakers per held-out fold. `predictions.csv` holds the window predictions and distinguishes abstention from the observed `UNOBSERVABLE` class. Keep actual inputs and outputs in private storage or the ignored `data/` folder.

The runner reports whether the configured checks pass on both the pooled and natural subsets. Actual evidence and the release decision remain separate from the smoke run. A layer with inadequate class coverage is reported descriptively.
