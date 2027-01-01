"""Unit tests for writing edited grids and tags while keeping everything else."""

import copy
import xml.etree.ElementTree as ElementTree
from pathlib import Path

import pytest

from src.models import TempoMarker, Track
from src.rekordbox_xml import readCollection, writeCollection

FIXTURE = Path(__file__).parent.parent / "fixtures" / "sample_collection.xml"


def writeAndParse(path: Path, track: Track) -> ElementTree.Element:
    """Write one track and return its element from the file."""
    writeCollection(path, [track])
    return ElementTree.parse(path).getroot().find("COLLECTION/TRACK")


def test_edited_grid_replaces_the_source_grid(tmp_path):
    """New markers are written in order, before the cues, and the source isn't touched."""
    track = readCollection(FIXTURE)[0]
    before = ElementTree.tostring(copy.deepcopy(track.rawElement))
    track.tempoMarkers = [TempoMarker(0.1, 127.5, "4/4", 1), TempoMarker(60, 130, "4/4", 1)]
    track.gridEdited = True
    element = writeAndParse(tmp_path / "out.xml", track)
    assert [(t.get("Inizio"), t.get("Bpm")) for t in element.findall("TEMPO")] == [
        ("0.100", "127.50"), ("60.000", "130.00"),
    ]
    assert [child.tag for child in element][:2] == ["TEMPO", "TEMPO"]
    assert ElementTree.tostring(track.rawElement) == before


def test_unedited_grid_is_kept_as_is(tmp_path):
    """Without gridEdited, the source TEMPO survives even if tempoMarkers differ."""
    track = readCollection(FIXTURE)[0]
    track.tempoMarkers = []
    assert writeAndParse(tmp_path / "out.xml", track).find("TEMPO").get("Inizio") == "0.050"


def test_erasing_a_grid_is_refused(tmp_path):
    """An edited but empty grid is an error."""
    track = readCollection(FIXTURE)[0]
    track.tempoMarkers, track.gridEdited = [], True
    with pytest.raises(ValueError):
        writeCollection(tmp_path / "out.xml", [track])


def test_attributes_are_set_and_removed(tmp_path):
    """Given attributes change, None removes one, and the rest stay."""
    track = readCollection(FIXTURE)[0]
    track.attributes = {"Genre": "House & Disco", "Tonality": None}
    element = writeAndParse(tmp_path / "out.xml", track)
    assert element.get("Genre") == "House & Disco"
    assert "Tonality" not in element.attrib
    assert element.get("Kind") == "AIFF File"
