"""
Generate short house-like test audio, so no real music is ever needed in the repo.
"""

from __future__ import annotations

import numpy as np

RATE = 22050
KICK_SECONDS = 0.12


def kickTrack(segments: list[tuple[float, float, float]], rate: int = RATE) -> np.ndarray:
    """
    Kicks on every beat, over quiet noise.

    Args:
        segments (list[tuple[float, float, float]]): (start, end, bpm) in seconds. Each
            segment's first kick is at its start.
        rate (int): Sample rate in Hz.

    Returns:
        np.ndarray: Mono float samples, ending at the last segment's end.
    """
    length = int(segments[-1][1] * rate)
    samples = np.random.default_rng(1).normal(0, 0.003, length)
    t = np.arange(int(KICK_SECONDS * rate)) / rate
    kick = 0.8 * np.sin(2 * np.pi * 60 * t) * np.exp(-t * 30)
    kick[: rate // 200] += 0.3 * np.exp(-t[: rate // 200] * 900)  # the click of the beater
    for start, end, bpm in segments:
        for beat in np.arange(start, end - KICK_SECONDS, 60 / bpm):
            at = round(beat * rate)
            samples[at : at + len(kick)] += kick[: length - at]
    return samples
