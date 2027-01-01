"""
A rekordbox export combined with the user's saved edits.

The export XML is never changed. Each edited track gets its own JSON file in data/edits, which
is laid over the export when the track is opened. Tracks added in this app (extended edits and
songs rekordbox doesn't have yet) exist only as such a file until they are imported.

Edits are tied to the audio file's location, so they carry over when a fresh export is loaded.
"""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel

from ..models import Track
from ..rekordbox_xml import readCollection, writeCollection
from .paths import AppPaths
from .state import (
    TrackState,
    averageBpm,
    changedAttributes,
    cueList,
    stateFromTrack,
    tempoMarkers,
)

KEY_LENGTH = 16

# TrackIDs for new tracks: a 9-digit range, then nudged if the library already uses one.
NEW_ID_START = 100_000_000
NEW_ID_RANGE = 900_000_000

# Track status shown in the UI.
STATUS_CLEAN = "clean"  # same as rekordbox
STATUS_EDITED = "edited"  # changed here, not yet in rekordbox
STATUS_CONFLICT = "conflict"  # changed here, and changed in rekordbox since
STATUS_NEW = "new"  # not in rekordbox yet


class SavedEdit(BaseModel):
    """
    One track's edit as stored on disk.

    Attributes:
        location (str): The track's rekordbox location URL.
        baseFingerprint (str): Fingerprint of rekordbox's version when editing began. Empty for
            a track rekordbox doesn't have.
        state (TrackState): The edited grid, cues and tags.
        newAttributes (dict[str, str] | None): TRACK attributes (Name, Artist...) for a track
            added here; None for a track that came from the export.
        isExtended (bool): True when the audio file was created by this app.
        updatedAt (str): When it was last saved, ISO 8601 UTC.
    """

    location: str
    baseFingerprint: str = ""
    state: TrackState
    newAttributes: dict[str, str] | None = None
    isExtended: bool = False
    updatedAt: str = ""


@dataclass
class Entry:
    """
    One track as the UI sees it.

    Attributes:
        key (str): Id used in URLs and file names.
        track (Track): The track as exported, or a bare track for a new one.
        base (TrackState): State before edits.
        state (TrackState): State with edits applied.
        status (str): One of the STATUS_ values.
        edit (SavedEdit | None): The saved edit, when there is one in effect.
    """

    key: str
    track: Track
    base: TrackState
    state: TrackState
    status: str
    edit: SavedEdit | None


def trackKey(location: str) -> str:
    """
    The id for a track, derived from its file location.

    Args:
        location (str): The track's rekordbox location URL.

    Returns:
        str: A short hex id, safe in URLs and file names.
    """
    return hashlib.sha1(location.encode()).hexdigest()[:KEY_LENGTH]


