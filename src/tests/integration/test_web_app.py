"""
Integration tests for the web app: real requests, real files and real ffmpeg, on generated audio.
"""

import subprocess
import xml.etree.ElementTree as ElementTree

import numpy as np
import pytest
from fastapi.testclient import TestClient

from src.audio_decode import decodeSamples, probeAudio
from src.tests.synth import RATE, kickTrack
from src.web.app import createApp
from src.web.paths import AppPaths, FolderMapping, ensureFolders

LIBRARY = "/api/libraries/library.xml"
SONG_SECONDS = 40
XML = """<?xml version="1.0" encoding="UTF-8"?>
<DJ_PLAYLISTS Version="1.0.0"><COLLECTION Entries="2">
<TRACK TrackID="1" Name="Song" Artist="Inéz" Location="file://localhost/M/song.wav"
 TotalTime="40" AverageBpm="121.00" Tonality="8A" Comments="hi" Rating="102" PlayCount="7">
<TEMPO Inizio="0.000" Bpm="{bpm}" Metro="4/4" Battito="1"/>
<POSITION_MARK Name="DROP 1" Type="0" Start="16.000" Num="-1"/>
<POSITION_MARK Name="lp" Type="4" Start="4.000" End="8.000" Num="2"/>
</TRACK>
<TRACK TrackID="2" Name="Lost file" Artist="" Location="file://localhost/M/lost.wav"/>
</COLLECTION></DJ_PLAYLISTS>"""


def writeWav(path, samples):
    """Write mono float samples as a WAV."""
    pcm = (np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes()
    subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "s16le", "-ar", str(RATE), "-ac", "1", "-i", "-",
         str(path)],
        input=pcm, check=True,
    )


@pytest.fixture
def paths(tmp_path):
    """Folders holding one 120 BPM song and an export that says 121."""
    paths = AppPaths(
        data=tmp_path / "data", music=FolderMapping("/M", tmp_path / "music"),
        extended=FolderMapping("/X", tmp_path / "extended"), settings="settings.toml",
    )
    paths.music.localPath.mkdir()
    ensureFolders(paths)
    writeWav(paths.music.localPath / "song.wav", kickTrack([(0, SONG_SECONDS, 120.0)]))
    (paths.data / "library.xml").write_text(XML.format(bpm="121.00"), "utf-8")
    return paths


@pytest.fixture
def client(paths):
    """A client for an app using those folders."""
    return TestClient(createApp(paths), base_url="http://localhost")


def openSong(client):
    """The song's API path and details."""
    key = next(t["key"] for t in client.get(f"{LIBRARY}/tracks").json() if t["name"] == "Song")
    path = f"{LIBRARY}/tracks/{key}"
    return path, client.get(path).json()


def exported(client, paths):
    """Export and return the written TRACK elements by name."""
    assert client.post(f"{LIBRARY}/export").status_code == 200
    root = ElementTree.parse(paths.importFile).getroot()
    return {track.get("Name"): track for track in root.findall("COLLECTION/TRACK")}


def test_page_setup_and_list(client):
    """The page loads and the export's tracks are listed."""
    assert "DJ Song Prep" in client.get("/").text
    assert client.get("/api/setup").json()["libraries"] == ["library.xml"]
    tracks = client.get(f"{LIBRARY}/tracks").json()
    assert [(t["name"], t["bpm"], t["status"]) for t in tracks] == [
        ("Song", 121.0, "clean"), ("Lost file", None, "clean"),
    ]


def test_edit_export_keeps_everything_else(client, paths):
    """Edits reach the import file; the source, loops and other attributes are unchanged."""
    source = (paths.data / "library.xml").read_bytes()
    path, song = openSong(client)
    state = song["state"]
    assert state["tags"]["rating"] == 2
    state["tempo"] = [{"inizio": 0.0, "bpm": 120.0}]
    state["cues"].append({"name": "OUTRO", "start": 32.0, "num": -1})
    state["tags"].update(rating=5, colour="aqua", genre="House")
    assert client.put(path, json={"state": state}).json()["status"] == "edited"

    tracks = exported(client, paths)
    assert list(tracks) == ["Song"]  # only changed tracks are written
    track = tracks["Song"]
    assert track.find("TEMPO").get("Bpm") == "120.00"
    assert track.get("AverageBpm") == "120.00"
    expected = {
        "Rating": "255", "Colour": "0x25FDE9", "Genre": "House",
        "Comments": "hi", "PlayCount": "7", "Artist": "Inéz",
    }
    assert {name: track.get(name) for name in expected} == expected
    assert [m.get("Name") for m in track.findall("POSITION_MARK")] == ["lp", "DROP 1", "OUTRO"]
    assert (paths.data / "library.xml").read_bytes() == source


def test_reexport_from_rekordbox_clears_or_flags_the_edit(client, paths):
    """After import the edit is done; a different change in rekordbox is flagged and held back."""
    path, song = openSong(client)
    state = {**song["state"], "tempo": [{"inizio": 0.0, "bpm": 120.0}]}
    client.put(path, json={"state": state})

    (paths.data / "library.xml").write_text(XML.format(bpm="120.00"), "utf-8")
    assert client.get(path).json()["status"] == "clean"

    (paths.data / "library.xml").write_text(XML.format(bpm="125.00"), "utf-8")
    assert client.get(path).json()["status"] == "conflict"
    assert client.post(f"{LIBRARY}/export").status_code == 400
    assert client.put(path, json={"state": state, "rebase": True}).json()["status"] == "edited"
    client.delete(path)
    assert client.get(path).json()["state"]["tempo"][0]["bpm"] == 125.0


