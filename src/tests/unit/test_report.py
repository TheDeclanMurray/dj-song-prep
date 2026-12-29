"""
Unit tests for the run report formatting.
"""

from src.report import PlacedCue, RunReport, TrackResult, formatReport


def _sampleReport():
    """
    Build a small RunReport covering an added cue, a skipped cue and a gridless track.

    Returns:
        RunReport: A report with two tracks.
    """
    gridded = TrackResult(
        name="Ocean Drive",
        artist="Duke Dumont",
        bpm=115.0,
        hasGrid=True,
        existingCount=1,
        placements=[
            PlacedCue(
                label="TEST", padText="hot cue B", start=33.674, bar=17,
                colour=(48, 90, 255), added=True,
            ),
            PlacedCue(
                label="START", padText="hot cue A", start=0.286, bar=1,
                colour=(40, 226, 20), added=False, reason="pad A already in use",
            ),
        ],
    )
    gridless = TrackResult(
        name="NOISE", artist="", bpm=None, hasGrid=False, existingCount=0,
    )
    return RunReport(inputPath="in.xml", outputPath="out.xml", results=[gridded, gridless])


def test_formatReport_includes_totals():
    """The header reports track and cue totals."""
    text = formatReport(_sampleReport())
    assert "2 tracks: 1 with a grid, 1 skipped (no grid)" in text
    assert "cues added: 1" in text


def test_formatReport_shows_added_cue_with_bar_and_time():
    """An added cue shows its slot, bar, clock time and colour."""
    text = formatReport(_sampleReport())
    assert "+ hot cue B 'TEST'  bar 17  0:34 (33.674s)  rgb(48, 90, 255)" in text


def test_formatReport_shows_skip_reason():
    """A skipped cue shows why it was skipped."""
    text = formatReport(_sampleReport())
    assert "SKIPPED hot cue A 'START': pad A already in use" in text


def test_formatReport_lists_gridless_tracks():
    """Gridless tracks are listed at the end."""
    text = formatReport(_sampleReport())
    assert "Skipped (no beatgrid in export) - 1 track(s):" in text
    assert "NOISE" in text
