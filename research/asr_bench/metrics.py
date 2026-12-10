"""How each benchmark number is computed (D-079). Plain Python, readable line by line.

CER (character error rate) = (substitutions + deletions + insertions) / characters in the reference, after both
texts are normalised the same way: Unicode NFC, lower case, keep only letters, combining marks and digits (Thai has
no spaces between words, so spaces and punctuation are dropped instead of counting word errors).

Filler recall (set A) = filled pauses the S3 rule would count / filled pauses in the script, per T3 FILLER step.
The S3 rule is the system's own: worker.extract.fillers.nonlexical_fillers with thresholds S3 filler_tokens, so the
number says how many scripted เอ่อ/อ่า survive the transcriber AND the counter, exactly as a user's clip would.
A step with 2 fillers in the script and 3 counted scores 2 hits (no extra credit); the extra one is a false filler.
False fillers = fillers counted in cue steps whose script has none, per minute of those steps.

Known limitation of false_fillers_per_min (kept as is, owner decision 10 Dec 2026; the selection rule does not
use it): each step window is padded on both sides, so neighbouring windows overlap and a filler in the overlap
is counted in both steps; and extra fillers in FILLER steps go into the numerator while the minutes come from
clean steps only. Read it as a trend, not a rate. listen.find_spots keeps one clip per counted filler.
"""
from __future__ import annotations

import unicodedata

from worker.extract.fillers import nonlexical_fillers, normalise


def clean(text: str) -> str:
    text = unicodedata.normalize("NFC", text).lower()
    return "".join(ch for ch in text if unicodedata.category(ch)[0] in "LMN")


def edit_distance(ref: str, hyp: str) -> int:
    """Levenshtein distance, two rows at a time."""
    previous = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, start=1):
        current = [i]
        for j, h in enumerate(hyp, start=1):
            current.append(min(previous[j] + 1,                 # deletion (ref char missing in hyp)
                               current[j - 1] + 1,              # insertion (extra hyp char)
                               previous[j - 1] + (r != h)))     # match or substitution
        previous = current
    return previous[-1]


def cer(pairs: list[tuple[str, str]]) -> tuple[int, int]:
    """(edits, reference characters) summed over (reference, hypothesis) pairs; CER = edits / characters."""
    edits = chars = 0
    for ref, hyp in pairs:
        ref, hyp = clean(ref), clean(hyp)
        edits += edit_distance(ref, hyp)
        chars += len(ref)
    return edits, chars


def script_fillers(text: str, spec: dict) -> int:
    """Filled pauses written in a script or verbatim transcript, cut into words the way the S3 rule cuts them."""
    from pythainlp.tokenize import word_tokenize

    tokens = {normalise(t) for t in spec["filler_tokens"]}
    return sum(1 for tok in word_tokenize(text, engine="newmm", keep_whitespace=False)
               if normalise(tok) in tokens)


def words_between(words: list[dict], start: float, end: float) -> list[dict]:
    """Words whose midpoint lies in [start, end]."""
    return [w for w in words if start <= (w["start_s"] + w["end_s"]) / 2 <= end]


def counted_fillers(words: list[dict], spec: dict) -> list[float]:
    """Start times of the filled pauses the S3 rule counts in these words."""
    return [e["start_s"] for e in nonlexical_fillers(words, spec)]


