"""Markdown and concept summary chunking for RAG embeddings (06-ai.md §1, D41, D57)."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

from apps.labs.models import Concept, ConceptOrigin, ConceptSource

MAX_CHUNK_CHARS = 1200
MAX_EMBED_TEXT_CHARS = 4000

_FENCE_OPEN_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
_H2_RE = re.compile(r"^##\s+(.+?)\s*$")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?。！？])\s+")


@dataclass(frozen=True, slots=True)
class ChunkDraft:
    heading: str
    content: str
    content_hash: str
    embed_text: str
    source_url: str | None = None
    license: str | None = None


def _is_fence_close(line: str, marker_char: str, marker_len: int) -> bool:
    stripped = line.lstrip(" ")
    if len(line) - len(stripped) > 3:
        return False
    run = 0
    while run < len(stripped) and stripped[run] == marker_char:
        run += 1
    return run >= marker_len and stripped[run:].strip() == ""


def _split_sections(title: str, markdown_body: str) -> list[tuple[str, str]]:
    """Split markdown on `## ` headings outside fenced code blocks (`###` stays inside)."""
    sections: list[tuple[str, list[str]]] = []
    current_heading = title.strip()
    current_lines: list[str] = []

    fence_char: str | None = None
    fence_len = 0

    for line in markdown_body.splitlines():
        if fence_char is not None:
            current_lines.append(line)
            if _is_fence_close(line, fence_char, fence_len):
                fence_char = None
                fence_len = 0
            continue

        open_match = _FENCE_OPEN_RE.match(line)
        if open_match:
            marker = open_match.group(1)
            fence_char = marker[0]
            fence_len = len(marker)
            current_lines.append(line)
            continue

        h2_match = _H2_RE.match(line)
        if h2_match:
            body_so_far = "\n".join(current_lines).strip()
            if body_so_far:
                sections.append((current_heading, current_lines))
            current_heading = h2_match.group(1).strip()
            current_lines = []
            continue

        current_lines.append(line)

    trailing_body = "\n".join(current_lines).strip()
    if trailing_body:
        sections.append((current_heading, current_lines))

    return [(heading, "\n".join(lines).strip()) for heading, lines in sections]


def _split_paragraphs_preserving_fences(text: str) -> list[str]:
    """Split text on blank lines while keeping fenced code blocks intact as single atoms."""
    atoms: list[str] = []
    current: list[str] = []
    fence_char: str | None = None
    fence_len = 0

    for line in text.splitlines():
        if fence_char is not None:
            current.append(line)
            if _is_fence_close(line, fence_char, fence_len):
                fence_char = None
                fence_len = 0
            continue

        open_match = _FENCE_OPEN_RE.match(line)
        if open_match:
            # Flush preceding prose paragraph so fenced code stays its own atomic block
            if current and "\n".join(current).strip():
                atoms.append("\n".join(current).strip())
                current = []
            marker = open_match.group(1)
            fence_char = marker[0]
            fence_len = len(marker)
            current.append(line)
            continue

        if line.strip() == "":
            if current:
                block = "\n".join(current).strip()
                if block:
                    atoms.append(block)
                current = []
        else:
            current.append(line)

    if current:
        block = "\n".join(current).strip()
        if block:
            atoms.append(block)

    return atoms


def _pack_units(units: list[str], *, sep: str, max_chars: int) -> list[str]:
    packed: list[str] = []
    current = ""
    for unit in units:
        if not unit:
            continue
        if not current:
            current = unit
        elif len(current) + len(sep) + len(unit) <= max_chars:
            current = f"{current}{sep}{unit}"
        else:
            packed.append(current)
            current = unit
    if current:
        packed.append(current)
    return packed


def _split_hard_chars(text: str, *, max_chars: int) -> list[str]:
    return [text[i : i + max_chars] for i in range(0, len(text), max_chars)]


def _split_sentences(line: str, *, max_chars: int) -> list[str]:
    sentences = [s.strip() for s in _SENTENCE_SPLIT_RE.split(line) if s.strip()]
    if len(sentences) <= 1:
        return _split_hard_chars(line, max_chars=max_chars)
    expanded: list[str] = []
    for sentence in sentences:
        if len(sentence) <= max_chars:
            expanded.append(sentence)
        else:
            expanded.extend(_split_hard_chars(sentence, max_chars=max_chars))
    return _pack_units(expanded, sep=" ", max_chars=max_chars)


def _split_lines(paragraph: str, *, max_chars: int) -> list[str]:
    lines = paragraph.splitlines()
    if len(lines) <= 1:
        return _split_sentences(paragraph, max_chars=max_chars)
    expanded: list[str] = []
    for line in lines:
        if len(line) <= max_chars:
            expanded.append(line)
        else:
            expanded.extend(_split_sentences(line, max_chars=max_chars))
    return _pack_units(expanded, sep="\n", max_chars=max_chars)


def _split_oversize_section(body: str, *, max_chars: int = MAX_CHUNK_CHARS) -> list[str]:
    """Split >1200-char section without overlap: paragraph -> line -> sentence -> char."""
    if len(body) <= max_chars:
        return [body]

    paragraphs = _split_paragraphs_preserving_fences(body)
    expanded: list[str] = []
    for para in paragraphs:
        if len(para) <= max_chars:
            expanded.append(para)
        else:
            expanded.extend(_split_lines(para, max_chars=max_chars))

    return _pack_units(expanded, sep="\n\n", max_chars=max_chars)


def chunk_experiment(title: str, markdown_body: str) -> list[ChunkDraft]:
    """Build RAG chunk drafts for a published experiment (06-ai.md §1)."""
    clean_title = title.strip()
    if not markdown_body or not markdown_body.strip():
        return []

    drafts: list[ChunkDraft] = []
    for heading, section_body in _split_sections(clean_title, markdown_body):
        trimmed_heading = heading.strip()[:255] or clean_title[:255]
        for part in _split_oversize_section(section_body, max_chars=MAX_CHUNK_CHARS):
            part_clean = part.strip()
            if not part_clean:
                continue
            formatted = f"{clean_title} — {trimmed_heading}\n\n{part_clean}"
            digest = hashlib.sha256(formatted.encode("utf-8")).hexdigest()
            drafts.append(
                ChunkDraft(
                    heading=trimmed_heading,
                    content=formatted,
                    content_hash=digest,
                    embed_text=formatted[:MAX_EMBED_TEXT_CHARS],
                    source_url=None,
                    license=None,
                )
            )
    return drafts


def chunk_collected_concept(
    concept: Concept,
    source: ConceptSource | None = None,
) -> ChunkDraft | None:
    """Build a single summary chunk for a `collected` concept (D57, library search only)."""
    if concept.origin != ConceptOrigin.COLLECTED:
        return None
    body = (concept.summary or "").strip()
    if not body:
        return None

    heading = concept.name.strip()[:255] or concept.slug[:255]
    source_url = source.source_url if source else None
    license_str = source.license if source else None
    formatted = f"{heading}\n\n{body}"
    hash_input = f"concept:{concept.slug}\n{formatted}\n{source_url or ''}\n{license_str or ''}"
    digest = hashlib.sha256(hash_input.encode("utf-8")).hexdigest()
    return ChunkDraft(
        heading=heading,
        content=formatted,
        content_hash=digest,
        embed_text=formatted[:MAX_EMBED_TEXT_CHARS],
        source_url=source_url,
        license=license_str,
    )
