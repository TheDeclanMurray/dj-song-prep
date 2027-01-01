"""
Shared data types for the whole pipeline.

These dataclasses are the common vocabulary that the XML reader/writer, the beatgrid
math, the section finder and the cue builder all pass around. Keeping them in one small
module (rather than inside rekordbox_xml.py) means beatgrid.py and sections.py can import
the types without importing the XML layer.

Snapshot module: add fields here when a new stage needs to carry more information about a
track, a cue or the grid.
"""

from __future__ import annotations

from dataclasses import dataclass, field

# A rekordbox hot-cue "Num" of -1 means the mark is a memory cue, not a lettered hot cue.
MEMORY_CUE_NUM = -1

# rekordbox POSITION_MARK "Type" value for an ordinary cue / hot cue (as opposed to a
# loop, fade-in, fade-out or load mark). Milestone 1 only ever reads or writes this type.
POSITION_MARK_TYPE_CUE = 0


@dataclass
class TempoMarker:
    """
    One rekordbox TEMPO element: a single anchor in the track's beatgrid.

    A track usually has one TempoMarker (constant tempo). More than one means the tempo
    or grid changes partway through, and every marker after the first starts a new
    constant-tempo segment that runs until the next marker.

    Attributes:
        inizio (float): Position of this grid anchor, in seconds from the start of the
            audio. Must be >= 0.
        bpm (float): Beats per minute from this anchor onward. Must be > 0.
        metro (str): Time signature as rekordbox writes it, e.g. "4/4".
        battito (int): Which beat of the bar the `inizio` position falls on, 1-4 for 4/4.
            Must be >= 1.
    """

    inizio: float
    bpm: float
    metro: str
    battito: int


@dataclass
class Cue:
    """
    One cue point on a track: either a lettered hot cue or a memory cue.

    Maps directly to a rekordbox POSITION_MARK element of type cue.

    Attributes:
        name (str): The label shown in rekordbox, e.g. "START" or "DROP 1". May be empty.
        start (float): Position in seconds from the start of the audio. Must be >= 0.
        num (int): -1 (MEMORY_CUE_NUM) for a memory cue, or 0-7 for hot cues A-H.
        red (int | None): Red channel 0-255 for a hot cue colour, or None for a memory
            cue (memory cues carry no colour in the XML).
        green (int | None): Green channel 0-255, or None.
        blue (int | None): Blue channel 0-255, or None.
    """

    name: str
    start: float
    num: int
    red: int | None = None
    green: int | None = None
    blue: int | None = None

    @property
    def isMemoryCue(self) -> bool:
        """
        Whether this cue is a memory cue rather than a lettered hot cue.

        Returns:
            bool: True when `num` is MEMORY_CUE_NUM (-1).
        """
        return self.num == MEMORY_CUE_NUM

    @property
    def isHotCue(self) -> bool:
        """
        Whether this cue occupies a lettered hot-cue pad (A-H).

        Returns:
            bool: True when `num` is in the 0-7 hot-cue range.
        """
        return 0 <= self.num <= 7


@dataclass
class Track:
    """
    One track from a rekordbox collection, with everything the tool reads or writes.

    Attributes:
        trackId (str): rekordbox's TrackID attribute, used to link the track into a
            playlist on write. Kept as a string because it is an opaque identifier.
        name (str): Track title (for reports and logging only).
        artist (str): Track artist (for reports and logging only).
        location (str): The raw, percent-encoded "file://localhost/..." URL exactly as
            rekordbox wrote it. Preserved verbatim on write so paths are never corrupted.
        tempoMarkers (list[TempoMarker]): The beatgrid anchors, in file order. Empty when
            the export was made without beatgrid information.
        cues (list[Cue]): Existing cues already on the track, hot and memory alike.
        rawElement (object | None): The original XML element this track was parsed from,
            kept so attributes the tool does not model are preserved when writing it back.
        gridEdited (bool): True when `tempoMarkers` was changed by the user, so the writer must
            replace the source TEMPO elements. False keeps the source grid byte-for-byte.
        attributes (dict[str, str | None]): TRACK attributes to set on write (tags such as
            Genre or Rating, in rekordbox's own encoding). They override the source element's
            values; None removes the attribute.
    """

    trackId: str
    name: str
    artist: str
    location: str
    tempoMarkers: list[TempoMarker] = field(default_factory=list)
    cues: list[Cue] = field(default_factory=list)
    rawElement: object | None = None
    gridEdited: bool = False
    attributes: dict[str, str | None] = field(default_factory=dict)

    @property
    def hasBeatgrid(self) -> bool:
        """
        Whether this track carries beatgrid information.

        A track with no TempoMarkers was exported without its grid; the tool must refuse
        to place cues on it rather than inventing a grid.

        Returns:
            bool: True when at least one TempoMarker is present.
        """
        return len(self.tempoMarkers) > 0
