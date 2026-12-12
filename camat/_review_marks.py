"""Shared unambiguous parser for ``camat-review-page`` v2 ``Copy summary`` marks.

Stdlib-only internal helper shared between :mod:`camat._review_page_v2` and
:mod:`camat.collation.apply`. Parentheses are sanitized out of the display
metadata when exported by ``collation.js`` so ``([^()]*)`` can never be
spoofed by free-text measure labels or notes.
"""
from __future__ import annotations

from pathlib import Path
import re

MARK_LINE_RE = re.compile(
    r"^-\s+(?P<fid>[A-Za-z0-9][A-Za-z0-9_.-]*)\s+\([^()]*\)"
    r"(?:\s+\[sha:(?P<sha>[0-9a-f]{8,64})\])?:\s*"
    r"(?P<decision>[a-z0-9_-]+|\(no answer\))"
    r"(?:\s*\|\s*(?P<note>.*))?$"
)


def parse_review_marks(source: str | Path, *, strict: bool = True) -> dict[str, dict[str, str]]:
    """Parse ``Copy summary`` lines into ``{fid: {"decision": ..., "note": ..., "sha": ...}}``."""
    if isinstance(source, Path) or (
        isinstance(source, str) and "\n" not in source and Path(source).is_file()
    ):
        text = Path(source).read_text(encoding="utf-8")
    else:
        text = str(source)

    marks: dict[str, dict[str, str]] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line.startswith("- "):
            continue
        match = MARK_LINE_RE.match(line)
        if match is None:
            if strict:
                raise ValueError(f"Unparseable mark line: {raw!r}")
            continue
        fid = match.group("fid")
        if fid in marks:
            if strict:
                raise ValueError(f"Duplicate mark for finding {fid!r}")
            continue
        marks[fid] = {
            "decision": match.group("decision"),
            "note": (match.group("note") or "").strip(),
            "sha": (match.group("sha") or "").strip(),
        }
    return marks