class Library:
    """
    Reads one export and the edits that apply to it.

    Build a new one per request: it is cheap, because parsed exports are cached by
    modification time, and it always reflects what is on disk.
    """

    _parsed: dict[Path, tuple[int, list[Track]]] = {}

    def __init__(self, paths: AppPaths, name: str):
        """
        Open an export.

        Args:
            paths (AppPaths): The app's folders.
            name (str): File name of an XML directly inside the data folder.

        Raises:
            FileNotFoundError: If there is no such export. Checking against the folder listing
                also blocks names that try to point elsewhere.
        """
        if name not in listLibraries(paths):
            raise FileNotFoundError(f"no library named {name!r} in the data folder")
        self.paths = paths
        self.file = paths.data / name

    def _tracks(self) -> list[Track]:
        """
        Tracks in the export, parsed once per version of the file.

        Returns:
            list[Track]: Shared objects; callers must not modify them.
        """
        modified = self.file.stat().st_mtime_ns
        cached = self._parsed.get(self.file)
        if cached is None or cached[0] != modified:
            cached = (modified, readCollection(self.file))
            self._parsed[self.file] = cached
        return cached[1]

    def _editFile(self, key: str) -> Path:
        """
        Where a track's edit is stored.

        Args:
            key (str): A key from trackKey.

        Returns:
            Path: The JSON file, which may not exist.
        """
        return self.paths.edits / f"{key}.json"

    def _loadEdits(self) -> dict[str, SavedEdit]:
        """
        Read every saved edit.

        Returns:
            dict[str, SavedEdit]: Edits by track key.

        Raises:
            ValueError: If a file is damaged, naming it, so an edit is never silently lost.
        """
        edits = {}
        for file in self.paths.edits.glob("*.json"):
            try:
                edits[file.stem] = SavedEdit.model_validate_json(file.read_text("utf-8"))
            except ValueError as error:
                raise ValueError(f"saved edit {file.name} is damaged: {error}") from error
        return edits

    def entries(self) -> list[Entry]:
        """
        Every track: the export's, plus ones added here that it doesn't have.

        Returns:
            list[Entry]: New tracks first, then export order.
        """
        edits = self._loadEdits()
        exported = []
        for track in self._tracks():
            key = trackKey(track.location)
            exported.append(self._combine(key, track, edits.pop(key, None)))

        # Whatever is left belongs to tracks missing from this export. Only new ones can be
        # shown; other edits stay on disk for the export that has their track.
        usedIds = {track.trackId for track in self._tracks()}
        added = []
        for key, edit in edits.items():
            if edit.newAttributes is not None:
                added.append(self._newEntry(key, edit, usedIds))
        return added + exported

    def _combine(self, key: str, track: Track, edit: SavedEdit | None) -> Entry:
        """
        Lay an edit over an exported track and work out its status.

        Args:
            key (str): The track's key.
            track (Track): The exported track.
            edit (SavedEdit | None): Its saved edit, if any.

        Returns:
            Entry: The combined track.
        """
        base = stateFromTrack(track)
        # An edit that matches the export has been imported already, so nothing is pending.
        if edit is None or edit.state == base:
            return Entry(key, track, base, base, STATUS_CLEAN, None)
        isCurrent = edit.baseFingerprint == base.fingerprint()
        status = STATUS_EDITED if isCurrent else STATUS_CONFLICT
        return Entry(key, track, base, edit.state, status, edit)

    def _newEntry(self, key: str, edit: SavedEdit, usedIds: set[str]) -> Entry:
        """
        Build an entry for a track that exists only in this app.

        Args:
            key (str): The track's key.
            edit (SavedEdit): Its saved data, with newAttributes set.
            usedIds (set[str]): TrackIDs already taken; the new one is added to it.

        Returns:
            Entry: The new track.
        """
        number = NEW_ID_START + int(key, 16) % NEW_ID_RANGE
        while str(number) in usedIds:
            number += 1
        usedIds.add(str(number))
        attributes = dict(edit.newAttributes)
        track = Track(
            trackId=str(number),
            name=attributes.get("Name", ""),
            artist=attributes.get("Artist", ""),
            location=edit.location,
            attributes=attributes,
        )
        return Entry(key, track, TrackState(), edit.state, STATUS_NEW, edit)

    def entry(self, key: str) -> Entry:
        """
        Find one track.

        Args:
            key (str): A key from trackKey.

        Returns:
            Entry: The track.

        Raises:
            FileNotFoundError: If the library has no such track.
        """
        for entry in self.entries():
            if entry.key == key:
                return entry
        raise FileNotFoundError("that track is not in this library")

    def saveState(self, key: str, state: TrackState, rebase: bool = False) -> Entry:
        """
        Save an edit to a track.

        Args:
            key (str): The track's key.
            state (TrackState): The new grid, cues and tags.
            rebase (bool): True when the user chose to keep their version after rekordbox's
                copy changed too.

        Returns:
            Entry: The track with the edit applied.

        Raises:
            FileNotFoundError: If the library has no such track.
            ValueError: If the edit would erase the grid or put a hot cue on a loop's pad.
        """
        entry = self.entry(key)
        if entry.base.tempo and not state.tempo:
            raise ValueError("a track's beatgrid can be changed but not removed")
        loopPads = {loop["num"] for loop in loopsOf(entry.track)}
        if any(cue.num in loopPads for cue in state.cues if cue.num >= 0):
            raise ValueError("that pad already holds a loop from rekordbox")

        edit = entry.edit or SavedEdit(
            location=entry.track.location,
            baseFingerprint=entry.base.fingerprint(),
            state=state,
        )
        edit.state = state
        if rebase:
            edit.baseFingerprint = entry.base.fingerprint()
        self.writeEdit(edit)
        return self.entry(key)

    def writeEdit(self, edit: SavedEdit) -> str:
        """
        Store an edit on disk.

        Args:
            edit (SavedEdit): The edit to store.

        Returns:
            str: The track's key.
        """
        key = trackKey(edit.location)
        edit.updatedAt = datetime.now(UTC).isoformat(timespec="seconds")
        # Write then rename, so a crash can't leave half a file.
        partial = self._editFile(key).with_suffix(".part")
        partial.write_text(edit.model_dump_json(indent=2), "utf-8")
        os.replace(partial, self._editFile(key))
        return key

    def discardEdit(self, key: str) -> None:
        """
        Drop a track's edit, going back to rekordbox's version.

        For an extended edit this also deletes the audio file this app created. No other audio
        file is ever deleted.

        Args:
            key (str): The track's key.

        Returns:
            None

        Raises:
            FileNotFoundError: If the library has no such track.
        """
        entry = self.entry(key)
        if entry.status == STATUS_NEW and entry.edit.isExtended:
            audio = self.paths.toLocal(entry.edit.location)
            if audio.is_relative_to(self.paths.extended.localPath.resolve()):
                audio.unlink()
        self._editFile(key).unlink(missing_ok=True)

    def export(self) -> dict[str, list[str]]:
        """
        Write every pending track to the XML that rekordbox imports.

        Tracks that also changed in rekordbox are held back, because importing them would undo
        that newer work.

        Returns:
            dict[str, list[str]]: Track names under "written" and "conflicts".

        Raises:
            ValueError: If there is nothing to write.
        """
        pending = [entry for entry in self.entries() if entry.status != STATUS_CLEAN]
        conflicts = [entry for entry in pending if entry.status == STATUS_CONFLICT]
        ready = [entry for entry in pending if entry.status != STATUS_CONFLICT]
        if not ready:
            raise ValueError("there are no edited tracks to export")
        writeCollection(self.paths.importFile, [exportTrack(entry) for entry in ready])
        return {
            "written": [entry.track.name for entry in ready],
            "conflicts": [entry.track.name for entry in conflicts],
        }


