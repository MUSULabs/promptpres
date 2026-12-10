"""Pick a few more SC02 clips that add behaviour the training set lacks (D-086, custodian tool).

D-076 closed SC02 at 60 clips (PV01 15 + SV01 45). Most of them show the same thing: holding paper, reading
from it, hands at rest. D-086 (10 Dec 2026) adds at most 12 more SC02 clips, picked because they are
*different*, so the owner's extra review time buys classes that are rare in the training data (gesturing
hands, hand adaptors, looking at the camera or elsewhere). The new set is SV02, reviewed like SV01.

Stages (from the repository root; everything is local and written outside git):

    python -m research.sc02_extra candidates   # unused clips that pass screening      -> candidates.csv
    python -m research.autolabel propose --proposer <v2/proposer> --sc02-manifest <out>/candidates.csv \
        --sc02-features data/research_features/v2.0.0 --speaker-map <id_map.csv> --out <out>/candidates_draft.jsonl
    python -m research.sc02_extra score        # how different each candidate is         -> ranking.csv, ranking.md
    python -m research.sc02_extra sheets       # sample frames per shortlisted clip      -> sheets/<clip>.jpg
    python -m research.sc02_extra cut          # picks.csv -> masked SV02 files, sc02_set_v2.csv, sc02_runner_v2.csv
    python -m research.sc02_extra prune        # at the lock: keep PV01 + reviewed rows  -> sc02_runner_v2_locked.csv

`cut` runs once: it stops if sc02_set_v2.csv or sc02_runner_v2.csv already exists, because a second run with
other picks would hand out new blind ids while an existing masked/SV02-NN.mp4 still holds the old clip. To redo
it, move sc02_extra/masked, sc02_set_v2.csv, the SV02 drafts and sc02_runner_v2.csv aside first.

Candidates: the 15 non-team speakers only, never a pilot (PV01), SV01 or rater (eval_clips_sc02.yaml) clip,
never S01 (on 10 Dec 2026 every speaker's S01 clip is already a PV01 or SV01 item and the runner takes each source
clip once; the reason is written without checking that again), and only clips that
pass all three screening checks of research/screen_sc02.py on the full clip.

"Different" is measured before any person labels these clips, from two things that already exist:
  - the frozen proposer v2 (inference only, leave-one-speaker-out through id_map.csv): share of each clip's
    time it would draft as each class. Each class is weighted by how rare it is in the drafts of the clips
    already in use (SV01 + PV01 + D071 T0): weight = -ln(share), REST_OR_HOLD / NOTES weigh little,
    ADAPTOR / OTHER weigh most, UNOBSERVABLE weighs 0 (it teaches nothing about behaviour).
  - two plain feature signals that do not depend on the proposer: hand motion (median wrist speed while
    both wrists are seen) and head-turn spread (10-90 percentile range of yaw), each as a percentile among
    the candidates.
score = 0.5 x (N1 weighted share + N2 weighted share) / max + 0.25 x hand-motion pct + 0.25 x head-turn pct.
The proposer is weak on the rare classes (ADAPTOR F1 0.30, OTHER 0.36), so the score only builds a
shortlist; Claude then looks at a contact sheet of each shortlisted clip (8 evenly spaced times are asked for;
ffmpeg's fps filter usually returns 7) and keeps a clip only if it looks different from "reading a held paper
and standing still". This is the one exception to LABEL_PROVENANCE_V1 rule (1), approved by the owner on
10 Dec 2026 (D-086): SC02 frames only (SC02 consent and D-069 item 8), to pick clips, never to make or check
labels. No D-071 video or frame is touched.
"""
from __future__ import annotations

import argparse
import json
import math
import random
import subprocess
from collections import Counter, defaultdict
from pathlib import Path

import pandas as pd
import yaml

from research import make_masked_media as mm
from research import screen_sc02 as sc
from research.validate_labels import load_records

