"""
Web server for the local prep app: the page itself and the JSON API behind it.

Handlers stay thin. The work happens in library.py (edits), new_tracks.py (extended edits and
dropped songs), grid_fit.py (grid tools) and audio_cache.py (audio).

Run with Docker (see README.md), or:  uvicorn src.web.app:createApp --factory
"""

from __future__ import annotations

import logging
import re
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from ..config import loadSettings
from ..extend import ExtendPlan, Loop
from ..grid_fit import fitGrid, measureDrift
from ..rekordbox_xml import readCollection
from ..waveform import WAVEFORM_RATE
from .audio_cache import AudioCache
from .library import Entry, Library, listLibraries, loopsOf, trackAttribute
from .new_tracks import addSong, createExtended, findInMusic
from .paths import AppPaths, loadPaths
from .state import TRACK_COLOURS, TempoState, TrackState, tempoMarkers

STATIC_FOLDER = Path(__file__).parent / "static"

# Only answer requests addressed to this computer. Without this, a malicious web page could
# reach the app through a made-up domain name.
ALLOWED_HOSTS = ["localhost", "127.0.0.1"]

LIBRARY_NAME = re.compile(r"^[\w][\w .()-]*\.xml$")
MAX_XML_BYTES = 200 * 1024 * 1024

logger = logging.getLogger("dj-prep")


class SaveRequest(BaseModel):
    """An edited state. `rebase` keeps it even though rekordbox's copy has changed."""

    state: TrackState
    rebase: bool = False


class FitRequest(BaseModel):
    """A stretch to fit. Leave `nearBpm` out to search all tempos."""

    start: float = Field(ge=0)
    end: float = Field(gt=0)
    nearBpm: float | None = Field(default=None, gt=0)


class DriftRequest(BaseModel):
    """The grid to check, as currently shown (it may not be saved yet)."""

    tempo: list[TempoState] = Field(min_length=1)


class LoopRequest(BaseModel):
    """One loop of an extended edit."""

    start: float = Field(ge=0)
    end: float = Field(ge=0)
    repeats: int = Field(ge=0)


class ExtendRequest(BaseModel):
    """An extended edit. All times are in seconds in the original song."""

    intro: LoopRequest
    outro: LoopRequest
    songStart: float = Field(ge=0)
    songEnd: float = Field(gt=0)


class DroppedFile(BaseModel):
    """A file dropped on the page, identified by name and size."""

    name: str = Field(min_length=1)
    size: int = Field(gt=0)


def _summary(entry: Entry) -> dict:
    """
    The details shown in the track list.

    Args:
        entry (Entry): The track.

    Returns:
        dict: JSON-ready values.
    """
    memoryCount = sum(1 for cue in entry.state.cues if cue.num < 0)
    return {
        "key": entry.key,
        "name": entry.track.name,
        "artist": entry.track.artist,
        "bpm": entry.state.tempo[0].bpm if entry.state.tempo else None,
        "tonality": trackAttribute(entry.track, "Tonality"),
        "memoryCues": memoryCount,
        "hotCues": len(entry.state.cues) - memoryCount,
        "status": entry.status,
        "isExtended": bool(entry.edit and entry.edit.isExtended),
    }


def _detail(entry: Entry) -> dict:
    """
    Everything needed to open a track in the editor.

    Args:
        entry (Entry): The track.

    Returns:
        dict: JSON-ready values.
    """
    return {**_summary(entry), "state": entry.state.model_dump(), "loops": loopsOf(entry.track)}


def createApp(paths: AppPaths | None = None) -> FastAPI:
    """
    Build the web app.

    Args:
        paths (AppPaths | None): Folders to use. None reads them from the environment.

    Returns:
        FastAPI: The app.

    Raises:
        ValueError: If the folder settings are missing or wrong.
    """
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    folders = paths or loadPaths()
    cache = AudioCache(folders.cache)
    app = FastAPI(title="DJ Song Prep")
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=ALLOWED_HOSTS)

    _addErrorHandlers(app)
    _addLibraryRoutes(app, folders, cache)
    _addAudioRoutes(app, folders, cache)

    # The page itself. Mounted last so it doesn't hide the API.
    app.mount("/", StaticFiles(directory=STATIC_FOLDER, html=True))
    return app


def _addErrorHandlers(app: FastAPI) -> None:
    """
    Turn expected problems into short messages the page can show.

    Args:
        app (FastAPI): The app.

    Returns:
        None
    """
    statusByError = {FileNotFoundError: 404, FileExistsError: 409, ValueError: 400}

    def respond(request: Request, error: Exception) -> JSONResponse:
        """Log the problem and return its message."""
        status = next(code for kind, code in statusByError.items() if isinstance(error, kind))
        logger.warning("%s %s: %s", request.method, request.url.path, error)
        return JSONResponse({"detail": str(error)}, status_code=status)

    for kind in statusByError:
        app.add_exception_handler(kind, respond)


