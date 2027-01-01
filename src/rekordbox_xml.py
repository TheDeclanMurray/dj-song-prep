"""
Read and write the rekordbox "Export Collection in xml format" file.

This is the only module that touches the XML format. It parses TRACK elements into the
Track/TempoMarker/Cue dataclasses, and writes a fresh collection file containing just the
processed tracks plus an "Auto Cues" playlist (docs/ARCHITECTURE.md).

Round-trip safety: a track parsed from a real export keeps its original XML element
(Track.rawElement). On write, that element is cloned and only its *cue* POSITION_MARK
children are replaced, so loops, grid markers and attributes the tool does not model are
preserved exactly. The source file is only ever read; output always goes to a new path.
"""

from __future__ import annotations

import copy
import xml.etree.ElementTree as ElementTree
from pathlib import Path

from .models import POSITION_MARK_TYPE_CUE, Cue, TempoMarker, Track

# XML tag and attribute names, kept as constants so a format typo surfaces in one place.
TAG_ROOT = "DJ_PLAYLISTS"
TAG_PRODUCT = "PRODUCT"
TAG_COLLECTION = "COLLECTION"
TAG_PLAYLISTS = "PLAYLISTS"
TAG_NODE = "NODE"
TAG_TRACK = "TRACK"
TAG_TEMPO = "TEMPO"
TAG_POSITION_MARK = "POSITION_MARK"

# Root document attributes written on output. Version mirrors the DJ_PLAYLISTS schema
# version rekordbox uses for XML exports.
ROOT_VERSION = "1.0.0"
PRODUCT_NAME = "DJ Auto Cues"
PRODUCT_VERSION = "0.1"
PRODUCT_COMPANY = "dj-song-prep"

# PLAYLISTS node Type values: 0 is a folder, 1 is a playlist of tracks. KeyType 0 means
# the playlist references tracks by their TrackID.
NODE_TYPE_FOLDER = "0"
NODE_TYPE_PLAYLIST = "1"
NODE_KEY_TYPE_TRACK_ID = "0"

# Default name of the playlist that collects the processed tracks for easy importing.
DEFAULT_PLAYLIST_NAME = "Auto Cues"

# Decimal places for positions written to the XML. Milliseconds are well below grid
# resolution and match the precision rekordbox itself writes.
POSITION_DECIMALS = 3


def readCollection(path: str | Path) -> list[Track]:
    """
    Parse a rekordbox collection XML export into Track objects.

    The source file is opened read-only and never modified.

    Args:
        path (str | Path): Path to the exported collection XML. Must exist and be a
            DJ_PLAYLISTS document.

    Returns:
        list[Track]: One Track per TRACK element in the collection, in file order.

    Raises:
        FileNotFoundError: If `path` does not exist.
        ValueError: If the document is not a DJ_PLAYLISTS file or has no COLLECTION.
        xml.etree.ElementTree.ParseError: If the file is not well-formed XML.
    """
    xmlPath = Path(path)
    if not xmlPath.is_file():
        raise FileNotFoundError(f"collection XML not found: {xmlPath}")

    # Parse the whole document; exports are small enough to hold in memory.
    tree = ElementTree.parse(xmlPath)
    root = tree.getroot()

    # Guard: make sure this is actually a rekordbox export before trusting its shape.
    if root.tag != TAG_ROOT:
        raise ValueError(
            f"not a rekordbox XML export (root is <{root.tag}>, expected <{TAG_ROOT}>)"
        )

    collection = root.find(TAG_COLLECTION)
    if collection is None:
        raise ValueError("rekordbox XML has no <COLLECTION> element")

    # Convert each TRACK element into a Track dataclass.
    tracks = [_parseTrackElement(element) for element in collection.findall(TAG_TRACK)]
    return tracks


def _parseTrackElement(element: ElementTree.Element) -> Track:
    """
    Convert one <TRACK> element into a Track, including its grid and existing cues.

    Args:
        element (ElementTree.Element): A <TRACK> element from the collection.

    Returns:
        Track: The parsed track, with `rawElement` set to `element` for round-tripping.
    """
    # Core attributes. Missing optional ones default to empty strings; TrackID is needed
    # to link the track into the output playlist, so default it to "" and let the writer
    # skip playlist linkage if it is absent.
    trackId = element.get("TrackID", "")
    name = element.get("Name", "")
    artist = element.get("Artist", "")
    location = element.get("Location", "")

    # Beatgrid anchors.
    tempoMarkers = [_parseTempoElement(tempo) for tempo in element.findall(TAG_TEMPO)]

    # Existing cues: only POSITION_MARKs of the cue type; loops and other mark types are
    # left in the raw element and ignored here.
    cues = [
        _parseCueElement(mark)
        for mark in element.findall(TAG_POSITION_MARK)
        if mark.get("Type", str(POSITION_MARK_TYPE_CUE)) == str(POSITION_MARK_TYPE_CUE)
    ]

    return Track(
        trackId=trackId,
        name=name,
        artist=artist,
        location=location,
        tempoMarkers=tempoMarkers,
        cues=cues,
        rawElement=element,
    )


