"""Invented speech-like audio, Whisper-like transcripts and human filler events for the smoke run.

Nothing here is speech. Each speaker gets a base pitch and a vocal-tract scale; "syllables" are short
harmonic sounds with a consonant noise burst, a changing vowel colour and a tone contour; some syllables
are lengthened (the known confounder: a held word-final vowel). Filled pauses are longer, steady
schwa- or nasal-like sounds with a flat or slightly falling pitch and no consonant. The fake transcript
keeps only some fillers, as Whisper drops many. The numbers produced on this audio are not results.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

RATE = 16000
VOWELS = {"a": (730, 1090, 2440), "i": (270, 2290, 3010), "u": (300, 870, 2240), "e": (530, 1840, 2480),
          "o": (570, 840, 2410), "schwa": (500, 1500, 2500)}
NASAL = (250, 1200, 2300)
FILLER_TEXT = ("เอ่อ", "อืม", "um")


@dataclass
class AudioClip:
    key: str
    speaker: str
    natural: bool
    samples: np.ndarray
    rate: int
    events: list[tuple[float, float]]                 # human filled-pause events (start_s, end_s)
    words: list[dict] = field(default_factory=list)   # Whisper-like pieces {word, start_s, end_s}
    segments: list[dict] | None = None                # VAD speech segments {start_s, end_s}
    field: bool = False
    speech_mode: str | None = None


def _voiced(seconds: float, f0_start: float, f0_end: float, formants, scale: float, rng) -> np.ndarray:
    n = int(seconds * RATE)
    f0 = np.linspace(f0_start, f0_end, n) * (1 + rng.normal(0, 0.004, n).cumsum() / np.sqrt(n))
    phase = 2 * np.pi * np.cumsum(f0) / RATE
    out = np.zeros(n)
    for k in range(1, int(4000 / max(f0.min(), 60))):
        freq = k * f0
        gain = sum(1 / (1 + ((freq - f * scale) / (80 + 0.08 * f)) ** 2) for f in formants)
        out += gain / k ** 0.3 * np.sin(k * phase)
    ramp = min(n // 6, int(0.03 * RATE))
    envelope = np.ones(n)
    if ramp:
        envelope[:ramp], envelope[-ramp:] = np.linspace(0, 1, ramp), np.linspace(1, 0, ramp)
    return out * envelope / (np.abs(out).max() + 1e-9)


def _syllable(base: float, scale: float, rng, long: bool) -> np.ndarray:
    burst = np.diff(rng.normal(0, 1, int(rng.uniform(0.02, 0.05) * RATE) + 1)) * 0.15
    length = rng.uniform(0.3, 0.5) if long else rng.uniform(0.1, 0.24)
    tone = rng.choice([-3, 0, 3, 5, -5])                       # semitones across the syllable
    start = base * 2 ** (rng.normal(0, 2) / 12)
    vowel = VOWELS[rng.choice(list(VOWELS))]
    return np.r_[burst, _voiced(length, start, start * 2 ** (tone / 12), vowel, scale, rng)]


def _filler(base: float, scale: float, rng) -> tuple[np.ndarray, str]:
    length = rng.uniform(0.3, 0.8)
    nasal = rng.random() < 0.4
    start = base * 2 ** (rng.normal(-1, 1) / 12)
    sound = _voiced(length, start, start * 2 ** (rng.uniform(-2, 0) / 12), NASAL if nasal else VOWELS["schwa"], scale, rng)
    return sound * 0.7, ("อืม" if nasal else rng.choice(["เอ่อ", "um"]))


class _Track:
    def __init__(self, rng):
        self.rng, self.parts, self.t = rng, [], 0.0

    def add(self, sound: np.ndarray) -> tuple[float, float]:
        start = self.t
        self.parts.append(sound)
        self.t += len(sound) / RATE
        return start, self.t

    def pause(self, seconds: float) -> None:
        self.add(self.rng.normal(0, 0.002, int(seconds * RATE)))


def _word(track: _Track, sound: np.ndarray, text: str, keep: bool, words: list[dict]) -> tuple[float, float]:
    start, end = track.add(sound)
    if keep:
        jitter = track.rng.normal(0, 0.04)
        words.append({"word": text, "start_s": round(max(0.0, start + jitter), 3), "end_s": round(end + jitter, 3)})
    return start, end


def clip(key: str, speaker: str, natural: bool, base: float, scale: float, seconds: float, rng) -> AudioClip:
    track, words, events, segments = _Track(rng), [], [], []
    filler_rate = 0.35 if natural else 0.2
    track.pause(0.3)
    while track.t < seconds:
        phrase_start = track.t
        for position in range(int(rng.integers(3, 10))):
            if rng.random() < (filler_rate if position == 0 else filler_rate / 4):
                sound, text = _filler(base, scale, rng)
                events.append(_word(track, sound, text, rng.random() < 0.5, words))
            syllable = _syllable(base, scale, rng, long=rng.random() < 0.12)
            _word(track, syllable, rng.choice(["ka", "ta", "ma", "la", "pa", "na"]), True, words)
        segments.append({"start_s": round(phrase_start, 3), "end_s": round(track.t, 3)})
        track.pause(rng.uniform(0.2, 0.8))
    samples = np.concatenate(track.parts).astype(np.float32) * 0.3
    events = [(round(a, 3), round(b, 3)) for a, b in events]
    return AudioClip(key, speaker, natural, samples, RATE, events, words, segments)


def examples(config: dict) -> list[AudioClip]:
    rng = np.random.default_rng(config["seed"])
    clips = []
    for index in range(config.get("synthetic_speakers", 6)):
        base, scale = rng.uniform(100, 230), rng.uniform(0.85, 1.15)
        for natural in (True, False):
            clips.append(clip(f"synthetic-s3-{index}-{int(natural)}", f"speaker-{index}", natural, base, scale,
                              config.get("synthetic_seconds", 30.0), rng))
    return clips