def score_set_a(takes, transcripts: dict[str, list[dict]], spec: dict, pad: float) -> dict:
    """Set A numbers for one model. `transcripts` maps clip_id -> words [{word, start_s, end_s}]."""
    pairs_all, pairs_t0 = [], []
    ref_fill = hit_fill = false_fill = 0
    clean_minutes = 0.0
    um_ref = um_kept = 0
    for take in takes:
        words = transcripts[take.clip_id]
        fillers = counted_fillers(words, spec)
        ref_text, hyp_text = [], []
        for step in take.steps:
            lo, hi = step.onset_s - pad, step.offset_s + pad
            ref_text.append(step.text)
            hyp_text.append("".join(w["word"] for w in words_between(words, lo, hi)))
            in_step = sum(1 for t in fillers if lo <= t <= hi)
            scripted = script_fillers(step.text, spec)
            if step.code == "FILLER":
                ref_fill += scripted
                hit_fill += min(in_step, scripted)
                false_fill += max(in_step - scripted, 0)
            elif step.code == "CONFUSER" and step.variant == "um_ack":
                um_ref += scripted               # อืม meaning "yes": was it kept? (S3 counts it; reported apart)
                um_kept += min(in_step, scripted)
            elif scripted == 0:
                false_fill += in_step
                clean_minutes += (step.offset_s - step.onset_s) / 60
        pair = (" ".join(ref_text), " ".join(hyp_text))
        pairs_all.append(pair)
        if take.take == "T0":
            pairs_t0.append(pair)
    edits, chars = cer(pairs_all)
    edits0, chars0 = cer(pairs_t0)
    return {"takes": len(takes), "edits": edits, "chars": chars, "cer": edits / chars if chars else None,
            "cer_t0": edits0 / chars0 if chars0 else None,
            "filler_ref": ref_fill, "filler_hit": hit_fill,
            "filler_recall": hit_fill / ref_fill if ref_fill else None,
            "false_fillers": false_fill,
            "false_fillers_per_min": false_fill / clean_minutes if clean_minutes else None,
            "um_ack_kept": um_kept / um_ref if um_ref else None}


def score_set_b(clips, transcripts: dict[str, list[dict]], spec: dict) -> dict:
    """Set B numbers: CER over whole clips, filler recall/precision by count (the verbatim text has no times)."""
    pairs, ref_fill, hyp_fill, hit = [], 0, 0, 0
    for clip in clips:
        words = transcripts[clip.clip_id]
        pairs.append((clip.reference, "".join(w["word"] for w in words)))
        scripted, counted = script_fillers(clip.reference, spec), len(counted_fillers(words, spec))
        ref_fill, hyp_fill, hit = ref_fill + scripted, hyp_fill + counted, hit + min(scripted, counted)
    edits, chars = cer(pairs)
    return {"clips": len(clips), "cer": edits / chars if chars else None,
            "filler_ref": ref_fill, "filler_counted": hyp_fill,
            "filler_recall": hit / ref_fill if ref_fill else None,
            "filler_precision": hit / hyp_fill if hyp_fill else None}


def choose(rows: list[dict], rule: dict) -> tuple[str | None, list[dict]]:
    """Apply the selection rule fixed in candidates.yaml. rows: one dict per local model with keys id,
    word_timestamps, peak_gpu_mb, rtf, filler_recall, cer. Returns (winner id or None, rows with a `gate` note)."""
    gates = rule["gates"]
    passed = []
    for row in rows:
        why = []
        if gates["word_timestamps"] and not row.get("word_timestamps"):
            why.append("no word timestamps")
        if row.get("peak_gpu_mb") is not None and row["peak_gpu_mb"] > gates["max_gpu_mb"]:
            why.append(f"GPU {row['peak_gpu_mb']} MB > {gates['max_gpu_mb']}")
        if row.get("rtf") is None or row["rtf"] > gates["max_rtf_gtx1650"]:
            why.append(f"RTF {row.get('rtf')} > {gates['max_rtf_gtx1650']}")
        if row.get("filler_recall") is None or row.get("cer") is None:
            why.append("not scored")
        elif "max_cer" in gates and row["cer"] > gates["max_cer"]:
            why.append(f"CER {row['cer']:.2f} > {gates['max_cer']} (output is not usable text)")
        row["gate"] = "; ".join(why) or "pass"
        if not why:
            passed.append(row)
    if not passed:
        return None, rows
    passed.sort(key=lambda r: (-r["filler_recall"], r["cer"]))
    best = passed[0]
    tie = rule["tie"]
    near = [r for r in passed if best["filler_recall"] - r["filler_recall"] <= tie["filler_recall_within"]
            and abs(r["cer"] - best["cer"]) <= tie["cer_within"]]
    return min(near, key=lambda r: r["rtf"])["id"], rows
