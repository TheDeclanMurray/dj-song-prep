"""
Unit tests for settings.toml loading and validation.

Each test writes a tiny TOML file to a temp path (pytest's tmp_path) so nothing touches
the real settings.toml.
"""

import pytest

from src.config import loadSettings


def _writeSettings(tmp_path, text):
    """
    Write TOML text to a temp settings file and return its path.

    Args:
        tmp_path: pytest temp directory fixture.
        text (str): TOML content.

    Returns:
        pathlib.Path: Path to the written file.
    """
    path = tmp_path / "settings.toml"
    path.write_text(text, encoding="utf-8")
    return path


def test_defaults_when_keys_absent(tmp_path):
    """An empty file loads the documented defaults."""
    path = _writeSettings(tmp_path, "")
    settings = loadSettings(path)
    assert settings.leadInBars == 0
    assert settings.matchHotCues is True
    assert settings.maxMemoryCues == 10
    assert settings.minConfidence == pytest.approx(0.6)


def test_reads_valid_values(tmp_path):
    """Present keys override the defaults and parse into the right types."""
    path = _writeSettings(
        tmp_path,
        """
        lead_in_bars = 16
        match_hot_cues = false
        max_memory_cues = 8
        min_confidence = 0.8
        [labels]
        drop1 = "THE DROP"
        [colors]
        start = [40, 226, 20]
        """,
    )
    settings = loadSettings(path)
    assert settings.leadInBars == 16
    assert settings.matchHotCues is False
    assert settings.maxMemoryCues == 8
    assert settings.minConfidence == pytest.approx(0.8)
    assert settings.labels["drop1"] == "THE DROP"
    assert settings.colours["start"] == (40, 226, 20)


def test_missing_file_raises(tmp_path):
    """Pointing at a file that does not exist raises rather than using defaults."""
    with pytest.raises(FileNotFoundError):
        loadSettings(tmp_path / "nope.toml")


def test_negative_lead_in_bars_rejected(tmp_path):
    """lead_in_bars must be >= 0."""
    path = _writeSettings(tmp_path, "lead_in_bars = -1")
    with pytest.raises(ValueError):
        loadSettings(path)


def test_confidence_out_of_range_rejected(tmp_path):
    """min_confidence must be within 0.0-1.0."""
    path = _writeSettings(tmp_path, "min_confidence = 1.5")
    with pytest.raises(ValueError):
        loadSettings(path)


def test_max_memory_cues_must_be_positive(tmp_path):
    """max_memory_cues must be >= 1."""
    path = _writeSettings(tmp_path, "max_memory_cues = 0")
    with pytest.raises(ValueError):
        loadSettings(path)


def test_colour_out_of_range_rejected(tmp_path):
    """A colour channel above 255 is rejected."""
    path = _writeSettings(tmp_path, "[colors]\nstart = [0, 300, 0]")
    with pytest.raises(ValueError):
        loadSettings(path)


def test_colour_wrong_length_rejected(tmp_path):
    """A colour must have exactly three channels."""
    path = _writeSettings(tmp_path, "[colors]\nstart = [0, 0]")
    with pytest.raises(ValueError):
        loadSettings(path)


def test_boolean_type_enforced(tmp_path):
    """A non-boolean for a boolean setting is rejected."""
    path = _writeSettings(tmp_path, "match_hot_cues = 1")
    with pytest.raises(ValueError):
        loadSettings(path)
