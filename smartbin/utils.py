"""
Utility helpers for SmartBin.

Provides file classification (text vs binary), SHA-256 hashing,
Windows hidden-attribute toggling, and path normalization.
"""

import ctypes
import hashlib
import mimetypes
import os


# ── File classification ──────────────────────────────────────────────

# Extensions that are always treated as text, even if mimetypes disagrees
_TEXT_EXTENSIONS = {
    ".txt", ".md", ".py", ".js", ".ts", ".html", ".css", ".json",
    ".xml", ".yaml", ".yml", ".csv", ".log", ".ini", ".cfg", ".toml",
    ".rst", ".tex", ".bat", ".ps1", ".sh", ".c", ".cpp", ".h", ".java",
    ".go", ".rs", ".rb", ".php", ".sql", ".r", ".m", ".swift",
}

_PROBE_SIZE = 8192  # bytes to read for binary detection


def is_text_file(path: str) -> bool:
    """
    Determine whether *path* points to a text file.

    Strategy:
      1. Check file extension against a known-text list.
      2. Ask ``mimetypes`` for a MIME guess.
      3. Fall back to reading the first 8 KB and attempting a UTF-8 decode.
    """
    ext = os.path.splitext(path)[1].lower()
    if ext in _TEXT_EXTENSIONS:
        return True

    mime, _ = mimetypes.guess_type(path)
    if mime and mime.startswith("text/"):
        return True

    # Binary probe: try decoding the first chunk as UTF-8
    try:
        with open(path, "rb") as f:
            chunk = f.read(_PROBE_SIZE)
        chunk.decode("utf-8")
        return True
    except (UnicodeDecodeError, OSError):
        return False


# ── Hashing ──────────────────────────────────────────────────────────

def file_hash(path: str) -> str:
    """Return the SHA-256 hex digest of the file at *path*."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


# ── Windows hidden attribute ─────────────────────────────────────────

_FILE_ATTRIBUTE_HIDDEN = 0x02


def set_hidden(path: str) -> None:
    """
    Set the Windows *Hidden* attribute on *path* so it doesn't
    clutter Explorer.  No-op on non-Windows systems.
    """
    if os.name == "nt":
        try:
            ctypes.windll.kernel32.SetFileAttributesW(str(path), _FILE_ATTRIBUTE_HIDDEN)
        except Exception:
            pass  # best-effort; don't crash if it fails


# ── Path helpers ─────────────────────────────────────────────────────

def relative_key(path: str, base: str) -> str:
    """
    Return a normalised, forward-slash relative path suitable for
    use as a metadata key.

    >>> relative_key("C:/demo/sub/file.txt", "C:/demo")
    'sub/file.txt'
    """
    return os.path.relpath(path, base).replace("\\", "/")


SMARTBIN_DIR = ".smartbin"


def smartbin_path(target_folder: str) -> str:
    """Return the absolute path to the .smartbin directory."""
    return os.path.join(target_folder, SMARTBIN_DIR)


def is_inside_smartbin(path: str, target_folder: str) -> bool:
    """Return True if *path* is inside the .smartbin directory."""
    sb = os.path.normpath(smartbin_path(target_folder))
    return os.path.normpath(path).startswith(sb)
