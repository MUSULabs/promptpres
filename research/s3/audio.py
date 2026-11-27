"""Frame and window audio features for the S3 filled-pause detector (numpy only).

Per 25-ms frame (10-ms steps):
- level_db   20 log10(RMS)
- mfcc_0..12 MFCC from a 26-band mel filterbank, minus the clip mean (cepstral mean normalisation)
- pitch_hz   from the normalised autocorrelation peak between 75 and 400 Hz; NaN when the peak is below
             the voicing threshold (unvoiced or silent)
- voicing    that autocorrelation peak (0-1)
- zcr, flatness, centroid_hz  as in worker/extract/fillers.py
- mfcc_step  mean |MFCC change| from the previous frame (small = the sound is not changing)

Per candidate window the frame values are summarised (means, spreads, pitch slope) and two durations are
added: how long the steady voiced stretch around the window centre lasts and how long the voiced
stretch lasts. Filled pauses (เอ่อ, อืม) are long, steady, voiced sounds with a flat or falling pitch;
ordinary syllables change quickly.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

EPS = 1e-12


def frame_matrix(samples: np.ndarray, rate: int, frame_s: float, hop_s: float) -> np.ndarray:
    size, hop = round(frame_s * rate), round(hop_s * rate)
    if len(samples) < size:
        return np.zeros((0, size))
    count = 1 + (len(samples) - size) // hop
    index = np.arange(size)[None, :] + hop * np.arange(count)[:, None]
    return samples[index].astype(float)


def mel_filterbank(n_mels: int, n_fft: int, rate: int) -> np.ndarray:
    """Triangular filters equally spaced on the mel scale from 0 Hz to rate/2."""
    def to_mel(hz):
        return 2595 * np.log10(1 + hz / 700)

    def to_hz(mel):
        return 700 * (10 ** (mel / 2595) - 1)

    edges = to_hz(np.linspace(to_mel(0), to_mel(rate / 2), n_mels + 2))
    freqs = np.fft.rfftfreq(n_fft, 1 / rate)
    bank = np.zeros((n_mels, len(freqs)))
    for m in range(n_mels):
        left, centre, right = edges[m], edges[m + 1], edges[m + 2]
        rising = (freqs - left) / max(centre - left, EPS)
        falling = (right - freqs) / max(right - centre, EPS)
        bank[m] = np.clip(np.minimum(rising, falling), 0, None)
    return bank


def dct_matrix(n_out: int, n_in: int) -> np.ndarray:
    """Orthonormal DCT-II rows, the last step of MFCC."""
    k, n = np.arange(n_out)[:, None], np.arange(n_in)[None, :]
    matrix = np.cos(np.pi * k * (2 * n + 1) / (2 * n_in)) * np.sqrt(2 / n_in)
    matrix[0] /= np.sqrt(2)
    return matrix


def _pitch(frames: np.ndarray, rate: int, cfg: dict) -> tuple[np.ndarray, np.ndarray]:
    size = frames.shape[1]
    centred = frames - frames.mean(axis=1, keepdims=True)
    spectrum = np.fft.rfft(centred * np.hanning(size), 2 * size)
    corr = np.fft.irfft(np.abs(spectrum) ** 2)[:, :size]
    corr = corr / (corr[:, :1] + EPS)
    low, high = int(rate / cfg["pitch_max_hz"]), min(int(rate / cfg["pitch_min_hz"]), size - 1)
    lags = np.arange(low, high + 1)
    peak = corr[:, low:high + 1]
    best = peak.argmax(axis=1)
    voicing = np.clip(peak[np.arange(len(peak)), best], 0, 1)
    pitch = np.where(voicing >= cfg["voicing_threshold"], rate / lags[best], np.nan)
    return pitch, voicing


def frame_features(samples: np.ndarray, rate: int, cfg: dict) -> pd.DataFrame:
    frames = frame_matrix(samples, rate, cfg["frame_s"], cfg["hop_s"])
    size = frames.shape[1]
    times = (np.arange(len(frames)) * cfg["hop_s"]) + cfg["frame_s"] / 2
    if len(frames) == 0:
        return pd.DataFrame({"t_s": []})
    rms = np.sqrt(np.mean(frames ** 2, axis=1)) + EPS
    power = np.abs(np.fft.rfft(frames * np.hanning(size), axis=1)) ** 2 + EPS
    freqs = np.fft.rfftfreq(size, 1 / rate)
    mel = np.log(power @ mel_filterbank(cfg["n_mels"], size, rate).T + EPS)
    mfcc = mel @ dct_matrix(cfg["n_mfcc"], cfg["n_mels"]).T
    step = np.r_[0.0, np.abs(np.diff(mfcc, axis=0)).mean(axis=1)]
    mfcc = mfcc - mfcc.mean(axis=0)
    pitch, voicing = _pitch(frames, rate, cfg)
    table = {"t_s": times, "level_db": 20 * np.log10(rms), "pitch_hz": pitch, "voicing": voicing,
             "zcr": np.mean(np.signbit(frames[:, 1:]) != np.signbit(frames[:, :-1]), axis=1),
             "flatness": np.exp(np.mean(np.log(power), axis=1)) / np.mean(power, axis=1),
             "centroid_hz": (power * freqs).sum(axis=1) / power.sum(axis=1), "mfcc_step": step}
    table |= {f"mfcc_{i}": mfcc[:, i] for i in range(cfg["n_mfcc"])}
    return pd.DataFrame(table)


def _run_lengths(flags: np.ndarray, hop_s: float) -> np.ndarray:
    """For every frame, the length in seconds of the run of True frames it belongs to (0 when False)."""
    out = np.zeros(len(flags))
    start = None
    for i, flag in enumerate(np.r_[flags, False]):
        if flag and start is None:
            start = i
        elif not flag and start is not None:
            out[start:i] = (i - start) * hop_s
            start = None
    return out


def clip_reference(frames: pd.DataFrame) -> tuple[float, float]:
    """Median level of voiced frames (dB) and median pitch (Hz) of the clip, from unlabelled audio only."""
    voiced = frames["pitch_hz"].notna()
    level = float(frames.loc[voiced, "level_db"].median()) if voiced.any() else float(frames["level_db"].median())
    pitch = float(frames.loc[voiced, "pitch_hz"].median()) if voiced.any() else float("nan")
    return level, pitch


def _pitch_summary(times: np.ndarray, pitch: np.ndarray, reference_hz: float) -> dict:
    voiced = np.isfinite(pitch)
    if voiced.sum() < 2 or not np.isfinite(reference_hz):
        return {"pitch_st__mean": np.nan, "pitch_st__std": np.nan, "pitch_st__slope": np.nan}
    semitones = 12 * np.log2(pitch[voiced] / reference_hz)
    slope = np.polyfit(times[voiced], semitones, 1)[0]
    return {"pitch_st__mean": float(semitones.mean()), "pitch_st__std": float(semitones.std()),
            "pitch_st__slope": float(slope)}


def window_features(frames: dict[str, np.ndarray], start: float, end: float, reference: tuple[float, float],
                    runs: tuple[np.ndarray, np.ndarray]) -> dict:
    """Summary of the frames whose centre lies in [start, end); `frames` holds one numpy array per column."""
    level_ref, pitch_ref = reference
    times = frames["t_s"]
    lo, hi = times.searchsorted(start), times.searchsorted(end)
    if hi <= lo:
        return {"level_rel_db__mean": -np.inf}
    part = {name: values[lo:hi] for name, values in frames.items()}
    centre = int(np.clip(times.searchsorted((start + end) / 2), 0, len(times) - 1))
    mfcc = [name for name in frames if name.startswith("mfcc_") and name != "mfcc_step"]
    row = {f"{name}__mean": part[name].mean() for name in mfcc}
    row |= {f"{name}__std": part[name].std() for name in mfcc}
    row |= {"level_rel_db__mean": part["level_db"].mean() - level_ref, "level_db__std": part["level_db"].std(),
            "voiced__fraction": float(np.isfinite(part["pitch_hz"]).mean()),
            "voicing__mean": part["voicing"].mean(), "zcr__mean": part["zcr"].mean(),
            "flatness__mean": part["flatness"].mean(), "centroid_hz__mean": part["centroid_hz"].mean(),
            "mfcc_step__mean": part["mfcc_step"].mean(),
            "steady_run__s": float(runs[0][centre]), "voiced_run__s": float(runs[1][centre])}
    return row | _pitch_summary(part["t_s"], part["pitch_hz"], pitch_ref)


def candidate_windows(samples: np.ndarray, rate: int, cfg: dict) -> pd.DataFrame:
    """One row per candidate window (start_s, end_s, features); silent windows are not candidates."""
    frames = frame_features(samples, rate, cfg)
    if frames.empty:
        return pd.DataFrame()
    reference = clip_reference(frames)
    voiced = frames["pitch_hz"].notna().to_numpy()
    steady = voiced & (frames["mfcc_step"].to_numpy() < cfg["steady_mfcc_delta"])
    runs = (_run_lengths(steady, cfg["hop_s"]), _run_lengths(voiced, cfg["hop_s"]))
    duration = len(samples) / rate
    arrays = {name: frames[name].to_numpy(dtype=float) for name in frames.columns}
    rows = []
    width, hop = cfg["window_s"], cfg["window_hop_s"]
    for index in range(int(np.floor((duration - width) / hop + 1e-9)) + 1):
        start = round(index * hop, 6)
        row = window_features(arrays, start, start + width, reference, runs)
        if row["level_rel_db__mean"] >= cfg["speech_rel_db"]:
            rows.append({"start_s": start, "end_s": round(start + width, 6), **row})
    return pd.DataFrame(rows)


def feature_columns(table: pd.DataFrame) -> list[str]:
    """Every window feature has '__' in its name; times, labels and IDs never do."""
    return [column for column in table.columns if "__" in column]
