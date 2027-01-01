"""Unit tests for converting between rekordbox locations and mounted folders."""

import unicodedata

import pytest

from src.web.paths import AppPaths, FolderMapping, decodeLocation, loadPaths


@pytest.fixture
def paths(tmp_path):
    """A Mac-style library mounted in temporary folders, with Extended inside Music."""
    for name in ("data", "music", "extended"):
        (tmp_path / name).mkdir()
    return AppPaths(
        data=tmp_path / "data",
        music=FolderMapping("/Users/dj/Music", tmp_path / "music"),
        extended=FolderMapping("/Users/dj/Music/Extended", tmp_path / "extended"),
        settings=tmp_path / "settings.toml",
    )


def test_finds_files_and_builds_the_same_location(paths):
    """Spaces and symbols survive the trip both ways."""
    file = paths.music.localPath / "a & b #1.mp3"
    file.touch()
    location = paths.toLocation(file, paths.music)
    assert location == "file://localhost/Users/dj/Music/a%20%26%20b%20%231.mp3"
    assert paths.toLocal(location) == file.resolve()


def test_accents_match_in_either_unicode_form(paths):
    """A file stored with separate accents is found from a combined-accent location."""
    file = paths.music.localPath / unicodedata.normalize("NFD", "Inéz.mp3")
    file.touch()
    assert paths.toLocal("file://localhost/Users/dj/Music/In%C3%A9z.mp3").exists()


def test_extended_folder_wins_over_the_music_folder_around_it(paths):
    """The more specific folder is used."""
    (paths.extended.localPath / "x.aiff").touch()
    found = paths.toLocal("file://localhost/Users/dj/Music/Extended/x.aiff")
    assert found.parent == paths.extended.localPath.resolve()


def test_windows_locations(paths):
    """Drive letters decode without the extra slash and ignore case."""
    assert decodeLocation("file://localhost/C:/Music/a.mp3") == "C:/Music/a.mp3"
    paths.music.xmlPath = "C:/Music"
    (paths.music.localPath / "a.mp3").touch()
    assert paths.toLocal("file://localhost/c:/music/a.mp3").name == "a.mp3"
    location = paths.toLocation(paths.music.localPath / "a.mp3", paths.music)
    assert location == "file://localhost/C:/Music/a.mp3"


@pytest.mark.parametrize("location,error", [
    ("file://localhost/Users/dj/Music/../../../etc/passwd", ValueError),
    ("file://localhost/Users/dj/Musical/a.mp3", ValueError),
    ("file://localhost/etc/passwd", ValueError),
    ("https://example.com/a.mp3", ValueError),
    ("file://localhost/Users/dj/Music/missing.mp3", FileNotFoundError),
])
def test_bad_locations_are_refused(paths, location, error):
    """Nothing outside the mounted folders can be opened."""
    with pytest.raises(error):
        paths.toLocal(location)


def test_missing_settings_are_named(monkeypatch):
    """A blank variable gives an error that says which one."""
    monkeypatch.setenv("DATA_ROOT", "")
    with pytest.raises(ValueError, match="DATA_ROOT"):
        loadPaths()
