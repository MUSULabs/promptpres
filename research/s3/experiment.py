"""S3 filled-pause detectors with whole speakers held out, compared with the current transcript rule.

1. Every clip is cut into candidate windows (research/s3/audio.py). A window is a filler window when more
   than `label_overlap` of it lies inside a human filler event.
2. Outer loop: leave one speaker out. Inner loop: GroupKFold by speaker on the training speakers chooses
   the hyperparameters and the probability threshold that give the best event F1 on out-of-fold windows.
3. Windows at or above the threshold are joined into events (gap <= merge_gap_s, length >= min_event_s).
4. Events are matched one-to-one to human events by start time within +/- tolerance_s (eval.stats.match_events).
The rules (current S3 transcript rule, and the same plus its acoustic layer) need no training and run on
every clip as they do in the worker.
"""
from __future__ import annotations

import pickle
import time
from hashlib import sha256

import numpy as np
import pandas as pd
from sklearn.model_selection import GroupKFold

from eval.stats import match_events
from research.model.experiment import grid, make_estimator
from worker.extract.fillers import acoustic_candidates, nonlexical_fillers

from .audio import candidate_windows, feature_columns

LEARNED = ("logistic", "random_forest", "lightgbm")
RULES = ("transcript_rule", "transcript_acoustic_rule")
LAYER = "S3"


def window_table(clips, cfg: dict) -> tuple[pd.DataFrame, float]:
    """All candidate windows with labels; also returns feature seconds per minute of audio."""
    tables, seconds, minutes = [], 0.0, 0.0
    for clip in clips:
        if clip.rate != cfg["sample_rate"]:
            raise ValueError(f"{clip.key}: audio must be {cfg['sample_rate']} Hz")
        started = time.perf_counter()
        table = candidate_windows(clip.samples, clip.rate, cfg)
        seconds += time.perf_counter() - started
        minutes += len(clip.samples) / clip.rate / 60
        if table.empty:
            continue
        inside = np.zeros(len(table))
        for start, end in clip.events:
            inside += np.clip(np.minimum(table["end_s"], end) - np.maximum(table["start_s"], start), 0, None)
        tables.append(table.assign(clip=clip.key, speaker=clip.speaker, natural=clip.natural,
                                   label=(inside > cfg["label_overlap"] * cfg["window_s"]).astype(int)))
    return pd.concat(tables, ignore_index=True), seconds / max(minutes, 1e-9)


def events_from_windows(windows: pd.DataFrame, positive: np.ndarray, cfg: dict) -> list[tuple[float, float]]:
    events = []
    for start, end in windows.loc[positive, ["start_s", "end_s"]].sort_values("start_s").itertuples(index=False):
        if events and start - events[-1][1] <= cfg["merge_gap_s"]:
            events[-1] = (events[-1][0], max(events[-1][1], end))
        else:
            events.append((start, end))
    return [(round(a, 3), round(b, 3)) for a, b in events if b - a >= cfg["min_event_s"]]


def score_clip(predicted: list[tuple], gold: list[tuple], cfg: dict) -> dict:
    tp, fp, fn, _ = match_events([a for a, _ in predicted], [a for a, _ in gold], cfg["tolerance_s"])
    return {"tp": tp, "fp": fp, "fn": fn, "n_pred": len(predicted), "n_gold": len(gold)}


def _f1(tp: int, fp: int, fn: int) -> float:
    return 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else 0.0


def _events_by_clip(windows: pd.DataFrame, probability: np.ndarray, threshold: float, cfg: dict) -> dict:
    out = {}
    for key, index in windows.groupby("clip").indices.items():
        part = windows.iloc[index]
        out[key] = events_from_windows(part.reset_index(drop=True), probability[index] >= threshold, cfg)
    return out


def _event_f1(windows: pd.DataFrame, probability: np.ndarray, threshold: float, clips: list, cfg: dict) -> float:
    found = _events_by_clip(windows, probability, threshold, cfg)
    totals = np.zeros(3, dtype=int)
    for clip in clips:
        row = score_clip(found.get(clip.key, []), clip.events, cfg)
        totals += [row["tp"], row["fp"], row["fn"]]
    return _f1(*totals)


def _fit(name: str, params: dict, train: pd.DataFrame, cfg: dict):
    model = make_estimator(name, params, cfg)
    model.fit(train[feature_columns(train)], train["label"])
    return model


def _positive(model, data: pd.DataFrame) -> np.ndarray:
    return model.predict_proba(data[feature_columns(data)])[:, list(model.classes_).index(1)]