REPO = mm.REPO
VAULT = mm.VAULT
PRIVATE = VAULT / "Data" / "Research_Private" / "D071"
DEFAULT_OUT = PRIVATE / "sc02_extra"
DEFAULT_SCREEN = PRIVATE / "sc02_set"
DEFAULT_DRAFTS = PRIVATE / "autolabel" / "v2" / "drafts"
DEFAULT_RUNNER_V1 = PRIVATE / "sc02_final" / "sc02_runner_v1.csv"
DEFAULT_REVIEWS = PRIVATE / "autolabel" / "v2" / "reviews"
DEFAULT_EVAL = REPO / "config" / "eval_clips_sc02.yaml"

BLIND_PREFIX = "SV02"
DEFAULT_SEED = 20261210
MAX_PICKS = 12
MAX_PER_SPEAKER = 2
SHORTLIST = 25
REVIEWED_SETS = ("SV01", "SV02")   # owner-reviewed supplement; PV01 keeps the three-rater consensus
SHEET_FRAMES, SHEET_W = 8, 320
LAYERS = ("N1_function", "N2_direction")
NO_INFO = {"UNOBSERVABLE"}
MIN_SHARE = 0.005     # floor so a class never seen in the reference set does not get an infinite weight


class ExtraError(Exception):
    """The set cannot be built as asked; nothing further is written."""


# ---------------------------------------------------------------- pure parts (tested)

def eligible(metrics: pd.DataFrame, pilot: set[str], used: set[str], rater: set[str]) -> pd.DataFrame:
    """Rows of the screening table that may become SV02 candidates, with the reason the others may not."""
    judged = sc.judge(metrics, pilot, {})
    why = []
    for r in judged.to_dict("records"):
        if not r["primary"]:
            why.append("team speaker")
        elif r["clip_id"] in pilot:
            why.append("pilot (PV01)")
        elif r["clip_id"] in used:
            why.append("already in SV01")
        elif r["clip_id"] in rater:
            why.append("rater clip (6-criteria evaluation)")
        elif r["scenario"] == sc.NATURAL:
            why.append("S01 already used for this speaker")
        elif not r["usable"]:
            why.append("fails " + ", ".join(n for n in ("n1", "n2", "audio") if not r[f"{n}_ok"]))
        else:
            why.append("")
    judged["exclusion"] = why
    return judged


def class_weights(shares: dict[str, float]) -> dict[str, float]:
    """-ln(share) of each class in the reference drafts; classes that carry no behaviour weigh 0."""
    return {c: 0.0 if c in NO_INFO else -math.log(max(s, MIN_SHARE)) for c, s in shares.items()}


def label_shares(records: list[dict]) -> dict[str, dict[str, Counter]]:
    """clip -> layer -> seconds per drafted class."""
    out: dict[str, dict[str, Counter]] = defaultdict(lambda: defaultdict(Counter))
    for r in records:
        out[r["clip_id"]][r["layer"]][r["draft_label"]] += float(r["end_s"]) - float(r["start_s"])
    return out


def pooled_shares(per_clip: dict[str, dict[str, Counter]]) -> dict[str, dict[str, float]]:
    total: dict[str, Counter] = defaultdict(Counter)
    for layers in per_clip.values():
        for layer, seconds in layers.items():
            total[layer].update(seconds)
    return {layer: {c: s / sum(seconds.values()) for c, s in seconds.items()} for layer, seconds in total.items()}


def weighted_share(seconds: Counter, weights: dict[str, float]) -> float:
    """Mean class weight over the clip's time: high when the clip is mostly rare classes."""
    whole = sum(seconds.values())
    return sum(s * weights.get(c, -math.log(MIN_SHARE)) for c, s in seconds.items()) / whole if whole else 0.0


def feature_signals(table: pd.DataFrame) -> dict:
    """Hand motion and head-turn spread from an extractor v2 table (proposer-free)."""
    both = table[table["n1_obs"] == 2]
    speed = pd.concat([both["l_wr_speed"], both["r_wr_speed"]], axis=1).mean(axis=1).dropna()
    yaw = table.loc[table["n2_obs"] == 2, "yaw"].dropna()
    return {"hand_motion": round(float(speed.median()), 4) if len(speed) else 0.0,
            "head_turn": round(float(yaw.quantile(0.9) - yaw.quantile(0.1)), 2) if len(yaw) > 1 else 0.0}


