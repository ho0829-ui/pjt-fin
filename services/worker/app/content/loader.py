"""YAML and front-matter parsing for untrusted content files.

`ContentLoader` is a `yaml.SafeLoader` subclass (only plain data types are constructed)
that additionally rejects anchors/aliases (billion-laughs expansion), duplicate mapping
keys (silently dropped in plain YAML), and implicit timestamps (not JSON-serializable).
"""

import math
import re
from typing import Any

import yaml
from yaml.constructor import ConstructorError
from yaml.events import AliasEvent, NodeEvent
from yaml.nodes import MappingNode, Node

_TIMESTAMP_TAG = "tag:yaml.org,2002:timestamp"


class ContentYAMLError(Exception):
    """Invalid YAML or front matter; message is safe to show (no file contents)."""


class ContentLoader(yaml.SafeLoader):
    yaml_implicit_resolvers = {
        first: [(tag, regexp) for tag, regexp in resolvers if tag != _TIMESTAMP_TAG]
        for first, resolvers in yaml.SafeLoader.yaml_implicit_resolvers.items()
    }

    def compose_node(self, parent: Node | None, index: Any) -> Node | None:  # type: ignore[override]
        event = self.peek_event()
        if isinstance(event, AliasEvent):
            raise ConstructorError(None, None, "별칭(*alias)은 허용하지 않습니다", event.start_mark)
        if isinstance(event, NodeEvent) and event.anchor is not None:
            raise ConstructorError(
                None, None, "앵커(&anchor)는 허용하지 않습니다", event.start_mark
            )
        return super().compose_node(parent, index)

    def construct_mapping(self, node: MappingNode, deep: bool = False) -> dict[Any, Any]:  # type: ignore[override]
        seen: set[Any] = set()
        for key_node, _ in node.value:
            key = self.construct_object(key_node, deep=deep)  # type: ignore[no-untyped-call]
            try:
                duplicate = key in seen
            except TypeError:
                raise ConstructorError(
                    None, None, "매핑 키로 쓸 수 없는 값입니다", key_node.start_mark
                ) from None
            if duplicate:
                raise ConstructorError(
                    None, None, f"키가 중복되었습니다: {key!r}", key_node.start_mark
                )
            seen.add(key)
        return super().construct_mapping(node, deep=deep)


def load_yaml(text: str) -> Any:
    try:
        data = yaml.load(text, Loader=ContentLoader)
    except yaml.MarkedYAMLError as exc:
        mark = exc.problem_mark or exc.context_mark
        where = f" (줄 {mark.line + 1}, 열 {mark.column + 1})" if mark is not None else ""
        problem = exc.problem or exc.context or "YAML 문법 오류"
        raise ContentYAMLError(f"YAML 오류{where}: {problem}") from None
    except yaml.YAMLError as exc:
        raise ContentYAMLError(f"YAML 오류: {type(exc).__name__}") from None
    # A raw NUL is rejected by the YAML reader, but escapes ("\0", "\x00", "\u0000") are
    # not; Postgres TEXT/JSONB cannot store U+0000, so report it here (exit 1, not 2).
    bad = nul_path(data)
    if bad is not None:
        raise ContentYAMLError(f"YAML 오류: NUL 문자(\\0)는 쓸 수 없습니다 ({bad or '최상위'})")
    return data


_FM_OPEN = re.compile(r"\A---[ \t]*\r?\n")
_FM_CLOSE = re.compile(r"^---[ \t]*(?:\r?\n|\Z)", re.MULTILINE)


def split_front_matter(text: str) -> tuple[str, str]:
    """Return (front matter YAML, body). The body is kept exactly as written."""
    opening = _FM_OPEN.match(text)
    if opening is None:
        raise ContentYAMLError("파일이 '---' 머리말로 시작해야 합니다")
    closing = _FM_CLOSE.search(text, opening.end())
    if closing is None:
        raise ContentYAMLError("머리말을 닫는 '---' 줄이 없습니다")
    return text[opening.end() : closing.start()], text[closing.end() :]


def json_incompatible_path(value: Any, path: str = "") -> str | None:
    """Return the first path whose value cannot be stored as JSON(B), else None."""
    if value is None or isinstance(value, bool | str | int):
        return None
    if isinstance(value, float):
        return None if math.isfinite(value) else path
    if isinstance(value, list):
        for i, item in enumerate(value):
            found = json_incompatible_path(item, f"{path}[{i}]")
            if found is not None:
                return found
        return None
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                return f"{path}.{key!r}" if path else repr(key)
            found = json_incompatible_path(item, f"{path}.{key}" if path else key)
            if found is not None:
                return found
        return None
    return path


def nul_path(value: Any, path: str = "") -> str | None:
    """Return the first path whose string (key or value) contains U+0000, else None."""
    if isinstance(value, str):
        return path if "\x00" in value else None
    if isinstance(value, list):
        for i, item in enumerate(value):
            found = nul_path(item, f"{path}[{i}]")
            if found is not None:
                return found
        return None
    if isinstance(value, dict):
        for key, item in value.items():
            if isinstance(key, str) and "\x00" in key:
                return path or "(키)"
            found = nul_path(item, f"{path}.{key}" if path else str(key))
            if found is not None:
                return found
        return None
    return None