def _addLibraryRoutes(app: FastAPI, paths: AppPaths, cache: AudioCache) -> None:
    """
    Routes for libraries, tracks, edits and export.

    Args:
        app (FastAPI): The app.
        paths (AppPaths): The app's folders.
        cache (AudioCache): For measuring newly added songs.

    Returns:
        None
    """

    @app.get("/api/setup")
    def setup() -> dict:
        """Libraries and fixed options the page needs at startup."""
        settings = loadSettings(paths.settings)
        return {
            "libraries": listLibraries(paths),
            "labels": settings.labels,
            "colours": settings.colours,
            "maxMemoryCues": settings.maxMemoryCues,
            "trackColours": {k: f"#{v[2:]}" for k, v in TRACK_COLOURS.items()},
            "waveformRate": WAVEFORM_RATE,
        }

    @app.put("/api/libraries/{name}")
    async def upload(name: str, request: Request) -> dict:
        """Add or replace an export in the data folder."""
        if not LIBRARY_NAME.match(name):
            raise ValueError("the export needs a simple file name ending in .xml")
        body = await request.body()
        if len(body) > MAX_XML_BYTES:
            raise ValueError("that file is too large to be a rekordbox export")

        # Check it really is an export before it replaces anything.
        partial = paths.data / f"{name}.part"
        try:
            partial.write_bytes(body)
            try:
                count = len(readCollection(partial))
            except SyntaxError as error:  # ElementTree's ParseError
                raise ValueError(f"not a valid XML file: {error}") from error
            partial.replace(paths.data / name)
        finally:
            partial.unlink(missing_ok=True)
        return {"name": name, "tracks": count}

    @app.get("/api/libraries/{name}/tracks")
    def tracks(name: str) -> list[dict]:
        """The track list."""
        return [_summary(entry) for entry in Library(paths, name).entries()]

    @app.get("/api/libraries/{name}/tracks/{key}")
    def track(name: str, key: str) -> dict:
        """One track in full."""
        return _detail(Library(paths, name).entry(key))

    @app.put("/api/libraries/{name}/tracks/{key}")
    def save(name: str, key: str, body: SaveRequest) -> dict:
        """Save an edit."""
        return _detail(Library(paths, name).saveState(key, body.state, body.rebase))

    @app.delete("/api/libraries/{name}/tracks/{key}")
    def discard(name: str, key: str) -> dict:
        """Drop an edit, or remove a track that was added here."""
        Library(paths, name).discardEdit(key)
        return {"ok": True}

    @app.post("/api/libraries/{name}/drop")
    def drop(name: str, body: DroppedFile) -> dict:
        """Open a dropped song, adding it if rekordbox doesn't have it."""
        return {"key": addSong(
            Library(paths, name), cache, findInMusic(paths, body.name, body.size)
        )}

    @app.post("/api/libraries/{name}/tracks/{key}/extend")
    def extend(name: str, key: str, body: ExtendRequest) -> dict:
        """Create an extended edit."""
        library = Library(paths, name)
        plan = ExtendPlan(
            intro=Loop(**body.intro.model_dump()), outro=Loop(**body.outro.model_dump()),
            songStart=body.songStart, songEnd=body.songEnd,
        )
        return {"key": createExtended(library, library.entry(key), plan)}

    @app.post("/api/libraries/{name}/export")
    def export(name: str) -> dict:
        """Write the XML for rekordbox."""
        return Library(paths, name).export()


def _addAudioRoutes(app: FastAPI, paths: AppPaths, cache: AudioCache) -> None:
    """
    Routes for playback, the waveform and the grid tools.

    Args:
        app (FastAPI): The app.
        paths (AppPaths): The app's folders.
        cache (AudioCache): Decoded audio and measurements.

    Returns:
        None
    """

    def sourceOf(name: str, key: str) -> Path:
        """The audio file behind a track."""
        return paths.toLocal(Library(paths, name).entry(key).track.location)

    @app.get("/api/libraries/{name}/tracks/{key}/audio")
    def audio(name: str, key: str) -> FileResponse:
        """The track as WAV, which every browser can play with exact timing."""
        return FileResponse(cache.wav(sourceOf(name, key)), media_type="audio/wav")

    @app.get("/api/libraries/{name}/tracks/{key}/waveform")
    def waveform(name: str, key: str) -> Response:
        """Packed waveform bytes: low, mid, high per frame."""
        return Response(
            cache.waveform(sourceOf(name, key)), media_type="application/octet-stream"
        )

    @app.post("/api/libraries/{name}/tracks/{key}/fit")
    def fit(name: str, key: str, body: FitRequest) -> dict:
        """Find the tempo and beat position of a stretch."""
        return vars(fitGrid(cache.onsets(sourceOf(name, key)), body.start, body.end, body.nearBpm))

    @app.post("/api/libraries/{name}/tracks/{key}/drift")
    def drift(name: str, key: str, body: DriftRequest) -> list[dict]:
        """Measure how far the grid is from the beats."""
        markers = tempoMarkers(TrackState(tempo=body.tempo))
        return measureDrift(cache.onsets(sourceOf(name, key)), markers)
