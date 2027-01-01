"""
Add tracks that rekordbox doesn't have yet: extended edits, and songs dropped into the app.
"""

from __future__ import annotations

import os
import re
import unicodedata
from pathlib import Path

from ..audio_decode import ANALYSIS_RATE, STEREO_CHANNELS, decodeSamples, probeAudio
from ..extend import ExtendPlan, extendCues, extendGrid, renderExtended, validatePlan, writeAiff
from ..grid_fit import estimateDownbeat, fitGrid
from .audio_cache import AudioCache
from .library import Entry, Library, SavedEdit, trackAttribute, trackKey
from .paths import AppPaths
from .state import (
    CueState,
    TagState,
    TempoState,
    TrackState,
    cueList,
    tempoMarkers,
)

EXTENDED_SUFFIX = " (Extended)"
# Characters that Mac, Windows or a USB stick's file system won't accept in a file name.
UNSAFE_NAME = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
MAX_FILE_NAME = 150

# TRACK attributes that still describe the song after it has been extended.
COPIED_ATTRIBUTES = ("Album", "Composer", "Remixer", "Mix", "Year", "Tonality")

KIND_BY_SUFFIX = {
    ".mp3": "MP3 File", ".aif": "AIFF File", ".aiff": "AIFF File", ".wav": "WAV File",
    ".flac": "FLAC File", ".m4a": "M4A File",
}


def _fileAttributes(file: Path) -> dict[str, str]:
    """
    TRACK attributes that describe an audio file itself.

    Args:
        file (Path): The audio file.

    Returns:
        dict[str, str]: Kind, Size, TotalTime and SampleRate.
    """
    info = probeAudio(file)
    return {
        "Kind": KIND_BY_SUFFIX.get(file.suffix.lower(), ""),
        "Size": str(file.stat().st_size),
        "TotalTime": str(round(info.duration)),
        "SampleRate": str(info.sampleRate),
    }


def createExtended(library: Library, entry: Entry, plan: ExtendPlan) -> str:
    """
    Render an extended edit of a track and add it to the library.

    Args:
        library (Library): The open library.
        entry (Entry): The song to extend, with its edits.
        plan (ExtendPlan): What to loop.

    Returns:
        str: The new track's key.

    Raises:
        ValueError: If the plan doesn't fit, or the track has no grid.
        FileExistsError: If this song already has an extended edit.
    """
    source = library.paths.toLocal(entry.track.location)
    info = probeAudio(source)
    validatePlan(plan, info.duration)
    grid = extendGrid(tempoMarkers(entry.state), plan)

    # Name the file after the song, and check early: rendering takes a few seconds.
    title = entry.track.name + EXTENDED_SUFFIX
    label = f"{entry.track.artist} - {title}" if entry.track.artist else title
    fileName = UNSAFE_NAME.sub("_", label)[:MAX_FILE_NAME].strip(" .") + ".aiff"
    target = library.paths.extended.localPath / fileName
    if target.exists():
        raise FileExistsError(f"{fileName} already exists. Delete that version first")

    samples = decodeSamples(source, info.sampleRate, STEREO_CHANNELS)
    audio = renderExtended(samples, info.sampleRate, plan)
    tags = entry.state.tags
    writeAiff(target, audio, info.sampleRate, {
        "title": title, "artist": entry.track.artist, "genre": tags.genre,
        "album": trackAttribute(entry.track, "Album"), "comment": tags.comments,
    })

    copied = {name: trackAttribute(entry.track, name) for name in COPIED_ATTRIBUTES}
    return library.writeEdit(SavedEdit(
        location=library.paths.toLocation(target, library.paths.extended),
        state=TrackState(
            tempo=[TempoState(**vars(marker)) for marker in grid],
            cues=[
                CueState(name=cue.name, start=cue.start, num=cue.num,
                         colour=None if cue.red is None else (cue.red, cue.green, cue.blue))
                for cue in extendCues(cueList(entry.state), plan)
            ],
            tags=tags,
        ),
        newAttributes={
            "Name": title, "Artist": entry.track.artist,
            **{name: value for name, value in copied.items() if value},
            **_fileAttributes(target),
        },
        isExtended=True,
    ))


def findInMusic(paths: AppPaths, name: str, size: int) -> Path:
    """
    Find a file in the music folder by name and size.

    A browser doesn't reveal where a dropped file came from, so this looks it up.

    Args:
        paths (AppPaths): The app's folders.
        name (str): The file's name, without a folder.
        size (int): Its size in bytes.

    Returns:
        Path: The matching file.

    Raises:
        FileNotFoundError: If it isn't there. rekordbox needs the file to have a lasting home,
            so the app doesn't make its own copy.
    """
    wanted = unicodedata.normalize("NFC", name)
    for folder, _, files in os.walk(paths.music.localPath):
        for fileName in files:
            if unicodedata.normalize("NFC", fileName) == wanted:
                match = Path(folder) / fileName
                if match.stat().st_size == size:
                    return match
    raise FileNotFoundError(f"{name} isn't in your music folder. Move it there, then drop it again")


def addSong(library: Library, cache: AudioCache, file: Path) -> str:
    """
    Open a song from the music folder, adding it with an estimated grid if it is new.

    Args:
        library (Library): The open library.
        cache (AudioCache): For the audio measurements.
        file (Path): A file inside the music folder.

    Returns:
        str: The track's key, whether it was already there or has just been added.

    Raises:
        ValueError: If the audio can't be read or has no steady beat to find.
    """
    # Compare real files, because the same location can be encoded in more than one way.
    for entry in library.entries():
        try:
            if library.paths.toLocal(entry.track.location) == file.resolve():
                return entry.key
        except (ValueError, FileNotFoundError):
            continue  # that track's audio isn't mounted, so it can't be this file

    info = probeAudio(file)
    fit = fitGrid(cache.onsets(file), 0, info.duration)
    downbeat = estimateDownbeat(cache.mono(file), ANALYSIS_RATE, fit.bpm, fit.beatTime)
    location = library.paths.toLocation(file, library.paths.music)
    library.writeEdit(SavedEdit(
        location=location,
        state=TrackState(
            tempo=[TempoState(inizio=downbeat, bpm=fit.bpm)],
            tags=TagState(genre=info.tags.get("genre", "")),
        ),
        newAttributes={
            "Name": info.tags.get("title") or file.stem,
            "Artist": info.tags.get("artist", ""),
            "Album": info.tags.get("album", ""),
            **_fileAttributes(file),
        },
    ))
    return trackKey(location)