def score_table(rows: pd.DataFrame) -> pd.DataFrame:
    """Add the combined difference score (see module doc) and sort, highest first."""
    out = rows.copy()
    draft = out["n1_rare"] + out["n2_rare"]
    out["draft_part"] = draft / draft.max() if draft.max() > 0 else 0.0
    out["motion_pct"] = out["hand_motion"].rank(pct=True)
    out["turn_pct"] = out["head_turn"].rank(pct=True)
    out["score"] = (0.5 * out["draft_part"] + 0.25 * out["motion_pct"] + 0.25 * out["turn_pct"]).round(3)
    return out.sort_values(["score", "clip_id"], ascending=[False, True]).reset_index(drop=True)


def shortlist(scored: pd.DataFrame, size: int = SHORTLIST, per_speaker: int = MAX_PER_SPEAKER + 1) -> pd.DataFrame:
    """Top clips by score with a per-speaker cap (one spare per speaker for the frame check)."""
    taken, counts = [], Counter()
    for r in scored.to_dict("records"):
        if counts[r["participant_id"]] < per_speaker:
            taken.append(r)
            counts[r["participant_id"]] += 1
        if len(taken) == size:
            break
    return pd.DataFrame(taken)


def check_picks(picks: pd.DataFrame, candidates: dict[str, dict], limit: int = MAX_PICKS,
                per_speaker: int = MAX_PER_SPEAKER) -> None:
    if picks.empty:
        raise ExtraError("picks.csv has no rows")
    if len(picks) > limit:
        raise ExtraError(f"{len(picks)} picks > the D-086 limit of {limit}")
    if picks["clip_id"].duplicated().any():
        raise ExtraError("a clip is picked twice")
    if missing := sorted(set(picks["clip_id"]) - set(candidates)):
        raise ExtraError(f"not candidates: {', '.join(missing)}")
    over = Counter(candidates[c]["participant_id"] for c in picks["clip_id"])
    if bad := sorted(p for p, n in over.items() if n > per_speaker):
        raise ExtraError(f"more than {per_speaker} picks for {', '.join(bad)}")
    if (picks["reason"].fillna("").str.strip() == "").any():
        raise ExtraError("every pick needs a reason")


def blind_ids(n: int, seed: int) -> list[str]:
    """SV02-01 ... in a shuffled order so the blind number does not follow the scenario order."""
    order = list(range(1, n + 1))
    random.Random(seed).shuffle(order)
    return [f"{BLIND_PREFIX}-{i:02d}" for i in order]


def keep_reviewed(rows: list[dict], reviewed: set[str]) -> tuple[list[dict], list[str]]:
    """Runner rows to keep at the lock: every PV01 row, and SV01/SV02 rows that have an owner review (D-081)."""
    keep, drop = [], []
    for r in rows:
        prefix = r["blind_id"].split("-")[0]
        if prefix not in REVIEWED_SETS or r["blind_id"] in reviewed:
            keep.append(r)
        else:
            drop.append(r["blind_id"])
    return keep, drop


# ---------------------------------------------------------------- files

def read_csv(path: Path) -> pd.DataFrame:
    return sc.read_private_csv(path)


def rater_clips(path: Path) -> set[str]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return {c["clip_id"] for c in data["clips"]}


def read_jsonl(paths: list[Path]) -> list[dict]:
    return [json.loads(line) for p in paths for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]


def header(name: str, what: str) -> list[str]:
    return [(f"doc: Data/Research_Private/D071/sc02_extra/{name} (PRIVATE - outside git) | date: {sc.today()} | "
             "decisions: D-086"),
            f"{what} Written by research/sc02_extra.py. Holds real clip ids: custodian only, never for annotators.",
            "Read with pandas.read_csv(path, comment=\"#\")."]


