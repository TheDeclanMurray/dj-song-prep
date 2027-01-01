"""
Build the coloured waveform the browser draws.

For each short frame this measures the peak level of the low, mid and high bands. Kicks and
bass show in the low band, vocals and synths in the mid, hats in the high, so breakdowns and
drops can be seen at a glance.
"""

from __future__ import annotations

import numpy as np

# Frames per second in the waveform. Fine enough to see a kick's leading edge when zoomed in.
WAVEFORM_RATE = 150

# Band edges in Hz: low is below the first, high is above the second.
LOW_MID_HZ = 200.0
MID_HIGH_HZ = 2500.0

BAND_COUNT = 3
BYTE_MAX = 255


def splitBands(samples: np.ndarray, sampleRate: int) -> list[np.ndarray]:
    """
    Split mono audio into low, mid and high bands with no time shift.

    Masks the spectrum of the whole track at once. That is zero-phase, so the bands stay
    lined up with the grid, unlike an ordinary filter which would delay them.

    Args:
        samples (np.ndarray): Mono samples, 1-D and non-empty.
        sampleRate (int): Sample rate in Hz. Must be > 0.

    Returns:
        list[np.ndarray]: Three arrays (low, mid, high), each as long as `samples`.

    Raises:
        ValueError: If `samples` is empty or not 1-D, or the rate is not positive.
    """
    if samples.ndim != 1 or len(samples) == 0:
        raise ValueError("samples must be a non-empty mono array")
    if sampleRate <= 0:
        raise ValueError(f"sampleRate must be > 0, got {sampleRate}")

    spectrum = np.fft.rfft(samples)
    frequencies = np.fft.rfftfreq(len(samples), 1 / sampleRate)
    masks = [
        frequencies < LOW_MID_HZ,
        (frequencies >= LOW_MID_HZ) & (frequencies < MID_HIGH_HZ),
        frequencies >= MID_HIGH_HZ,
    ]
    return [np.fft.irfft(spectrum * mask, len(samples)) for mask in masks]


def buildWaveform(samples: np.ndarray, sampleRate: int) -> bytes:
    """
    Measure per-frame band peaks and pack them for the browser.

    Args:
        samples (np.ndarray): Mono samples, 1-D and non-empty.
        sampleRate (int): Sample rate in Hz. Must be > 0.

    Returns:
        bytes: low, mid, high as one byte each per frame, WAVEFORM_RATE frames per second.

    Raises:
        ValueError: If `samples` is empty or not mono (from splitBands).
    """
    bands = splitBands(samples, sampleRate)
    frameCount = int(np.ceil(len(samples) * WAVEFORM_RATE / sampleRate))

    # Exact frame boundaries, so frames never drift against real time on long tracks.
    starts = (np.arange(frameCount) * sampleRate / WAVEFORM_RATE).astype(np.int64)
    peaks = np.stack([np.maximum.reduceat(np.abs(band), starts) for band in bands], axis=1)

    # Scale by the loudest band so their relative sizes stay true; silence stays at zero.
    loudest = peaks.max()
    if loudest > 0:
        peaks = peaks / loudest
    return (peaks * BYTE_MAX).round().astype(np.uint8).tobytes()
