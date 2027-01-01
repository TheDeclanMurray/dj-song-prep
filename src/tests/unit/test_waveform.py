"""Unit tests for the coloured waveform."""

import numpy as np
import pytest

from src.waveform import WAVEFORM_RATE, buildWaveform, splitBands

RATE = 22050


@pytest.mark.parametrize("hz,band", [(60, 0), (800, 1), (6000, 2)])
def test_tones_land_in_their_band(hz, band):
    """Low, mid and high tones each light up only their own band."""
    tone = np.sin(2 * np.pi * hz * np.arange(RATE * 2) / RATE)
    frames = np.frombuffer(buildWaveform(tone, RATE), np.uint8).reshape(-1, 3)
    assert len(frames) == 2 * WAVEFORM_RATE
    middle = frames[50:-50].max(axis=0)
    assert middle[band] > 200
    assert all(middle[other] < 20 for other in range(3) if other != band)


def test_bands_add_back_up_to_the_original():
    """Nothing is lost or shifted in time by splitting."""
    noise = np.random.default_rng(0).normal(0, 0.1, 5001)
    assert np.allclose(sum(splitBands(noise, RATE)), noise)


def test_silence_and_bad_input():
    """Silence stays at zero; empty and stereo input are refused."""
    assert set(buildWaveform(np.zeros(RATE), RATE)) == {0}
    with pytest.raises(ValueError):
        splitBands(np.array([]), RATE)
    with pytest.raises(ValueError):
        splitBands(np.zeros((10, 2)), RATE)