def candidate_row(r: dict) -> dict:
    return {"blind_id": r["clip_id"], "source_clip_id": r["clip_id"], "participant_id": r["participant_id"],
            "is_team_member": "false", "source_media_path": r["mp4_path"],
            "source_offset_s": f"{float(r['offset_s']):.3f}", "source_end_s": f"{float(r['end_s']):.3f}",
            "masked_media_duration_s": f"{float(r['end_s']) - float(r['offset_s']):.3f}", "layers": "N1;N2",
            "selection_reason": "candidate (D-086 screening)", "custodian_note": f"scenario={r['scenario']}"}


# ---------------------------------------------------------------- stages

def stage_candidates(args) -> None:
    metrics = pd.read_csv(args.screen / "screen_metrics.csv", comment="#")
    used = set(read_csv(args.screen / "sc02_set_v1.csv")["source_clip_id"])
    judged = eligible(metrics, sc.read_pilot_clips(args.pilot), used, rater_clips(args.eval_clips))
    ok = judged[judged["exclusion"] == ""].sort_values("clip_id")
    rows = [candidate_row(r) for r in ok.to_dict("records")]
    args.out.mkdir(parents=True, exist_ok=True)
    mm.write_csv(args.out / "candidates.csv", header("candidates.csv", "SV02 candidates in the runner manifest "
                 "format (blind_id = clip id, full clip); input to research.autolabel propose."),
                 mm.TEMPLATE_COLUMNS, rows)
    excluded = judged[judged["exclusion"] != ""][["clip_id", "participant_id", "scenario", "exclusion"]]
    sc.write_table(args.out / "not_candidates.csv", header("not_candidates.csv", "Why each other SC02 clip is "
                   "not a candidate."), excluded.sort_values("clip_id"))
    print(f"{len(rows)} candidates, {len(excluded)} not -> {args.out}")


