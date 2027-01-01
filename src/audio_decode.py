"""
Decode audio files with ffmpeg.

Everything that needs samples goes through here: the browser player (a cached WAV), the
waveform and grid fitter (mono float samples) and the extended-edit renderer (stereo float
samples). Source audio is only ever read.

Using one decoder everywhere matters for timing: the waveform, the player and the cues all
share the same zero point.
"""

from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

import numpy as np

# Sample rate used for analysis. Plenty for onsets and a coloured waveform.
ANALYSIS_RATE = 22050

# Environment variable holding the MP3 timing correction in milliseconds (see mp3OffsetSeconds).
MP3_OFFSET_ENV = "MP3_OFFSET_MS"
MP3_SUFFIX = ".mp3"

# The extended-edit renderer always works in stereo.
STEREO_CHANNELS = 2


@dataclass
class AudioInfo:
    """
    Basic facts about an audio file, read from its first audio stream.

    Attributes:
        sampleRate (int): Native sample rate in Hz.
        channels (int): Number of channels.
        duration (float): Length in seconds.
        tags (dict[str, str]): File tags with lower-case keys (title, artist, genre...).
    """

    sampleRate: int
    channels: int
    duration: float
    tags: dict[str, str]


def mp3OffsetSeconds(path: Path) -> float:
    """
    Timing correction for a file, in seconds.

    rekordbox and ffmpeg can disagree on where an MP3 starts, because encoders add a short
    silent lead-in. A positive MP3_OFFSET_MS pads the start so positions match rekordbox; a
    negative one trims it. Other formats never need this.

    Args:
        path (Path): The audio file.

    Returns:
        float: Seconds to shift by; 0.0 for anything that is not an MP3.

    Raises:
        ValueError: If MP3_OFFSET_MS is set but is not a number.
    """
    if path.suffix.lower() != MP3_SUFFIX:
        return 0.0
    return float(os.environ.get(MP3_OFFSET_ENV) or 0) / 1000.0


def _run(command: list[str]) -> bytes:
    """
    Run an ffmpeg/ffprobe command and return its stdout.

    Args:
        command (list[str]): Program and arguments (never passed through a shell).

    Returns:
        bytes: Captured stdout.

    Raises:
        ValueError: If the command fails, with the tool's own message.
    """
    result = subprocess.run(command, capture_output=True, check=False)
    if result.returncode != 0:
        message = result.stderr.decode("utf-8", "replace").strip()
        raise ValueError(f"{command[0]} failed: {message}")
    return result.stdout


def probeAudio(path: Path) -> AudioInfo:
    """
    Read an audio file's format, duration and tags.

    Args:
        path (Path): The audio file. Must exist.

    Returns:
        AudioInfo: The file's details.

    Raises:
        ValueError: If the file has no readable audio stream.
    """
    output = _run([
        "ffprobe", "-v", "error", "-select_streams", "a:0",
        "-show_entries", "stream=sample_rate,channels:stream_tags:format=duration:format_tags",
        "-of", "json", str(path),
    ])
    data = json.loads(output)
    if not data.get("streams"):
        raise ValueError(f"no audio stream in {path.name}")
    stream = data["streams"][0]
    container = data.get("format", {})

    # Most formats keep tags on the container; some (such as Ogg) keep them on the stream.
    tags = {**stream.get("tags", {}), **container.get("tags", {})}
    return AudioInfo(
        sampleRate=int(stream["sample_rate"]),
        channels=int(stream["channels"]),
        duration=float(container["duration"]),
        tags={key.lower(): value for key, value in tags.items()},
    )


def _offsetFilter(path: Path) -> list[str]:
    """
    ffmpeg arguments that apply the MP3 timing correction.

    Args:
        path (Path): The audio file.

    Returns:
        list[str]: An "-af" argument pair, or an empty list when no shift is needed.
    """
    offset = mp3OffsetSeconds(path)
    if offset > 0:
        return ["-af", f"adelay={offset * 1000:.3f}:all=1"]
    if offset < 0:
        return ["-af", f"atrim=start={-offset:.6f},asetpts=PTS-STARTPTS"]
    return []


def decodeToWav(source: Path, target: Path) -> None:
    """
    Decode an audio file to a 16-bit WAV at its native sample rate, for the browser player.

    Written to a temporary name first so a cancelled decode never leaves a broken cache file.

    Args:
        source (Path): The audio file to read.
        target (Path): Where to write the WAV. Its folder must exist.

    Returns:
        None

    Raises:
        ValueError: If ffmpeg cannot decode the file.
    """
    partial = target.with_suffix(f".{os.getpid()}.part")
    try:
        _run([
            "ffmpeg", "-v", "error", "-y", "-i", str(source), "-map", "0:a:0",
            *_offsetFilter(source), "-c:a", "pcm_s16le", "-f", "wav", str(partial),
        ])
        partial.replace(target)
    finally:
        partial.unlink(missing_ok=True)


def decodeSamples(source: Path, sampleRate: int, channels: int) -> np.ndarray:
    """
    Decode an audio file to float samples in memory.

    Args:
        source (Path): The audio file to read.
        sampleRate (int): Output sample rate in Hz. Must be > 0.
        channels (int): Output channel count, 1 or 2.

    Returns:
        np.ndarray: float32 array of shape (frames, channels).

    Raises:
        ValueError: If the arguments are out of range or the file cannot be decoded.
    """
    if sampleRate <= 0 or channels not in (1, STEREO_CHANNELS):
        raise ValueError(f"bad decode format: {sampleRate} Hz, {channels} channel(s)")
    raw = _run([
        "ffmpeg", "-v", "error", "-i", str(source), "-map", "0:a:0", *_offsetFilter(source),
        "-ac", str(channels), "-ar", str(sampleRate), "-f", "f32le", "-",
    ])
    return np.frombuffer(raw, dtype="<f4").reshape(-1, channels)
