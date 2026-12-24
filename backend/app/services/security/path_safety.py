"""Filesystem path-safety utilities rejecting symlink traversal and non-regular files.

Designed for operator-configured external model, calibration, and PKI trust-store
paths (including Docker volume mounts outside the repository root):
- Does NOT arbitrarily confine paths inside the repository directory.
- Rejects embedded NUL bytes and raw `..` traversal segments before normalization.
- Walks EVERY path component (ancestors and leaf) rejecting POSIX symlinks and
  Windows NTFS reparse points / directory junctions.
- Verifies expected file type (`S_ISREG` for files, `S_ISDIR` for directories).
- Confirms `os.path.realpath()` matches the walked absolute path with no redirection.
- Provides `open_regular_file_no_follow()` using `O_NOFOLLOW` (where supported) plus
  `lstat`/`fstat` inode matching to close check-then-open TOCTOU races.
"""
import os
import stat
from typing import IO, Optional, Tuple

_REPARSE_POINT_ATTR = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)


class UnsafePathError(ValueError):
    """Raised when a configured filesystem path fails symlink or file-type safety checks."""


def _is_link_or_reparse(path: str, st: os.stat_result) -> bool:
    if os.path.islink(path) or stat.S_ISLNK(st.st_mode):
        return True
    if _REPARSE_POINT_ATTR:
        attrs = getattr(st, "st_file_attributes", 0)
        if attrs & _REPARSE_POINT_ATTR:
            return True
    return False


def _split_raw_components(raw_path: str) -> Tuple[str, list[str]]:
    """Splits a raw path (without collapsing '..') into (anchor, [segments...])."""
    normalized_seps = raw_path.replace("/", os.sep)
    drive, tail = os.path.splitdrive(normalized_seps)
    is_abs = tail.startswith(os.sep)

    raw_parts = [seg for seg in tail.split(os.sep) if seg != ""]
    if any(seg == ".." for seg in raw_parts):
        raise UnsafePathError("Path must not contain parent-directory ('..') traversal segments.")
    parts = [seg for seg in raw_parts if seg != "."]

    if is_abs:
        anchor = (drive + os.sep) if drive else os.sep
        return anchor, parts

    if drive:
        # Drive-relative Windows path (e.g. C:foo\bar) is ambiguous; reject fail-closed.
        raise UnsafePathError("Drive-relative paths are not permitted.")

    cwd = os.path.abspath(os.getcwd())
    cwd_drive, cwd_tail = os.path.splitdrive(cwd)
    cwd_anchor = (cwd_drive + os.sep) if cwd_drive else os.sep
    cwd_parts = [seg for seg in cwd_tail.split(os.sep) if seg not in ("", ".")]
    return cwd_anchor, cwd_parts + parts


def validate_no_symlink_path(raw_path: Optional[str], *, expect_dir: bool = False) -> str:
    """Validates every component of `raw_path` against symlinks/reparse points and file type.

    Returns the resolved absolute path on success; raises `UnsafePathError` otherwise.
    """
    if not raw_path or not isinstance(raw_path, str):
        raise UnsafePathError("Path is empty or invalid.")
    if "\x00" in raw_path:
        raise UnsafePathError("Path contains invalid NUL byte.")
    clean = raw_path.strip()
    if not clean:
        raise UnsafePathError("Path is empty or whitespace.")

    anchor, parts = _split_raw_components(clean)
    if not parts and not expect_dir:
        raise UnsafePathError("Path refers to a filesystem root directory, not a regular file.")

    # Check the anchor itself (rarely a symlink, still fail-closed if lstat fails).
    try:
        anchor_st = os.lstat(anchor)
    except OSError as exc:
        raise UnsafePathError(f"Unable to inspect path root: {type(exc).__name__}.") from exc
    if _is_link_or_reparse(anchor, anchor_st):
        raise UnsafePathError("Path root is a symlink or reparse point.")
    if not stat.S_ISDIR(anchor_st.st_mode):
        raise UnsafePathError("Path root is not a directory.")

    current = anchor
    last_index = len(parts) - 1
    for idx, seg in enumerate(parts):
        current = os.path.join(current, seg)
        try:
            st = os.lstat(current)
        except OSError as exc:
            raise UnsafePathError(f"Path component is missing or inaccessible: {type(exc).__name__}.") from exc
        if _is_link_or_reparse(current, st):
            if idx == last_index:
                raise UnsafePathError("Target path is a symlink or reparse point.")
            raise UnsafePathError("A parent directory in the configured path is a symlink or reparse point.")

        if idx < last_index:
            if not stat.S_ISDIR(st.st_mode):
                raise UnsafePathError("Intermediate path component is not a directory.")
        else:
            if expect_dir:
                if not stat.S_ISDIR(st.st_mode):
                    raise UnsafePathError("Target path is not a directory.")
            else:
                if not stat.S_ISREG(st.st_mode):
                    raise UnsafePathError("Target path is not a regular file.")

    resolved = os.path.realpath(current)
    if os.path.normcase(resolved) != os.path.normcase(current):
        raise UnsafePathError("Configured path resolves unexpectedly through redirection or alias.")
    return current


def open_regular_file_no_follow(
    raw_path: Optional[str],
    *,
    mode: str = "rb",
    encoding: Optional[str] = None,
) -> Tuple[IO, str]:
    """Safely validates and opens a regular file without following symlinks (TOCTOU-resistant)."""
    if mode not in ("rb", "r"):
        raise ValueError("Only read modes ('rb', 'r') are supported.")
    safe_path = validate_no_symlink_path(raw_path, expect_dir=False)
    try:
        pre_st = os.lstat(safe_path)
    except OSError as exc:
        raise UnsafePathError(f"Unable to stat validated file: {type(exc).__name__}.") from exc
    if _is_link_or_reparse(safe_path, pre_st) or not stat.S_ISREG(pre_st.st_mode):
        raise UnsafePathError("Target file changed or is not a regular file.")

    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    try:
        fd = os.open(safe_path, flags)
    except OSError as exc:
        raise UnsafePathError(f"Unable to open file safely: {type(exc).__name__}.") from exc

    try:
        f_st = os.fstat(fd)
        if not stat.S_ISREG(f_st.st_mode):
            raise UnsafePathError("Opened file descriptor is not a regular file.")
        if pre_st.st_ino and f_st.st_ino and (pre_st.st_dev != f_st.st_dev or pre_st.st_ino != f_st.st_ino):
            raise UnsafePathError("Target file was replaced during open (TOCTOU mismatch).")
        if mode == "rb":
            fh: IO = os.fdopen(fd, "rb")
        else:
            fh = os.fdopen(fd, "r", encoding=encoding or "utf-8")
        return fh, safe_path
    except Exception:
        os.close(fd)
        raise