def _parseTempoElement(element: ElementTree.Element) -> TempoMarker:
    """
    Convert one <TEMPO> element into a TempoMarker.

    Args:
        element (ElementTree.Element): A <TEMPO> element.

    Returns:
        TempoMarker: The parsed grid anchor.

    Raises:
        ValueError: If Inizio, Bpm or Battito are missing or non-numeric.
    """
    # Each attribute is required for the grid math; a missing one is a malformed export.
    try:
        inizio = float(element.get("Inizio"))
        bpm = float(element.get("Bpm"))
        battito = int(element.get("Battito"))
    except (TypeError, ValueError) as error:
        raise ValueError(f"malformed <TEMPO> element: {ElementTree.tostring(element)!r}") from error

    metro = element.get("Metro", "4/4")
    return TempoMarker(inizio=inizio, bpm=bpm, metro=metro, battito=battito)


def _parseCueElement(element: ElementTree.Element) -> Cue:
    """
    Convert one cue-type <POSITION_MARK> element into a Cue.

    Args:
        element (ElementTree.Element): A <POSITION_MARK> element of the cue type.

    Returns:
        Cue: The parsed cue. Colour channels are None when the element has no colour
            (as memory cues do not).

    Raises:
        ValueError: If Start or Num are missing or non-numeric.
    """
    name = element.get("Name", "")

    # Position and pad number are required for a cue to be meaningful.
    try:
        start = float(element.get("Start"))
        num = int(element.get("Num"))
    except (TypeError, ValueError) as error:
        raise ValueError(
            f"malformed <POSITION_MARK>: {ElementTree.tostring(element)!r}"
        ) from error

    # Colour is present only on hot cues. Read all three or treat the cue as colourless.
    red = _optionalInt(element.get("Red"))
    green = _optionalInt(element.get("Green"))
    blue = _optionalInt(element.get("Blue"))

    return Cue(name=name, start=start, num=num, red=red, green=green, blue=blue)


def _optionalInt(value: str | None) -> int | None:
    """
    Parse an optional integer attribute, returning None when it is absent.

    Args:
        value (str | None): The attribute string, or None if the attribute was absent.

    Returns:
        int | None: The integer, or None when `value` is None.

    Raises:
        ValueError: If `value` is present but not an integer.
    """
    if value is None:
        return None
    return int(value)


def writeCollection(
    path: str | Path,
    tracks: list[Track],
    playlistName: str = DEFAULT_PLAYLIST_NAME,
) -> None:
    """
    Write a new rekordbox collection XML containing the given tracks and one playlist.

    Each track's cues are written from its `cues` list. A track that still has its original
    XML element keeps every unmodelled detail (loops, extra attributes); only its cue marks
    are rewritten. Tracks built in code (no raw element) are written from their fields.

    Args:
        path (str | Path): Output file path. Overwritten if it exists.
        tracks (list[Track]): Tracks to write, in order. May be empty.
        playlistName (str): Name of the playlist that lists all written tracks.

    Returns:
        None

    Raises:
        OSError: If the output file cannot be written.
    """
    outputPath = Path(path)

    # --- root document and product stamp ---
    root = ElementTree.Element(TAG_ROOT, {"Version": ROOT_VERSION})
    ElementTree.SubElement(
        root,
        TAG_PRODUCT,
        {"Name": PRODUCT_NAME, "Version": PRODUCT_VERSION, "Company": PRODUCT_COMPANY},
    )

    # --- collection: one TRACK element per track ---
    collection = ElementTree.SubElement(
        root, TAG_COLLECTION, {"Entries": str(len(tracks))}
    )
    for track in tracks:
        collection.append(_buildTrackElement(track))

    # --- playlists: ROOT folder holding one playlist that references the tracks by ID ---
    playlists = ElementTree.SubElement(root, TAG_PLAYLISTS)
    rootNode = ElementTree.SubElement(
        playlists, TAG_NODE, {"Type": NODE_TYPE_FOLDER, "Name": "ROOT", "Count": "1"}
    )
    # Only tracks that actually have a TrackID can be referenced by the playlist.
    linkableIds = [track.trackId for track in tracks if track.trackId]
    playlistNode = ElementTree.SubElement(
        rootNode,
        TAG_NODE,
        {
            "Name": playlistName,
            "Type": NODE_TYPE_PLAYLIST,
            "KeyType": NODE_KEY_TYPE_TRACK_ID,
            "Entries": str(len(linkableIds)),
        },
    )
    for trackId in linkableIds:
        ElementTree.SubElement(playlistNode, TAG_TRACK, {"Key": trackId})

    # Pretty-print for a human-readable, diffable file, then write with an XML declaration.
    ElementTree.indent(root, space="  ")
    tree = ElementTree.ElementTree(root)
    tree.write(outputPath, encoding="UTF-8", xml_declaration=True)


