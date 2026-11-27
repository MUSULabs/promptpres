# Local N1/N2 model experiments (and the S3 detector next door)

D-069 preparation for the experiment in [the protocol](../EXPERIMENT_PROTOCOL_V1.md), extended by D-071 to compare more models and say why one is chosen. The smoke runs use invented labels, features and audio and mark all release gates `synthetic_only`. **No smoke number is a result or says anything about real accuracy.**

## Models compared (D-071)

| Task | Baselines (not candidates) | Learned candidates |
|---|---|---|
| N1 function | `majority`, `heuristic` (rule of protocol §7) | `logistic`, `random_forest`, `svm` (RBF), `lightgbm`; ablation `lightgbm_position` (hand position only) |
| N2 direction | `heuristic` (legacy v0 yaw/pitch rule) | `logistic`, `random_forest`, `lightgbm`, each `_head` (head pose only) and `_head_eye` (head + eye) |
| S3 filled pauses | `transcript_rule` (worker S3 rule on the transcript), `transcript_acoustic_rule` (plus its acoustic layer, when VAD files exist) | `logistic`, `random_forest`, `lightgbm` on audio features ([../s3/](../s3/)) |

Every learned model uses class weights and the same nested leave-one-speaker-out split: the outer fold holds one whole speaker out, inner GroupKFold by speaker tunes the grid in `experiment-v1.yaml`. Every model is timed on one CPU thread and its pickled size is stored per fold (`folds.json`: `fit_s`, `predict_s`, `test_windows`, `model_bytes`). SVM scores come from `decision_function` through a softmax; the inner-fold calibration then treats them like the other models.

### Why chosen / why not chosen

`comparison.md` (and `comparison.json`) has one table per task: macro-F1 with the speaker-cluster 95% interval for natural takes, scripted takes and all takes, the paired interval against the rule, per-class F1, confusion matrices, prediction time per 1000 windows and median model size. The rule that picks the model is fixed in `selection` before any real result:

1. a candidate must beat the rule: the lower bound of the paired 95% interval of (model - rule) macro-F1 is above 0 on natural takes **and** on all takes;
2. among those, the highest natural macro-F1 is the best;
3. a candidate whose paired interval of (best - candidate) on natural takes includes 0 is tied with it, and the simplest tied model is chosen (`simplicity_order`, then fewer feature groups).

Every other model gets one plain reason (does not beat the rule / worse than the best with the interval / tied but more complex) plus its weakest class. If no candidate passes, nothing is chosen. The deployment gate (protocol §9) is still reported separately per model.

Natural and scripted takes are always reported separately (`all`, `natural`, `scripted` in `report.json`; for SC02 "scripted" = induced scenarios S02-S12, for the new recordings = takes with on-screen prompts).

### One speaker key per person

New recordings use new IDs (N01-N15) even for people already in SC02. Pass a private CSV `source_id,speaker_key` (for example `N07,P05`) with `--speaker-map`; IDs not listed are their own key, and every split groups by that key so one person never sits on both sides. Results store only the map's SHA-256 and how many IDs it merged. Keep the map outside git.

## Verify the experiment before labelling finishes

Run from the repository root in the Python environment used by the feature extractor.

```powershell
python -m pip install -r research/model/requirements.txt
python -m research.model --smoke --out data/research/model-smoke
python -m research.s3 --smoke --out data/research/s3-smoke
python -m pytest research/tests/test_model_experiment.py research/tests/test_s3_detector.py research/tests/test_agreement_report.py -q
```

The N1/N2 smoke takes about half a minute and the S3 smoke under a minute on the dev laptop. The N1/N2 smoke adds noise and speaker offsets to the invented features (`synthetic_*` keys) so the table shows models that differ; a real run never reads those keys.

## Run after the team locks GOLD

1. Finish the pilot and lock the manual. The custodian can read the three native ZIP exports in one run as shown below. Keep independent GOLD records and create separate consensus records. Run the GOLD agreement report on the independent records; the model runner checks consensus class coverage.
2. Freeze a private copy of `experiment-v1.yaml`. Set `manual_version` to the final version and record any class merges approved after the pilot in `label_map`. If the team uses the D-069 sampling fallback, remove S12 and then S09 from `gold_scenarios` to match the decision. Set the per-class F1 floor and clip error limits only from the approved decision record. A missing limit leaves that check pending. The default reports argmax results, and an approved `minimum_coverage` also enables inner-fold probability calibration and abstention.
3. Use the custodian GOLD manifest in the same format as [the manifest template](../manifests/pilot_manifest_TEMPLATE.csv), both independent JSONL files and the consensus JSONL, and the existing feature tables and their metadata. If the labels are stored in more files, list all of them after `--labels`.