def exportTrack(entry: Entry) -> Track:
    """
    Build the track to write for an edited entry.

    Args:
        entry (Entry): The track with its edit.

    Returns:
        Track: A new object; the cached export is not modified.
    """
    source = entry.track
    markers = tempoMarkers(entry.state)
    gridEdited = entry.state.tempo != entry.base.tempo
    attributes = {**source.attributes, **changedAttributes(entry.base.tags, entry.state.tags)}
    if gridEdited:
        duration = float(trackAttribute(source, "TotalTime") or 0)
        attributes["AverageBpm"] = f"{averageBpm(markers, duration):.2f}"
    return Track(
        trackId=source.trackId, name=source.name, artist=source.artist,
        location=source.location, tempoMarkers=markers, cues=cueList(entry.state),
        rawElement=source.rawElement, gridEdited=gridEdited, attributes=attributes,
    )


def trackAttribute(track: Track, name: str) -> str:
    """
    Read a TRACK attribute the model doesn't cover, such as Tonality.

    Args:
        track (Track): The track.
        name (str): Attribute name.

    Returns:
        str: Its value, or "" when absent.
    """
    if track.rawElement is not None:
        return track.rawElement.get(name, "")
    return track.attributes.get(name) or ""


def loopsOf(track: Track) -> list[dict]:
    """
    Loops and other non-cue marks. They are shown but can't be edited here.

    Args:
        track (Track): The track.

    Returns:
        list[dict]: name, start, end (or None) and num for each.
    """
    if track.rawElement is None:
        return []
    return [
        {
            "name": mark.get("Name", ""),
            "start": float(mark.get("Start", 0)),
            "end": float(mark.get("End")) if mark.get("End") else None,
            "num": int(mark.get("Num", -1)),
        }
        for mark in track.rawElement.findall("POSITION_MARK")
        if mark.get("Type", "0") != "0"
    ]


def listLibraries(paths: AppPaths) -> list[str]:
    """
    XML files in the data folder, newest first.

    Args:
        paths (AppPaths): The app's folders.

    Returns:
        list[str]: File names.
    """
    files = [file for file in paths.data.glob("*.xml") if file.is_file()]
    return [file.name for file in sorted(files, key=lambda f: f.stat().st_mtime, reverse=True)]