def _tune(name: str, train: pd.DataFrame, clips: list, cfg: dict) -> tuple[float, dict, float]:
    speakers = train["speaker"].nunique()
    splits = list(GroupKFold(n_splits=min(cfg["inner_folds"], speakers)).split(train, groups=train["speaker"]))
    best = None
    for params in grid(name, LAYER, cfg):
        oof = np.zeros(len(train))
        for fit, valid in splits:
            if train.iloc[fit]["label"].nunique() < 2:
                raise ValueError("An inner training split has no filler windows; check speaker coverage")
            oof[valid] = _positive(_fit(name, params, train.iloc[fit], cfg), train.iloc[valid])
        for threshold in cfg["decision_thresholds"]:
            score = _event_f1(train, oof, threshold, clips, cfg)
            if best is None or score > best[0]:
                best = (score, params, threshold)
    return best


def rule_events(clip, spec: dict, *, acoustic: bool) -> list[tuple[float, float]]:
    """The worker's S3 rule on this clip: transcript filled pauses, optionally plus its acoustic layer."""
    text = nonlexical_fillers(clip.words, spec)
    found = [(e["start_s"], e["end_s"]) for e in text]
    if acoustic:
        found += [(e["start_s"], e["end_s"]) for e in
                  acoustic_candidates(clip.samples, clip.rate, clip.segments, clip.words, text, spec)]
    return sorted(found)


def _clip_row(model: str, clip, predicted: list, cfg: dict) -> dict:
    return {"model": model, "clip": clip.key, "speaker": clip.speaker, "natural": clip.natural,
            "speech_mode": clip.speech_mode or ("natural" if clip.natural else "scripted"),
            "minutes": len(clip.samples) / clip.rate / 60, **score_clip(predicted, clip.events, cfg),
            "predicted": predicted}


def run_rules(clips, spec: dict, cfg: dict) -> tuple[list[dict], list[dict]]:
    rows, costs = [], []
    use_acoustic = all(clip.segments for clip in clips)
    nonlexical_fillers([{"word": "um", "start_s": 0.0, "end_s": 0.1}], spec)  # load the tokenizer before timing
    for name in RULES if use_acoustic else RULES[:1]:
        started = time.perf_counter()
        for clip in clips:
            rows.append(_clip_row(name, clip, rule_events(clip, spec, acoustic=name != "transcript_rule"), cfg))
        costs.append({"model": name, "predict_s": time.perf_counter() - started, "model_bytes": 0})
    return rows, costs


def _outer_fold(table: pd.DataFrame, clips: list, speaker: str, cfg: dict, primary: list) -> tuple[list[dict], list[dict]]:
    train = table[table["speaker"] != speaker]
    test_clips = [clip for clip in primary if clip.speaker == speaker]
    test = table[table["clip"].isin([clip.key for clip in test_clips])]
    train_clips = [clip for clip in clips if clip.speaker != speaker]
    rows, fits = [], []
    for name in LEARNED:
        score, params, threshold = _tune(name, train, train_clips, cfg)
        started = time.perf_counter()
        model = _fit(name, params, train, cfg)
        fitted = time.perf_counter()
        probability = _positive(model, test) if len(test) else np.zeros(0)
        predict_s = time.perf_counter() - fitted
        found = _events_by_clip(test, probability, threshold, cfg) if len(test) else {}
        rows += [_clip_row(name, clip, found.get(clip.key, []), cfg) for clip in test_clips]
        blob = pickle.dumps(model, protocol=5)
        fits.append({"model": name, "speaker": speaker, "params": params, "threshold": threshold,
                     "inner_event_f1": score, "training_speakers": sorted(train["speaker"].unique()),
                     "model_sha256": sha256(blob).hexdigest(), "model_bytes": len(blob), "fit_s": fitted - started,
                     "predict_s": predict_s, "test_windows": len(test)})
    return rows, fits


def run(clips, spec: dict, cfg: dict) -> tuple[pd.DataFrame, list[dict], dict]:
    table, feature_s_per_min = window_table(clips, cfg)
    if table["label"].sum() == 0:
        raise ValueError("No candidate window overlaps a human filler event")
    primary = [clip for clip in clips if clip.field] or clips
    rows, rule_costs = run_rules(primary, spec, cfg)
    fits = []
    for speaker in sorted({clip.speaker for clip in primary}):
        fold_rows, fold_fits = _outer_fold(table, clips, speaker, cfg, primary)
        rows += fold_rows
        fits += fold_fits
    info = {"windows": len(table), "filler_windows": int(table["label"].sum()),
            "feature_s_per_audio_min": feature_s_per_min, "rule_costs": rule_costs}
    return pd.DataFrame(rows), fits, info