```powershell
python -m research.pilot_intake A1_pilot_N1N2.zip A2_pilot_N1N2.zip A3_pilot_N1N2.zip --manifest <private-pilot.csv> --out data/research/pilot
python -m research.agreement_report <independent-A.jsonl> <independent-B.jsonl> --manifest <private-gold.csv> --stage gold --out data/research/gold-agreement
python -m research.model --manifest <private-gold.csv> --labels <independent-A.jsonl> <independent-B.jsonl> <consensus.jsonl> --features data/research_features/v2.0.0 --config <private-locked.yaml> --speaker-map <private-speaker-map.csv> --out data/research/model-gold-v1
```

A real run with the RBF SVM is the slowest part (many inner fits on about ten thousand windows); run it in the background.

The runner validates provenance, requires two independent raters per clip and layer, and evaluates only from consensus spans. It separates whole speakers in the outer and inner folds. Each outer fold uses the full learned model to select one of the configured window widths on its inner folds. Every model and baseline uses that width on the same held-out clips and windows. Windows whose GOLD spans include ambiguity, or lack a strict majority label, are counted separately from the primary metrics. Fold-local preprocessing fits only to training speakers. The manifest's scenario is used for the natural and scripted report split. Estimators receive a fixed list of feature columns.

`report.json` contains class coverage, confusion, macro-F1 with speaker-cluster intervals, class and speaker results, and clip comparisons. For N2, each `<family>_head_eye.window` within each cohort includes `delta_vs_head_only` (against the same family's `_head` model) and its paired 95% interval. Onset matches use the protocol tolerance. Clip summaries compare raw consensus spans with nearest-window predictions on the same reviewed time, excluding ambiguous spans. Event metrics are omitted when their target class is merged with another. `folds.json` records the chosen settings and training speakers per held-out fold. `predictions.csv` holds the window predictions and distinguishes abstention from the observed `UNOBSERVABLE` class. Keep actual inputs and outputs in private storage or the ignored `data/` folder.

The runner reports whether the configured checks pass on both the pooled and natural subsets. Actual evidence and the release decision remain separate from the smoke run. A layer with inadequate class coverage is reported descriptively.

## S3 filled-pause detector (`research/s3/`)

D-071 trains a filled-pause detector from audio features and compares it with the current transcript rule. It does not change `worker/` or `config/thresholds-v0.yaml`; the rule baselines call the worker's own functions with the thresholds file as it is.

1. Candidate windows: 0.3 s windows every 0.1 s, skipping windows more than 25 dB below the clip's median voiced level.
2. Features per window (`audio.py`, numpy only): 13 MFCC means and spreads (clip mean removed), level relative to the clip, voiced fraction, pitch in semitones relative to the clip's median pitch (mean, spread, slope), zero-crossing rate, spectral flatness and centroid, how fast the MFCCs change, and two durations: the steady voiced stretch and the voiced stretch around the window centre.
3. A window is a filler window when more than half of it lies inside a human filler event. Windows above the chosen probability join into events (gap <= 0.3 s, length >= 0.2 s).
4. Leave one speaker out; inner GroupKFold by speaker picks the hyperparameters and the probability threshold by event F1.
5. Events are matched one-to-one to human events by start time within +/- 0.5 s (`eval.stats.match_events`). The report gives precision, recall, F1 with a speaker-cluster interval, the paired interval against the transcript rule, false alarms per clip and per minute, count error per clip and per minute, time per audio minute and model size, for natural, scripted and all takes, and the same why-chosen rule as above (`s3-experiment-v1.yaml` `selection`).

The target is filled pauses only (เอ่อ, อ่า, อืม, เอิ่ม, uh, um and lengthened spellings). Contextual verbal tics such as แบบว่า are words, not sounds an audio detector should find; they are counted in the report and left out.

Real run (all files private, outside git):

```powershell
python -m research.s3 --manifest <private-s3-clips.csv> --events <private-gt_events.csv> --speaker-map <private-speaker-map.csv> --config <private-locked-s3.yaml> --out data/research/s3-v1
```

The manifest format is in `research/s3/data.py` (clip ID, speaker ID, `take` natural or scripted, the worker's `audio.wav`, `transcript.json` and optional `vad.json`). Human events use the [`gt_events.csv` template](../../eval/templates/gt_events.csv); every clip needs at least one S3 row (empty times = checked, no filler). Team (G09) clips are refused.
