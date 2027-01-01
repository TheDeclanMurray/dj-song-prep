"""
Translate between rekordbox's file locations and the folders this app can see.

rekordbox stores paths as they are on the DJ's computer ("file://localhost/Users/me/Music/...").
Inside Docker the same folder is mounted somewhere else ("/music"). This module converts both
ways, and refuses any path outside the mounted folders.
"""

from __future__ import annotations

import os
import unicodedata
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from urllib.parse import quote, unquote

LOCATION_PREFIX = "file://localhost"

# macOS and other systems can store accented letters as one character or as letter + accent.
UNICODE_FORMS = ("NFC", "NFD")


@dataclass
class FolderMapping:
    """
    One folder as rekordbox names it and as this app reaches it.

    Attributes:
        xmlPath (str): The folder's path in the XML, with forward slashes and no trailing one.
        localPath (Path): The same folder as seen by this process.
    """

    xmlPath: str
    localPath: Path


@dataclass
class AppPaths:
    """
    Every folder the web app uses.

    Attributes:
        data (Path): XML exports go in here; edits, cache and output live in its subfolders.
        music (FolderMapping): The music library. Only ever read.
        extended (FolderMapping): Where new extended edits are written.
        settings (Path): The settings.toml file.
    """

    data: Path
    music: FolderMapping
    extended: FolderMapping
    settings: Path

    @property
    def edits(self) -> Path:
        """Folder of saved edits, one JSON file per track."""
        return self.data / "edits"

    @property
    def cache(self) -> Path:
        """Folder of decoded audio and measurements; safe to delete at any time."""
        return self.data / "cache"

    @property
    def importFile(self) -> Path:
        """The XML rekordbox imports. Always the same path, so it only needs selecting once."""
        return self.data / "export" / "rekordbox-import.xml"

    def toLocal(self, location: str) -> Path:
        """
        Find the real file behind a rekordbox location.

        Args:
            location (str): A "file://localhost/..." URL from the XML.

        Returns:
            Path: The existing file.

        Raises:
            ValueError: If the location is not inside a mounted folder.
            FileNotFoundError: If the folder is mounted but the file is missing.
        """
        xmlPath = decodeLocation(location)
        # Try the longest folder first, in case the extended folder is inside the music folder.
        mappings = sorted(
            (self.music, self.extended), key=lambda item: len(item.xmlPath), reverse=True
        )
        for mapping in mappings:
            relative = _relativeTo(xmlPath, mapping.xmlPath)
            if relative is None:
                continue
            for form in UNICODE_FORMS:
                candidate = (mapping.localPath / unicodedata.normalize(form, relative)).resolve()
                # resolve() collapses any "..", so this blocks paths that climb out.
                if not candidate.is_relative_to(mapping.localPath.resolve()):
                    raise ValueError(f"path leaves the mounted folder: {xmlPath}")
                if candidate.is_file():
                    return candidate
            raise FileNotFoundError(f"audio file not found: {xmlPath}")
        raise ValueError(
            f"{xmlPath} is outside the mounted music folder ({self.music.xmlPath}). "
            "Check MUSIC_DIR in .env"
        )

    def toLocation(self, localFile: Path, mapping: FolderMapping) -> str:
        """
        Build the rekordbox location for a file this app can see.

        Args:
            localFile (Path): A file inside `mapping.localPath`.
            mapping (FolderMapping): The folder it is in.

        Returns:
            str: A "file://localhost/..." URL as rekordbox would write it.

        Raises:
            ValueError: If the file is not inside the folder.
        """
        relative = localFile.relative_to(mapping.localPath).as_posix()
        full = f"{mapping.xmlPath}/{relative}"
        # Windows paths start with a drive letter and need the extra leading slash.
        full = full if full.startswith("/") else f"/{full}"
        return LOCATION_PREFIX + quote(full, safe="/:")


def decodeLocation(location: str) -> str:
    """
    Turn a rekordbox location URL into a plain path.

    Args:
        location (str): A "file://localhost/..." URL.

    Returns:
        str: The path, such as "/Users/me/a b.mp3" or "C:/Music/a.mp3".

    Raises:
        ValueError: If it is not a local file URL.
    """
    if not location.startswith(LOCATION_PREFIX + "/"):
        raise ValueError(f"not a local file location: {location!r}")
    path = unquote(location[len(LOCATION_PREFIX):])
    isWindows = len(path) > 2 and path[2] == ":"
    return path[1:] if isWindows else path


def _relativeTo(path: str, folder: str) -> str | None:
    """
    The part of a path below a folder.

    Args:
        path (str): A full path with forward slashes.
        folder (str): The folder, without a trailing slash.

    Returns:
        str | None: The remainder, or None when the path is not in the folder. Case is ignored,
            as it is on Mac and Windows disks.
    """
    path = unicodedata.normalize("NFC", path)
    prefix = unicodedata.normalize("NFC", folder) + "/"
    if path.casefold().startswith(prefix.casefold()):
        return str(PurePosixPath(path[len(prefix):]))
    return None


def normaliseFolder(folder: str) -> str:
    """
    Tidy a folder path from .env so it can be compared with XML paths.

    Args:
        folder (str): A Mac, Linux or Windows path.

    Returns:
        str: Forward slashes, no trailing slash.
    """
    return folder.strip().replace("\\", "/").rstrip("/")


def _requireEnv(name: str) -> str:
    """
    Read a required environment variable.

    Args:
        name (str): The variable's name.

    Returns:
        str: Its value.

    Raises:
        ValueError: If it is missing or blank.
    """
    value = os.environ.get(name, "").strip()
    if not value:
        raise ValueError(f"{name} is not set. Copy .env.example to .env and fill it in")
    return value


def loadPaths() -> AppPaths:
    """
    Build the folder settings from environment variables (set by docker-compose.yml).

    Returns:
        AppPaths: The folders, with the app's own subfolders created.

    Raises:
        ValueError: If a variable is missing or the music folder doesn't exist.
    """
    paths = AppPaths(
        data=Path(_requireEnv("DATA_ROOT")),
        music=FolderMapping(
            normaliseFolder(_requireEnv("MUSIC_PATH_IN_XML")), Path(_requireEnv("MUSIC_ROOT"))
        ),
        extended=FolderMapping(
            normaliseFolder(_requireEnv("EXTENDED_PATH_IN_XML")),
            Path(_requireEnv("EXTENDED_ROOT")),
        ),
        settings=Path(os.environ.get("SETTINGS_FILE", "settings.toml")),
    )
    if not paths.music.localPath.is_dir():
        raise ValueError(f"music folder not found: {paths.music.localPath}")
    ensureFolders(paths)
    return paths


def ensureFolders(paths: AppPaths) -> None:
    """
    Create the folders the app writes to.

    Args:
        paths (AppPaths): The folder settings.

    Returns:
        None
    """
    for folder in (paths.edits, paths.cache, paths.importFile.parent, paths.extended.localPath):
        folder.mkdir(parents=True, exist_ok=True)
