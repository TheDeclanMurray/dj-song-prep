"""
Load and validate the user's settings.toml.

settings.toml holds the cue timing, labels and colours described in docs/CUE-SPEC.md. This
module reads that file into a validated Settings object so the rest of the tool can rely on
the values being present and in range, rather than re-checking them everywhere.

Uses tomllib from the standard library (Python 3.11+), so no third-party dependency.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path

# Defaults mirror the settings table in docs/CUE-SPEC.md. They are applied when a key is
# absent from settings.toml, so an incomplete file still produces a usable configuration.
DEFAULT_LEAD_IN_BARS = 0
DEFAULT_MATCH_HOT_CUES = True
DEFAULT_MAX_MEMORY_CUES = 10
DEFAULT_OVERWRITE_EXISTING = False
DEFAULT_PHRASE_BARS = 8
DEFAULT_MIN_BREAKDOWN_BARS = 8
DEFAULT_MIN_CONFIDENCE = 0.6

# A colour channel in the XML is a single byte.
COLOUR_MIN = 0
COLOUR_MAX = 255


@dataclass
class Settings:
    """
    Validated, in-memory copy of settings.toml.

    Every field is guaranteed to be present and in range once this object exists, because
    loadSettings validates on construction. See docs/CUE-SPEC.md for what each one does.

    Attributes:
        leadInBars (int): Bars before a section to place its memory cue. Must be >= 0.
        matchHotCues (bool): Also drop memory cues at the hot-cue spots.
        maxMemoryCues (int): Most memory cues per track. Must be >= 1.
        overwriteExisting (bool): Replace existing cues instead of only filling gaps.
        phraseBars (int): Phrase length used for snapping. Must be >= 1.
        minBreakdownBars (int): Shortest stretch that counts as a breakdown. Must be >= 1.
        minConfidence (float): Below this a cue slot is left empty. Must be 0.0-1.0.
        labels (dict[str, str]): Section key -> label text.
        colours (dict[str, tuple[int, int, int]]): Section key -> (r, g, b) hot-cue colour.
    """

    leadInBars: int = DEFAULT_LEAD_IN_BARS
    matchHotCues: bool = DEFAULT_MATCH_HOT_CUES
    maxMemoryCues: int = DEFAULT_MAX_MEMORY_CUES
    overwriteExisting: bool = DEFAULT_OVERWRITE_EXISTING
    phraseBars: int = DEFAULT_PHRASE_BARS
    minBreakdownBars: int = DEFAULT_MIN_BREAKDOWN_BARS
    minConfidence: float = DEFAULT_MIN_CONFIDENCE
    labels: dict[str, str] = field(default_factory=dict)
    colours: dict[str, tuple[int, int, int]] = field(default_factory=dict)


def _validateColour(sectionKey: str, value: object) -> tuple[int, int, int]:
    """
    Check one [colors] entry and convert it to an (r, g, b) tuple.

    Args:
        sectionKey (str): The section this colour belongs to, for error messages.
        value (object): The raw TOML value, expected to be a 3-item list of ints 0-255.

    Returns:
        tuple[int, int, int]: The validated (red, green, blue) triple.

    Raises:
        ValueError: If the value is not three integers each within COLOUR_MIN..COLOUR_MAX.
    """
    # Must be a 3-element sequence (TOML arrays parse to lists).
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise ValueError(
            f"colors.{sectionKey} must be a list of three integers [r, g, b], got {value!r}"
        )

    # Each channel must be an int in byte range. bool is a subclass of int in Python, so
    # reject it explicitly to avoid True/False sneaking in as 1/0.
    channels = []
    for channel in value:
        if isinstance(channel, bool) or not isinstance(channel, int):
            raise ValueError(f"colors.{sectionKey} channels must be integers, got {value!r}")
        if not (COLOUR_MIN <= channel <= COLOUR_MAX):
            raise ValueError(
                f"colors.{sectionKey} channels must be {COLOUR_MIN}-{COLOUR_MAX}, got {channel}"
            )
        channels.append(channel)

    return (channels[0], channels[1], channels[2])


def loadSettings(path: str | Path) -> Settings:
    """
    Read settings.toml from disk and return a validated Settings object.

    Missing keys fall back to the module defaults, so a partial file is allowed. Present
    keys are range-checked; anything out of range raises rather than being silently fixed,
    because a bad setting should be seen and corrected, not papered over.

    Args:
        path (str | Path): Path to the settings.toml file. Must exist.

    Returns:
        Settings: The validated settings.

    Raises:
        FileNotFoundError: If `path` does not exist.
        ValueError: If any present setting is the wrong type or out of range.
    """
    settingsPath = Path(path)

    # Fail loudly if the file is missing rather than running on silent defaults: the user
    # pointed us at a settings file, so its absence is a real error, not a "use defaults" cue.
    if not settingsPath.is_file():
        raise FileNotFoundError(f"settings file not found: {settingsPath}")

    # Parse the TOML. tomllib raises tomllib.TOMLDecodeError on malformed input, which we
    # let propagate: a broken config file must stop the run.
    with settingsPath.open("rb") as handle:
        raw = tomllib.load(handle)

    settings = Settings()

    # --- scalar settings, each range-checked against its documented constraint ---
    settings.leadInBars = _requireNonNegativeInt(raw, "lead_in_bars", DEFAULT_LEAD_IN_BARS)
    settings.matchHotCues = _requireBool(raw, "match_hot_cues", DEFAULT_MATCH_HOT_CUES)
    settings.maxMemoryCues = _requirePositiveInt(raw, "max_memory_cues", DEFAULT_MAX_MEMORY_CUES)
    settings.overwriteExisting = _requireBool(
        raw, "overwrite_existing", DEFAULT_OVERWRITE_EXISTING
    )
    settings.phraseBars = _requirePositiveInt(raw, "phrase_bars", DEFAULT_PHRASE_BARS)
    settings.minBreakdownBars = _requirePositiveInt(
        raw, "min_breakdown_bars", DEFAULT_MIN_BREAKDOWN_BARS
    )

    # min_confidence is a probability-like fraction, so it is bounded to 0.0-1.0.
    minConfidence = raw.get("min_confidence", DEFAULT_MIN_CONFIDENCE)
    if isinstance(minConfidence, bool) or not isinstance(minConfidence, (int, float)):
        raise ValueError(f"min_confidence must be a number, got {minConfidence!r}")
    if not (0.0 <= minConfidence <= 1.0):
        raise ValueError(f"min_confidence must be 0.0-1.0, got {minConfidence}")
    settings.minConfidence = float(minConfidence)

    # --- labels: a flat table of section key -> text ---
    labels = raw.get("labels", {})
    if not isinstance(labels, dict):
        raise ValueError(f"[labels] must be a table, got {labels!r}")
    for key, text in labels.items():
        if not isinstance(text, str):
            raise ValueError(f"labels.{key} must be a string, got {text!r}")
    settings.labels = dict(labels)

    # --- colours: section key -> [r, g, b] ---
    colours = raw.get("colors", {})
    if not isinstance(colours, dict):
        raise ValueError(f"[colors] must be a table, got {colours!r}")
    settings.colours = {
        key: _validateColour(key, value) for key, value in colours.items()
    }

    return settings


def _requireBool(raw: dict, key: str, default: bool) -> bool:
    """
    Read a boolean setting, falling back to a default when absent.

    Args:
        raw (dict): The parsed TOML table.
        key (str): Setting name to read.
        default (bool): Value to use when `key` is absent.

    Returns:
        bool: The validated boolean.

    Raises:
        ValueError: If the key is present but not a boolean.
    """
    if key not in raw:
        return default
    value = raw[key]
    if not isinstance(value, bool):
        raise ValueError(f"{key} must be true or false, got {value!r}")
    return value


def _requireNonNegativeInt(raw: dict, key: str, default: int) -> int:
    """
    Read an integer setting that must be >= 0, falling back to a default when absent.

    Args:
        raw (dict): The parsed TOML table.
        key (str): Setting name to read.
        default (int): Value to use when `key` is absent.

    Returns:
        int: The validated integer.

    Raises:
        ValueError: If the key is present but not an int, or is negative.
    """
    if key not in raw:
        return default
    value = raw[key]
    # Reject bool explicitly (bool is an int subclass) and negatives.
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{key} must be an integer, got {value!r}")
    if value < 0:
        raise ValueError(f"{key} must be >= 0, got {value}")
    return value


def _requirePositiveInt(raw: dict, key: str, default: int) -> int:
    """
    Read an integer setting that must be >= 1, falling back to a default when absent.

    Args:
        raw (dict): The parsed TOML table.
        key (str): Setting name to read.
        default (int): Value to use when `key` is absent.

    Returns:
        int: The validated integer.

    Raises:
        ValueError: If the key is present but not an int, or is less than 1.
    """
    if key not in raw:
        return default
    value = raw[key]
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{key} must be an integer, got {value!r}")
    if value < 1:
        raise ValueError(f"{key} must be >= 1, got {value}")
    return value
