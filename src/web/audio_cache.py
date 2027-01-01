"""
Decoded audio and measurements for the web app, kept on disk so reopening a track is instant.

Everything in the cache folder can be rebuilt, so it is safe to delete. Entries are named after
the file's path, size, date and timing offset, so a changed file is never served stale.
"""

from __future__ import annotations

import hashlib
import threading
from pathlib import Path

import numpy as np

from ..audio_decode import ANALYSIS_RATE, decodeSamples, decodeToWav, mp3OffsetSeconds
from ..grid_fit import onsetSignal
from ..waveform import buildWaveform

# A decoded track is about 50 MB, so only the most recent ones are kept.
MAX_CACHED_WAVS = 12

# Analysis uses a lot of memory, so it runs one track at a time.
_lock = threading.Lock()


class AudioCache:
    """Builds and serves cached files for source audio. `folder` holds all of them."""

    def __init__(self, folder: Path):
        """
        Args:
            folder (Path): An existing folder to cache in.
        """
        self.folder = folder

    def _file(self, source: Path, suffix: str) -> Path:
        """
        The cache file for a source and kind of data.

        Args:
            source (Path): The source audio file. Must exist.
            suffix (str): Extension naming the kind, such as ".wav".

        Returns:
            Path: The cache file, which may not exist yet.
        """
        stat = source.stat()
        identity = f"{source}|{stat.st_size}|{stat.st_mtime_ns}|{mp3OffsetSeconds(source)}"
        return self.folder / (hashlib.sha1(identity.encode()).hexdigest() + suffix)

    def wav(self, source: Path) -> Path:
        """
        A WAV copy of the audio for the browser.

        Args:
            source (Path): The source audio file.

        Returns:
            Path: The WAV file.

        Raises:
            ValueError: If the audio can't be decoded.
        """
        target = self._file(source, ".wav")
        with _lock:
            if target.exists():
                target.touch()  # marks it as recently used
            else:
                decodeToWav(source, target)
                self._prune()
        return target

    def _prune(self) -> None:
        """Delete the least recently used WAVs beyond the limit."""
        wavs = sorted(self.folder.glob("*.wav"), key=lambda f: f.stat().st_mtime, reverse=True)
        for old in wavs[MAX_CACHED_WAVS:]:
            old.unlink(missing_ok=True)

    def mono(self, source: Path) -> np.ndarray:
        """
        Mono analysis samples. Not cached; decoding takes about a second.

        Args:
            source (Path): The source audio file.

        Returns:
            np.ndarray: 1-D samples at ANALYSIS_RATE.
        """
        return decodeSamples(source, ANALYSIS_RATE, 1)[:, 0]

    def waveform(self, source: Path) -> bytes:
        """
        The packed waveform for drawing (see waveform.buildWaveform).

        Args:
            source (Path): The source audio file.

        Returns:
            bytes: Three bytes per frame.
        """
        target = self._file(source, ".wave")
        with _lock:
            if not target.exists():
                target.write_bytes(buildWaveform(self.mono(source), ANALYSIS_RATE))
        return target.read_bytes()

    def onsets(self, source: Path) -> np.ndarray:
        """
        The onset signal used by the grid tools (see grid_fit.onsetSignal).

        Args:
            source (Path): The source audio file.

        Returns:
            np.ndarray: One value per millisecond.
        """
        target = self._file(source, ".npy")
        with _lock:
            if not target.exists():
                np.save(target, onsetSignal(self.mono(source), ANALYSIS_RATE).astype(np.float32))
        return np.load(target)
