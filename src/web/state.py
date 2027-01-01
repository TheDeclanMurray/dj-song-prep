"""
The editable state of a track: its grid, cues and tags.

This is the shape sent to and from the browser and saved to disk. It converts to and from the
Track dataclass, and is where anything from the browser is validated.
"""

from __future__ import annotations

import hashlib

from pydantic import BaseModel, Field, field_validator, model_validator

from ..models import MEMORY_CUE_NUM, Cue, TempoMarker, Track

# rekordbox stores stars as multiples of 51 (5 stars = 255).
RATING_STEP = 51
MAX_STARS = 5

# The track colours rekordbox accepts in its XML.
TRACK_COLOURS = {
    "pink": "0xFF007F",
    "red": "0xFF0000",
    "orange": "0xFFA500",
    "yellow": "0xFFFF00",
    "green": "0x00FF00",
    "aqua": "0x25FDE9",
    "blue": "0x0000FF",
    "purple": "0x660099",
}

# Plain text tags: our name -> TRACK attribute.
TEXT_ATTRIBUTES = {
    "genre": "Genre",
    "grouping": "Grouping",
    "comments": "Comments",
    "label": "Label",
}

MAX_TEXT = 1000
POSITION_DECIMALS = 3
BPM_DECIMALS = 2


class TempoState(BaseModel):
    """One beatgrid marker. See models.TempoMarker for the fields."""

    inizio: float = Field(ge=0)
    bpm: float = Field(ge=20, le=400)
    metro: str = Field(default="4/4", pattern=r"^[1-9]\d?/[1-9]\d?$")
    battito: int = Field(default=1, ge=1)

    @field_validator("inizio")
    @classmethod
    def roundInizio(cls, value: float) -> float:
        """Round to the precision written to the XML."""
        return round(value, POSITION_DECIMALS)

    @field_validator("bpm")
    @classmethod
    def roundBpm(cls, value: float) -> float:
        """Round to the precision written to the XML."""
        return round(value, BPM_DECIMALS)


class CueState(BaseModel):
    """One cue. `num` is -1 for a memory cue, 0-7 for hot cues A-H."""

    name: str = Field(default="", max_length=MAX_TEXT)
    start: float = Field(ge=0)
    num: int = Field(ge=MEMORY_CUE_NUM)
    colour: tuple[int, int, int] | None = None

    @field_validator("start")
    @classmethod
    def roundStart(cls, value: float) -> float:
        """Round to the precision written to the XML."""
        return round(value, POSITION_DECIMALS)

    @field_validator("colour")
    @classmethod
    def checkColour(cls, value: tuple[int, int, int] | None) -> tuple[int, int, int] | None:
        """Reject colour channels outside 0-255."""
        if value is not None and not all(0 <= channel <= 255 for channel in value):
            raise ValueError("colour channels must be 0-255")
        return value


class TagState(BaseModel):
    """Track tags. `colour` is a TRACK_COLOURS name, or "" for none."""

    genre: str = Field(default="", max_length=MAX_TEXT)
    grouping: str = Field(default="", max_length=MAX_TEXT)
    comments: str = Field(default="", max_length=MAX_TEXT)
    label: str = Field(default="", max_length=MAX_TEXT)
    rating: int = Field(default=0, ge=0, le=MAX_STARS)
    colour: str = ""

    @field_validator("colour")
    @classmethod
    def checkColour(cls, value: str) -> str:
        """Only allow colours rekordbox knows."""
        if value and value not in TRACK_COLOURS:
            raise ValueError(f"unknown track colour {value!r}")
        return value


class TrackState(BaseModel):
    """Everything about a track that can be edited."""

    tempo: list[TempoState] = []
    cues: list[CueState] = []
    tags: TagState = TagState()

    @model_validator(mode="after")
    def tidy(self) -> TrackState:
        """Sort markers and cues, and reject two hot cues on one pad."""
        self.tempo.sort(key=lambda marker: marker.inizio)
        self.cues.sort(key=lambda cue: (cue.start, cue.num, cue.name))
        pads = [cue.num for cue in self.cues if cue.num != MEMORY_CUE_NUM]
        if len(pads) != len(set(pads)):
            raise ValueError("two hot cues are on the same pad")
        return self

    def fingerprint(self) -> str:
        """
        A short code that changes whenever the state does.

        Returns:
            str: Hex digest of the state.
        """
        return hashlib.sha1(self.model_dump_json().encode()).hexdigest()


def stateFromTrack(track: Track) -> TrackState:
    """
    Read a track's editable state.

    Args:
        track (Track): A track from the XML.

    Returns:
        TrackState: Its grid, cues and tags.
    """
    attributes = dict(track.rawElement.attrib) if track.rawElement is not None else {}
    attributes.update({k: v for k, v in track.attributes.items() if v is not None})
    colourNames = {value: name for name, value in TRACK_COLOURS.items()}
    colourCode = attributes.get("Colour", "").upper().replace("0X", "0x")
    return TrackState(
        tempo=[TempoState(**vars(marker)) for marker in track.tempoMarkers],
        cues=[
            CueState(
                name=cue.name, start=cue.start, num=cue.num,
                colour=None if cue.red is None else (cue.red, cue.green, cue.blue),
            )
            for cue in track.cues
        ],
        tags=TagState(
            # Long text is cut for display only; an untouched field is never written back.
            **{name: attributes.get(key, "")[:MAX_TEXT] for name, key in TEXT_ATTRIBUTES.items()},
            rating=min(int(attributes.get("Rating") or 0) // RATING_STEP, MAX_STARS),
            colour=colourNames.get(colourCode, ""),
        ),
    )


def tempoMarkers(state: TrackState) -> list[TempoMarker]:
    """
    Convert the state's grid to dataclasses.

    Args:
        state (TrackState): A validated state.

    Returns:
        list[TempoMarker]: The grid, in time order.
    """
    return [TempoMarker(**marker.model_dump()) for marker in state.tempo]


def cueList(state: TrackState) -> list[Cue]:
    """
    Convert the state's cues to dataclasses.

    Args:
        state (TrackState): A validated state.

    Returns:
        list[Cue]: The cues, in time order.
    """
    return [Cue(cue.name, cue.start, cue.num, *(cue.colour or ())) for cue in state.cues]


def changedAttributes(base: TagState, tags: TagState) -> dict[str, str | None]:
    """
    TRACK attributes to write for the tags that changed.

    Args:
        base (TagState): The tags as rekordbox has them.
        tags (TagState): The edited tags.

    Returns:
        dict[str, str | None]: Only changed attributes, in rekordbox's encoding. None removes
            the attribute.
    """
    changes: dict[str, str | None] = {
        key: getattr(tags, name) for name, key in TEXT_ATTRIBUTES.items()
        if getattr(tags, name) != getattr(base, name)
    }
    if tags.rating != base.rating:
        changes["Rating"] = str(tags.rating * RATING_STEP)
    if tags.colour != base.colour:
        changes["Colour"] = TRACK_COLOURS[tags.colour] if tags.colour else None
    return changes


def averageBpm(markers: list[TempoMarker], duration: float) -> float:
    """
    The tempo that covers most of the track, for rekordbox's BPM column.

    Args:
        markers (list[TempoMarker]): The grid, in time order. Must be non-empty.
        duration (float): Track length in seconds.

    Returns:
        float: Beats per minute.
    """
    covered: dict[float, float] = {}
    for index, marker in enumerate(markers):
        end = markers[index + 1].inizio if index + 1 < len(markers) else duration
        covered[marker.bpm] = covered.get(marker.bpm, 0) + max(0, end - marker.inizio)
    return max(covered, key=covered.get)