def _buildTrackElement(track: Track) -> ElementTree.Element:
    """
    Build the <TRACK> element to write for one track.

    When the track still holds its source element, that element is deep-copied and its
    cue marks are replaced with the track's current cues; everything else is preserved.
    Otherwise a fresh element is built from the track's fields and tempo markers.

    Args:
        track (Track): The track to serialise.

    Returns:
        ElementTree.Element: A <TRACK> element ready to append to the collection.
    """
    if track.rawElement is not None:
        # Clone so the source tree is never mutated, then swap in the current cues.
        element = copy.deepcopy(track.rawElement)
        if track.gridEdited:
            _replaceTempoMarkers(element, track.tempoMarkers)
        _replaceCueMarks(element, track.cues)
        _applyAttributes(element, track.attributes)
        return element

    # No source element: build one from scratch with the modelled fields.
    element = ElementTree.Element(
        TAG_TRACK,
        {
            "TrackID": track.trackId,
            "Name": track.name,
            "Artist": track.artist,
            "Location": track.location,
        },
    )
    _applyAttributes(element, track.attributes)
    # Grid anchors first, matching the order rekordbox uses.
    for marker in track.tempoMarkers:
        element.append(_buildTempoElement(marker))
    for cue in track.cues:
        element.append(_buildCueElement(cue))
    return element


def _applyAttributes(
    element: ElementTree.Element, attributes: dict[str, str | None]
) -> None:
    """
    Set or remove attributes on a TRACK element.

    Args:
        element (ElementTree.Element): A <TRACK> element to modify in place.
        attributes (dict[str, str | None]): Values to set; None removes the attribute.

    Returns:
        None
    """
    for name, value in attributes.items():
        if value is None:
            element.attrib.pop(name, None)
        else:
            element.set(name, value)


def _buildTempoElement(marker: TempoMarker) -> ElementTree.Element:
    """
    Build one <TEMPO> element from a TempoMarker.

    Args:
        marker (TempoMarker): The grid anchor to serialise.

    Returns:
        ElementTree.Element: The <TEMPO> element, with BPM to 2 decimals as rekordbox writes it.
    """
    return ElementTree.Element(
        TAG_TEMPO,
        {
            "Inizio": _formatPosition(marker.inizio),
            "Bpm": f"{marker.bpm:.2f}",
            "Metro": marker.metro,
            "Battito": str(marker.battito),
        },
    )


def _replaceTempoMarkers(
    element: ElementTree.Element, tempoMarkers: list[TempoMarker]
) -> None:
    """
    Swap a TRACK element's beatgrid for an edited one.

    Args:
        element (ElementTree.Element): A <TRACK> element to modify in place.
        tempoMarkers (list[TempoMarker]): The new grid, in time order. Must be non-empty.

    Returns:
        None

    Raises:
        ValueError: If `tempoMarkers` is empty, which would silently erase the grid.
    """
    if not tempoMarkers:
        raise ValueError("refusing to write an edited grid with no tempo markers")

    for tempo in list(element.findall(TAG_TEMPO)):
        element.remove(tempo)
    # TEMPO elements come before POSITION_MARKs, matching the order rekordbox uses.
    for index, marker in enumerate(tempoMarkers):
        element.insert(index, _buildTempoElement(marker))


def _replaceCueMarks(element: ElementTree.Element, cues: list[Cue]) -> None:
    """
    Remove the cue-type POSITION_MARK children from a TRACK element and append new ones.

    Non-cue marks (loops, fades, loads) are left untouched, so round-tripping a real
    export preserves them.

    Args:
        element (ElementTree.Element): A <TRACK> element to modify in place.
        cues (list[Cue]): The cues to write.

    Returns:
        None
    """
    # Remove existing cue-type marks only.
    for mark in list(element.findall(TAG_POSITION_MARK)):
        if mark.get("Type", str(POSITION_MARK_TYPE_CUE)) == str(POSITION_MARK_TYPE_CUE):
            element.remove(mark)

    # Append the new cue set.
    for cue in cues:
        element.append(_buildCueElement(cue))


def _buildCueElement(cue: Cue) -> ElementTree.Element:
    """
    Build one <POSITION_MARK> element from a Cue.

    Args:
        cue (Cue): The cue to serialise.

    Returns:
        ElementTree.Element: The <POSITION_MARK> element. Colour attributes are included
            only when the cue carries a colour (hot cues), never for memory cues.
    """
    attributes = {
        "Name": cue.name,
        "Type": str(POSITION_MARK_TYPE_CUE),
        "Start": _formatPosition(cue.start),
        "Num": str(cue.num),
    }
    # Only write colour channels when all three are present (hot cues). Memory cues carry
    # no colour in the XML, so leaving them off matches rekordbox's own output.
    if cue.red is not None and cue.green is not None and cue.blue is not None:
        attributes["Red"] = str(cue.red)
        attributes["Green"] = str(cue.green)
        attributes["Blue"] = str(cue.blue)
    return ElementTree.Element(TAG_POSITION_MARK, attributes)


def _formatPosition(seconds: float) -> str:
    """
    Format a time in seconds for an XML position attribute.

    Args:
        seconds (float): Position in seconds. Must be >= 0.

    Returns:
        str: The value with POSITION_DECIMALS decimal places.

    Raises:
        ValueError: If `seconds` is negative.
    """
    if seconds < 0:
        raise ValueError(f"position must be >= 0, got {seconds}")
    return f"{seconds:.{POSITION_DECIMALS}f}"
