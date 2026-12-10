"""Invented features and spans to exercise both experiment paths without recordings.

Optional config keys make the invented task harder so the comparison table shows different models
(they never make the data realistic): `synthetic_noise` (frame noise on learned features),
`synthetic_speaker_shift` (one offset per speaker and feature) and `synthetic_rule_noise` (noise on the
inputs of the rule baselines).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from research.agreement_report import LAYERS

from .windows import Clip


def examples(config: dict) -> list[Clip]:
    clips = []
    rng = np.random.default_rng(config["seed"])
    columns = [column for group in config["features"].values() for column in group]
    noise = config.get("synthetic_noise", 0.05)
    shift = config.get("synthetic_speaker_shift", 0.0)
    rule = config.get("synthetic_rule_noise", 0.0)
    stride, duration, fps = 4, 16, 10
    for speaker in range(config["primary_speakers"]):
        offsets = {column: rng.normal(0, shift) if shift else 0.0 for column in columns}
        for natural in (True, False):
            order = [0, 1, 2, 3] if natural else [2, 0, 3, 1]
            states = np.repeat(order, stride * fps)
            size = len(states)
            values = {column: states + offsets[column] + rng.normal(0, noise, size) for column in columns}

            def jitter(scale, size=size):
                return rng.normal(0, scale * rule, size) if rule else 0.0

            hand_speed = np.choose(states, [0.9, 0.1, 0.2, np.nan]) + jitter(1.0)
            distance = np.choose(states, [0.8, 0.8, 0.1, np.nan]) + jitter(1.0)
            offset = 2.5 if natural else 0.0
            values.update(t_s=offset + np.arange(size) / fps, n1_obs=np.where(states == 3, 0, 2),
                          face_ok=states != 3, yaw=np.choose(states, [0, 0, 40, np.nan]) + jitter(60.0),
                          pitch=np.choose(states, [0, -20, 0, np.nan]) + jitter(30.0),
                          p_l_hip_y=300, p_r_hip_y=300, p_l_sh_y=100, p_r_sh_y=100, sw_ref_px=100,
                          l_wr_ny=1.0, r_wr_ny=1.0, l_wr_speed=hand_speed, r_wr_speed=hand_speed,
                          l_hand_face_d=distance, r_hand_face_d=distance, hands_d=distance)
            spans = {layer: [{"start_s": i * stride, "end_s": (i + 1) * stride,
                              "final_label": labels[state], "ambiguous": False}
                             for i, state in enumerate(order)] for layer, labels in LAYERS.items()}
            clips.append(Clip(f"synthetic-{speaker}-{int(natural)}", f"speaker-{speaker}", natural,
                              offset, duration, pd.DataFrame(values), spans, "synthetic", "synthetic"))
    return clips