@pytest.mark.parametrize("change", [
    {"tempo": []},
    {"tempo": [{"inizio": 0, "bpm": 0}]},
    {"cues": [{"start": -1, "num": -1}]},
    {"cues": [{"start": 1, "num": 2}]},  # pad C holds a loop
    {"cues": [{"start": 1, "num": 0}, {"start": 2, "num": 0}]},
    {"tags": {"colour": "beige"}},
])
def test_invalid_edits_are_refused(client, change):
    """Bad states are rejected and nothing is saved."""
    path, song = openSong(client)
    assert client.put(path, json={"state": {**song["state"], **change}}).status_code in (400, 422)
    assert client.get(path).json()["status"] == "clean"


def test_audio_waveform_and_grid_tools(client):
    """Audio plays, and the wrong 121 BPM grid is found out and corrected."""
    path, song = openSong(client)
    assert client.get(f"{path}/audio").content[:4] == b"RIFF"
    assert len(client.get(f"{path}/waveform").content) == SONG_SECONDS * 150 * 3
    fit = client.post(f"{path}/fit", json={"start": 0, "end": 40, "nearBpm": 121}).json()
    assert fit["bpm"] == pytest.approx(120.0, abs=0.02)
    wrong = client.post(f"{path}/drift", json={"tempo": song["state"]["tempo"]}).json()
    right = client.post(f"{path}/drift", json={"tempo": [{"inizio": 0, "bpm": 120}]}).json()
    assert any(p["offsetMs"] is None or abs(p["offsetMs"]) > 20 for p in wrong)
    assert all(abs(p["offsetMs"]) <= 6 for p in right)


def test_extended_version_from_start_to_finish(client, paths):
    """It is created, stays on the beat, exports as a new track, and can be deleted."""
    path, song = openSong(client)
    client.put(path, json={"state": {**song["state"], "tempo": [{"inizio": 0, "bpm": 120}]}})
    plan = {
        "intro": {"start": 0, "end": 8, "repeats": 2}, "songStart": 0, "songEnd": 32,
        "outro": {"start": 24, "end": 32, "repeats": 2},
    }
    reply = client.post(f"{path}/extend", json=plan)
    assert reply.status_code == 200, reply.text
    newPath = f"{LIBRARY}/tracks/{reply.json()['key']}"

    file = paths.extended.localPath / "Inéz - Song (Extended).aiff"
    info = probeAudio(file)
    assert info.duration == pytest.approx(64, abs=0.01)
    assert info.tags["title"] == "Song (Extended)"
    grid = client.get(newPath).json()["state"]["tempo"]
    drift = client.post(f"{newPath}/drift", json={"tempo": grid}).json()
    assert all(abs(p["offsetMs"]) <= 6 for p in drift)
    assert np.abs(decodeSamples(file, RATE, 1)).max() > 0.5

    track = exported(client, paths)["Song (Extended)"]
    assert track.get("Location") == "file://localhost/X/In%C3%A9z%20-%20Song%20%28Extended%29.aiff"
    assert (track.get("Tonality"), track.get("TrackID") not in ("1", "2")) == ("8A", True)
    assert [(m.get("Name"), m.get("Start")) for m in track.findall("POSITION_MARK")] == [
        ("MIX IN", "0.000"), ("DROP 1", "32.000"), ("MIX OUT", "48.000"),
    ]

    assert client.post(f"{path}/extend", json=plan).status_code == 409
    assert client.delete(newPath).status_code == 200
    assert not file.exists()
    assert (paths.music.localPath / "song.wav").exists()


def test_dropped_song_is_opened_or_added(client, paths):
    """A known file opens its track; a new one is added with a detected grid."""
    known = paths.music.localPath / "song.wav"
    body = {"name": "song.wav", "size": known.stat().st_size}
    path, _ = openSong(client)
    assert path.endswith(client.post(f"{LIBRARY}/drop", json=body).json()["key"])

    (paths.music.localPath / "sub").mkdir()
    new = paths.music.localPath / "sub" / "new one.wav"
    writeWav(new, kickTrack([(0.2, 60, 126.0)]))
    body = {"name": new.name, "size": new.stat().st_size}
    key = client.post(f"{LIBRARY}/drop", json=body).json()["key"]
    added = client.get(f"{LIBRARY}/tracks/{key}").json()
    assert (added["name"], added["status"]) == ("new one", "new")
    assert added["bpm"] == pytest.approx(126.0, abs=0.02)
    # Removing it only takes it off the list.
    client.delete(f"{LIBRARY}/tracks/{key}")
    assert new.exists()
    assert client.post(f"{LIBRARY}/drop", json={"name": "no.wav", "size": 5}).status_code == 404


def test_upload_checks_the_file(client, paths):
    """Only real exports with plain names are stored, and a bad one replaces nothing."""
    good = XML.format(bpm="121.00").encode()
    assert client.put("/api/libraries/new.xml", content=good).json()["tracks"] == 2
    assert client.put("/api/libraries/new.xml", content=b"<oops").status_code == 400
    assert client.put("/api/libraries/new.xml", content=b"<a/>").status_code == 400
    assert (paths.data / "new.xml").read_bytes() == good
    assert client.put("/api/libraries/..%5Cevil.xml", content=good).status_code == 400
    assert client.put("/api/libraries/notes.txt", content=good).status_code == 400


def test_missing_audio_and_foreign_hosts(client):
    """A lost file gives a clear message; requests for other host names are refused."""
    key = client.get(f"{LIBRARY}/tracks").json()[1]["key"]
    reply = client.get(f"{LIBRARY}/tracks/{key}/audio")
    assert reply.status_code == 404 and "lost.wav" in reply.json()["detail"]
    assert client.get("/api/setup", headers={"host": "evil.example"}).status_code == 400
    assert client.get("/api/libraries/secret.xml/tracks").status_code == 404
