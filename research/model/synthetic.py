"""Invented features and spans to exercise both experiment paths without recordings."""
from __future__ import annotations

import numpy as np
import pandas as pd

from research.agreement_report import LAYERS

from .windows import Clip


def examples(config: dict) -> list[Clip]:
    clips = []
    rng = np.random.default_rng(config["seed"])
    columns = [column for group in config["features"].values() for column in group]
    stride, duration, fps = 4, 16, 10
    for speaker in range(config["primary_speakers"]):
        for natural in (True, False):
            order = [0, 1, 2, 3] if natural else [2, 0, 3, 1]
            states = np.repeat(order, stride * fps)
            values = {column: states + rng.normal(0, 0.05, len(states)) for column in columns}
            hand_speed = np.choose(states, [0.9, 0.1, 0.2, np.nan])
            distance = np.choose(states, [0.8, 0.8, 0.1, np.nan])
            offset = 2.5 if natural else 0.0
            values.update(t_s=offset + np.arange(len(states)) / fps, n1_obs=np.where(states == 3, 0, 2),
                          face_ok=states != 3, yaw=np.choose(states, [0, 0, 40, np.nan]),
                          pitch=np.choose(states, [0, -20, 0, np.nan]),
                          p_l_hip_y=300, p_r_hip_y=300, p_l_sh_y=100, p_r_sh_y=100, sw_ref_px=100,
                          l_wr_ny=1.0, r_wr_ny=1.0, l_wr_speed=hand_speed, r_wr_speed=hand_speed,
                          l_hand_face_d=distance, r_hand_face_d=distance, hands_d=distance)
            spans = {layer: [{"start_s": i * stride, "end_s": (i + 1) * stride,
                              "final_label": labels[state], "ambiguous": False}
                             for i, state in enumerate(order)] for layer, labels in LAYERS.items()}
            clips.append(Clip(f"synthetic-{speaker}-{int(natural)}", f"speaker-{speaker}", natural,
                              offset, duration, pd.DataFrame(values), spans))
    return clips
