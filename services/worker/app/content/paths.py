"""Locating the content root and reading files from it without leaving it.

Content is untrusted input: symlinks are rejected, every path is resolved and checked to
stay under the root, and files are size-capped before they are parsed.
"""

import os
from dataclasses import dataclass
from pathlib import Path

CONTENT_DIR_NAME = "content"
BUILDINGS_FILE = "_buildings.yaml"
CONCEPTS_FILE = "_concepts.yaml"
SCHEMA_DIR_REL = Path("docs/openapi/schemas/experiment-types")
MAX_FILE_BYTES = 512 * 1024
IGNORED_NAMES = frozenset({"CLAUDE.md", "AGENTS.md", "README.md"})


class ContentRootError(Exception):
    """The content root or schema directory cannot be used (CLI exit code 2)."""


class UnsafeFileError(Exception):
    """A content file is a symlink, escapes the root, is too large, or is not UTF-8."""


def find_content_root(starts: tuple[Path, ...] | None = None) -> Path:
    """Walk upward from cwd and this package for a `content/_buildings.yaml`."""
    search = (Path.cwd(), Path(__file__).resolve().parent) if starts is None else starts
    for start in search:
        for candidate in (start, *start.parents):
            content = candidate / CONTENT_DIR_NAME
            if (content / BUILDINGS_FILE).is_file():
                return content.resolve()
    raise ContentRootError(
        f"{CONTENT_DIR_NAME}/{BUILDINGS_FILE}를 찾지 못했습니다. --root로 지정하세요"
    )


def default_schema_dir(root: Path) -> Path:
    return root.parent / SCHEMA_DIR_REL


def resolve_dir(path: Path, label: str) -> Path:
    resolved = path.expanduser().resolve()
    if not resolved.is_dir():
        raise ContentRootError(f"{label} 디렉터리가 없습니다: {path}")
    return resolved


def display_path(root: Path, path: Path) -> str:
    """Repo-style path used in reports and `experiments.content_path` (`content/os/x.md`)."""
    rel = path.relative_to(root).as_posix()
    return f"{CONTENT_DIR_NAME}/{rel}" if rel != "." else CONTENT_DIR_NAME


@dataclass(frozen=True)
class DirEntry:
    name: str
    path: Path
    is_dir: bool
    is_file: bool
    is_symlink: bool


def list_dir(directory: Path) -> list[DirEntry]:
    """Sorted entries without following symlinks."""
    entries: list[DirEntry] = []
    with os.scandir(directory) as it:
        for entry in it:
            entries.append(
                DirEntry(
                    name=entry.name,
                    path=Path(entry.path),
                    is_dir=entry.is_dir(follow_symlinks=False),
                    is_file=entry.is_file(follow_symlinks=False),
                    is_symlink=entry.is_symlink(),
                )
            )
    return sorted(entries, key=lambda e: e.name)


def read_bytes_under(root: Path, path: Path, *, max_bytes: int = MAX_FILE_BYTES) -> bytes:
    """Read a regular file that must stay inside `root` (no symlinks, size-capped)."""
    if path.is_symlink():
        raise UnsafeFileError("심볼릭 링크는 허용하지 않습니다")
    resolved = path.resolve()
    if not resolved.is_relative_to(root):
        raise UnsafeFileError("루트 밖을 가리키는 경로입니다")
    if not resolved.is_file():
        raise UnsafeFileError("일반 파일이 아닙니다")
    size = resolved.stat().st_size
    if size > max_bytes:
        raise UnsafeFileError(f"파일이 너무 큽니다 ({size} > {max_bytes} bytes)")
    with resolved.open("rb") as fh:
        data = fh.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise UnsafeFileError(f"파일이 너무 큽니다 (> {max_bytes} bytes)")
    return data


def decode_utf8(data: bytes) -> str:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise UnsafeFileError(f"UTF-8 파일이 아닙니다 (byte {exc.start})") from None
    if "\x00" in text:
        # Valid UTF-8, but Postgres TEXT cannot store it: a validation error, not a DB error.
        raise UnsafeFileError(f"NUL 문자(\\x00)가 들어 있습니다 (byte {data.index(0)})")
    return text
