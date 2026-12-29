"""
Integration test for the full Milestone 1 round trip.

Runs main.run() end to end on the committed fixture: read a collection, place test cues,
write a new collection, then read the output back and check the cues are present, on the
grid, and that nothing in the source was lost. No audio and no real library are involved.
"""

import shutil
from pathlib import Path

import pytest

from src.main import run
from src.rekordbox_xml import readCollection

FIXTURE = Path(__file__).parent.parent / "fixtures" / "sample_collection.xml"

# A minimal settings file is enough; defaults cover everything the round trip needs.
SETTINGS_TEXT = "match_hot_cues = true\n"


def _setup(tmp_path):
    """
    Copy the fixture and write a settings file into a temp dir.

    Args:
        tmp_path: pytest temp directory fixture.

    Returns:
        tuple[Path, Path, Path]: (inputXml, outputXml, settings) paths.
    """
    inputXml = tmp_path / "library.xml"
    shutil.copy(FIXTURE, inputXml)
    settings = tmp_path / "settings.toml"
    settings.write_text(SETTINGS_TEXT, encoding="utf-8")
    outputXml = tmp_path / "library-cued.xml"
    return inputXml, outputXml, settings


def test_round_trip_writes_test_cues_on_grid(tmp_path):
    """After a run, the gridded track has the START hot cue at the first downbeat."""
    inputXml, outputXml, settings = _setup(tmp_path)
    run(str(inputXml), str(outputXml), str(settings))

    tracks = readCollection(outputXml)
    gridded = next(t for t in tracks if t.trackId == "101")

    # Hot cue A "START" should be present at t=0.05 (the grid's first downbeat).
    start = next(c for c in gridded.cues if c.isHotCue and c.num == 0)
    assert start.name == "START"
    assert start.start == pytest.approx(0.05, abs=1e-3)
    assert (start.red, start.green, start.blue) == (40, 226, 20)


def test_round_trip_preserves_existing_cues(tmp_path):
    """The DJ's hand-placed pad-3 cue and original memory cue survive the round trip."""
    inputXml, outputXml, settings = _setup(tmp_path)
    run(str(inputXml), str(outputXml), str(settings))

    gridded = next(t for t in readCollection(outputXml) if t.trackId == "101")

    handCue = next((c for c in gridded.cues if c.num == 3), None)
    assert handCue is not None
    assert handCue.name == "hand cue"

    originalMemory = [c for c in gridded.cues if c.isMemoryCue and c.name == "my memory cue"]
    assert len(originalMemory) == 1


def test_round_trip_skips_gridless_track(tmp_path):
    """The track without a beatgrid is written through unchanged, with no cues added."""
    inputXml, outputXml, settings = _setup(tmp_path)
    run(str(inputXml), str(outputXml), str(settings))

    gridless = next(t for t in readCollection(outputXml) if t.trackId == "102")
    assert gridless.cues == []


def test_round_trip_does_not_modify_source(tmp_path):
    """The input file is byte-for-byte identical after the run."""
    inputXml, outputXml, settings = _setup(tmp_path)
    before = inputXml.read_bytes()
    run(str(inputXml), str(outputXml), str(settings))
    assert inputXml.read_bytes() == before


def test_refuses_same_input_and_output(tmp_path):
    """Using one path for both input and output is refused."""
    inputXml, _outputXml, settings = _setup(tmp_path)
    with pytest.raises(ValueError):
        run(str(inputXml), str(inputXml), str(settings))


def test_output_has_auto_cues_playlist(tmp_path):
    """The output contains the named 'Auto Cues' playlist referencing the gridded track."""
    inputXml, outputXml, settings = _setup(tmp_path)
    run(str(inputXml), str(outputXml), str(settings))

    # Re-read as text to confirm the playlist node is present with the expected name.
    text = outputXml.read_text(encoding="utf-8")
    assert 'Name="Auto Cues"' in text
    assert 'Key="101"' in text