def stage_score(args) -> None:
    candidates = read_csv(args.out / "candidates.csv")
    drafted = label_shares(read_jsonl([args.out / "candidates_draft.jsonl"]))
    reference = label_shares(read_jsonl([args.drafts / f"{n}_auto_draft.jsonl" for n in ("SV01", "PV01", "T0")]))
    shares = pooled_shares(reference)
    weights = {layer: class_weights(s) for layer, s in shares.items()}
    metrics = pd.read_csv(args.screen / "screen_metrics.csv", comment="#").set_index("clip_id")
    rows = []
    for r in candidates.to_dict("records"):
        clip = r["source_clip_id"]
        if clip not in drafted:
            raise ExtraError(f"{clip}: no proposer drafts; run research.autolabel propose on candidates.csv first")
        table = pd.read_parquet(args.features / f"{clip}.parquet",
                                columns=["n1_obs", "n2_obs", "l_wr_speed", "r_wr_speed", "yaw"])
        row = {"clip_id": clip, "participant_id": r["participant_id"], "scenario": metrics.at[clip, "scenario"],
               "duration_s": float(r["masked_media_duration_s"]),
               "n1_rare": round(weighted_share(drafted[clip]["N1_function"], weights["N1_function"]), 3),
               "n2_rare": round(weighted_share(drafted[clip]["N2_direction"], weights["N2_direction"]), 3),
               **feature_signals(table)}
        for layer in LAYERS:
            whole = sum(drafted[clip][layer].values())
            for c, s in drafted[clip][layer].items():
                row[f"{layer[:2]}_{c}"] = round(s / whole, 3)
        rows.append(row)
    scored = score_table(pd.DataFrame(rows).fillna(0.0))
    short = shortlist(scored)
    scored["shortlist"] = scored["clip_id"].isin(set(short["clip_id"]))
    sc.write_table(args.out / "ranking.csv", header("ranking.csv", "SV02 candidates ranked by how different they "
                   "are from the clips already used (see module doc)."), scored)
    ref = " · ".join(f"{layer}: " + ", ".join(f"{c} {s:.0%}" for c, s in sorted(v.items(), key=lambda x: -x[1]))
                     for layer, v in shares.items())
    cols = ["clip_id", "participant_id", "scenario", "score", "n1_rare", "n2_rare", "hand_motion", "head_turn",
            "N1_GESTURE", "N1_ADAPTOR_MANIPULATION", "N2_CAMERA_REGION", "N2_OTHER", "shortlist"]
    cols = [c for c in cols if c in scored.columns]
    lines = ["# SV02 candidates ranked (D-086) - PRIVATE, custodian only", "",
             f"Date {sc.today()} · research/sc02_extra.py · {len(scored)} candidates · shortlist {len(short)}", "",
             f"Reference mix of the drafts already in use (SV01 + PV01 + T0): {ref}", "",
             "Class weights: " + " · ".join(f"{c} {w:.2f}" for layer in weights.values() for c, w in layer.items()),
             "", "| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    lines += ["| " + " | ".join(str(r[c]) for c in cols) + " |" for r in scored.to_dict("records")]
    (args.out / "ranking.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"{len(scored)} scored, shortlist {len(short)} -> {args.out / 'ranking.md'}")


def contact_sheet(src: Path, dst: Path, start_s: float, end_s: float) -> None:
    """8 evenly spaced colour frames tiled 4 x 2 into one JPEG."""
    step = (end_s - start_s) / SHEET_FRAMES
    dst.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run([mm._tool("ffmpeg"), "-v", "error", "-y", "-ss", f"{start_s + step / 2:.3f}", "-i", str(src),
                           "-t", f"{end_s - start_s:.3f}", "-an",
                           "-vf", f"fps=1/{step:.3f},scale={SHEET_W}:-2,tile=4x2", "-frames:v", "1", "-q:v", "4",
                           str(dst)], capture_output=True, check=False, timeout=600)
    if proc.returncode != 0:
        raise ExtraError(f"ffmpeg sheet failed for {src.name}: {proc.stderr.decode('utf-8', 'replace')[-300:]}")


def stage_sheets(args) -> None:
    ranked = read_csv(args.out / "ranking.csv")
    short = ranked[ranked["shortlist"].str.lower() == "true"]
    metrics = pd.read_csv(args.screen / "screen_metrics.csv", comment="#").set_index("clip_id")
    for clip in short["clip_id"]:
        dst = args.out / "sheets" / f"{clip}.jpg"
        if not dst.exists():
            contact_sheet(args.sc02_root / metrics.at[clip, "mp4_path"], dst,
                          float(metrics.at[clip, "offset_s"]), float(metrics.at[clip, "end_s"]))
        print(dst, flush=True)


def stage_cut(args) -> None:
    runner = args.runner_v1.with_name("sc02_runner_v2.csv")
    if done := [p.name for p in (args.out / "sc02_set_v2.csv", runner) if p.exists()]:
        raise ExtraError(f"{', '.join(done)} already exist(s); cut runs once (see the module doc to redo it)")
    candidates = {r["source_clip_id"]: r for r in read_csv(args.out / "candidates.csv").to_dict("records")}
    picks = read_csv(args.out / "picks.csv")
    check_picks(picks, candidates)
    picks = picks.sort_values("clip_id").reset_index(drop=True)
    ids = blind_ids(len(picks), args.seed)
    rows = []
    for blind, pick in zip(ids, picks.to_dict("records")):
        c = candidates[pick["clip_id"]]
        start, end = float(c["source_offset_s"]), float(c["source_end_s"])
        dst = args.out / "masked" / f"{blind}.mp4"
        measured = mm.probe_duration(dst) if dst.exists() else mm.cut_masked(args.sc02_root / c["source_media_path"],
                                                                            dst, start, end)
        if abs(measured - (end - start)) > mm.DURATION_TOLERANCE_S:
            raise ExtraError(f"{blind}: masked duration {measured} vs planned {end - start:.3f}")
        rows.append({**c, "blind_id": blind, "masked_media_duration_s": f"{measured:.3f}",
                     "source_end_s": f"{start + measured:.3f}",
                     "selection_reason": f"D-086 different: {pick['reason']}",
                     "custodian_note": c["custodian_note"]})
        print(f"{blind}  {pick['clip_id']}  masked {measured:7.3f}", flush=True)
    rows.sort(key=lambda r: r["blind_id"])
    mm.write_csv(args.out / "sc02_set_v2.csv", header("sc02_set_v2.csv", "CUSTODIAN KEY for SV02: blind id -> "
                 "clip id. Never give it to annotators (clip ids hold the scenario). Masked files: masked/<blind_id>.mp4 "
                 "(exact re-encode, audio kept, metadata stripped); full clip, so source_offset_s = 0."),
                 mm.TEMPLATE_COLUMNS, rows)
    v1 = read_csv(args.runner_v1)
    if set(v1["source_clip_id"]) & {r["source_clip_id"] for r in rows}:
        raise ExtraError("an SV02 clip is already in sc02_runner_v1.csv")
    mm.write_csv(runner, [
        (f"doc: Data/Research_Private/D071/sc02_final/sc02_runner_v2.csv (PRIVATE - outside git) | version: v2.0 | "
         f"date: {sc.today()} | decisions: D-076, D-086"),
        ("implementation: every row of sc02_runner_v1.csv (unchanged) + D071/sc02_extra/sc02_set_v2.csv (SV02, labels = "
         "owner-reviewed proposer v2 drafts); runner --sc02-manifest. Rows not reviewed by the lock are removed then.")],
        mm.TEMPLATE_COLUMNS, v1.to_dict("records") + rows)
    print(f"{len(rows)} SV02 clips -> {args.out / 'sc02_set_v2.csv'} and {runner}")


def stage_prune(args) -> None:
    runner = args.runner_v1.with_name("sc02_runner_v2.csv")
    target = runner.with_name("sc02_runner_v2_locked.csv")
    if target.exists():
        raise ExtraError(f"{target.name} already exists; move it aside to prune again")
    files = sorted(p for name in REVIEWED_SETS for p in (args.reviews / name).glob("*_A1_auto_reviewed.jsonl"))
    reviewed = {r.get("clip_id") for r in load_records(files)} if files else set()
    keep, drop = keep_reviewed(read_csv(runner).to_dict("records"), reviewed)
    mm.write_csv(target, [
        (f"doc: Data/Research_Private/D071/sc02_final/sc02_runner_v2_locked.csv (PRIVATE - outside git) | "
         f"date: {sc.today()} | decisions: D-081, D-086"),
        (f"implementation: research.sc02_extra prune = sc02_runner_v2.csv minus SV01/SV02 rows with no owner review "
         f"in autolabel/v2/reviews ({len(files)} review files). Pass this file to the runner at the lock."),
        f"dropped ({len(drop)}): {' '.join(drop) or '-'}"], mm.TEMPLATE_COLUMNS, keep)
    print(f"kept {len(keep)}, dropped {len(drop)} unreviewed -> {target}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("stage", choices=["candidates", "score", "sheets", "cut", "prune"])
    parser.add_argument("--sc02-root", type=Path, default=mm.DEFAULT_SC02)
    parser.add_argument("--screen", type=Path, default=DEFAULT_SCREEN)
    parser.add_argument("--features", type=Path, default=sc.DEFAULT_FEATURES)
    parser.add_argument("--pilot", type=Path, default=sc.DEFAULT_PILOT)
    parser.add_argument("--eval-clips", type=Path, default=DEFAULT_EVAL)
    parser.add_argument("--drafts", type=Path, default=DEFAULT_DRAFTS)
    parser.add_argument("--runner-v1", type=Path, default=DEFAULT_RUNNER_V1)
    parser.add_argument("--reviews", type=Path, default=DEFAULT_REVIEWS)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    args = parser.parse_args(argv)
    try:
        {"candidates": stage_candidates, "score": stage_score, "sheets": stage_sheets, "cut": stage_cut,
         "prune": stage_prune}[args.stage](args)
    except ExtraError as exc:
        print(f"stopped: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
