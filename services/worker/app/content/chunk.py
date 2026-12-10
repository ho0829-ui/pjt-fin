"""Experiment body → RAG chunks (F-TA-2, 06-ai.md §1). Pure functions, no I/O.

Rules
- Input is `experiments.content` (body without front matter, D36) plus the title, so the
  pipeline works from the DB alone (no content/ checkout needed in the container).
- Split at ATX `## ` headings outside fenced code blocks (``` / ~~~). `###` and deeper stay
  inside their section.
- Text before the first `##` becomes one chunk whose heading is the experiment title.
- Sections with an empty body are dropped; identical chunks within one experiment collapse.
- A section longer than `CHUNK_MAX_CHARS` is packed greedily by paragraphs (blank lines,
  code fences kept whole), then lines, then sentence ends, then hard character cuts. No
  overlap. Every piece keeps the section heading (no "(2/3)" suffix, so editing the first
  piece does not re-hash the later ones).
- Embedding input = "{title} — {heading}\\n\\n{content}" (just "{title}\\n\\n{content}" for
  the preamble). `content_hash` = sha256 of exactly that text, so any change to what the
  vector was made from (title, heading, body) re-embeds that chunk and nothing else.
"""

import hashlib
import re
from collections.abc import Callable
from dataclasses import dataclass

CHUNK_MAX_CHARS = 1_200
HEADING_MAX_CHARS = 255  # rag_chunks.heading varchar(255)

_FENCE_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
_H2_RE = re.compile(r"^ {0,3}##(?:[ \t]+(.*?))?[ \t]*$")
_CLOSING_HASHES_RE = re.compile(r"(?:^|[ \t]+)#+[ \t]*$")
_SENTENCE_END_RE = re.compile(r"(?<=[.!?。])\s+")


@dataclass(frozen=True)
class Chunk:
    heading: str
    content: str
    embed_text: str
    content_hash: str


class _Fence:
    """Tracks whether a line is inside a fenced code block (CommonMark-style closing)."""

    def __init__(self) -> None:
        self.marker: str | None = None

    def feed(self, line: str) -> bool:
        """Return True if `line` is a fence line or inside a fence."""
        match = _FENCE_RE.match(line)
        if self.marker is None:
            if match is not None and not (match.group(1)[0] == "`" and "`" in line[match.end() :]):
                self.marker = match.group(1)
                return True
            return False
        if (
            match is not None
            and match.group(1)[0] == self.marker[0]
            and len(match.group(1)) >= len(self.marker)
            and not line[match.end() :].strip()
        ):
            self.marker = None
        return True


def _heading_text(raw: str | None) -> str:
    text = _CLOSING_HASHES_RE.sub("", raw or "").strip()
    return " ".join(text.split())


def split_sections(body: str) -> list[tuple[str | None, str]]:
    """Return [(heading or None for the preamble, section text)] in document order."""
    sections: list[tuple[str | None, list[str]]] = [(None, [])]
    fence = _Fence()
    for line in body.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if not fence.feed(line):
            match = _H2_RE.match(line)
            if match is not None:
                sections.append((_heading_text(match.group(1)), []))
                continue
        sections[-1][1].append(line)
    return [(heading, "\n".join(lines).strip()) for heading, lines in sections]


def _paragraphs(text: str) -> list[str]:
    """Split on blank lines, keeping fenced code blocks whole."""
    out: list[str] = []
    current: list[str] = []
    fence = _Fence()
    for line in text.split("\n"):
        in_fence = fence.feed(line)
        if not in_fence and not line.strip():
            if current:
                out.append("\n".join(current))
                current = []
            continue
        current.append(line)
    if current:
        out.append("\n".join(current))
    return out


_Splitter = tuple[Callable[[str], list[str]], str]
_LEVELS: tuple[_Splitter, ...] = (
    (_paragraphs, "\n\n"),
    (lambda t: t.split("\n"), "\n"),
    (lambda t: _SENTENCE_END_RE.split(t), " "),
)


def split_long(text: str, max_chars: int = CHUNK_MAX_CHARS, level: int = 0) -> list[str]:
    """Pack `text` into pieces of at most `max_chars` characters (see module rules)."""
    text = text.strip()
    if len(text) <= max_chars:
        return [text] if text else []
    if level >= len(_LEVELS):
        return [p for i in range(0, len(text), max_chars) if (p := text[i : i + max_chars].strip())]
    split, sep = _LEVELS[level]
    parts = [p for p in split(text) if p.strip()]
    if len(parts) <= 1:
        return split_long(text, max_chars, level + 1)
    pieces: list[str] = []
    current = ""
    for part in parts:
        for piece in split_long(part, max_chars, level + 1):
            candidate = f"{current}{sep}{piece}" if current else piece
            if len(candidate) <= max_chars:
                current = candidate
            else:
                if current:
                    pieces.append(current)
                current = piece
    if current:
        pieces.append(current)
    return pieces


def embed_text(title: str, heading: str, content: str) -> str:
    if heading == title:
        return f"{title}\n\n{content}"
    return f"{title} — {heading}\n\n{content}"


def chunk_experiment(title: str, body: str, *, max_chars: int = CHUNK_MAX_CHARS) -> list[Chunk]:
    """Chunks of one experiment in document order (deduplicated by content_hash)."""
    title = " ".join(title.split())
    chunks: list[Chunk] = []
    seen: set[str] = set()
    for raw_heading, text in split_sections(body):
        heading = (raw_heading or title)[:HEADING_MAX_CHARS]
        for piece in split_long(text, max_chars):
            source = embed_text(title, heading, piece)
            digest = hashlib.sha256(source.encode("utf-8")).hexdigest()
            if digest in seen:
                continue
            seen.add(digest)
            chunks.append(
                Chunk(heading=heading, content=piece, embed_text=source, content_hash=digest)
            )
    return chunks
