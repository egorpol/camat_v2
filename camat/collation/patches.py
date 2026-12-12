"""Guarded, line-preserving XML patch engine for MEI collation proposals.

Proposals are stored as declarative JSON (``collation-patches.schema.json``) or
constructed via :class:`Proposal`. Every proposal verifies its exact XML
preconditions against the target measures before splicing, keeps measure-scoped
multiline edits strictly inside the selected measure(s), preserves untouched
lines and formatting, rejects duplicate ``xml:id`` values or newly introduced /
dangling local MEI references (via :mod:`camat.mei_references`), and emits a
compact unified diff with score line numbers.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import difflib
import hashlib
import json
from pathlib import Path
import re
from typing import Iterable, Mapping, Sequence

from lxml import etree

from ..mei_references import REFERENCE_ATTRS, resolve_pointer

XML_ID = "{http://www.w3.org/XML/1998/namespace}id"
_ID_ATTR = re.compile(r"""\bxml:id\s*=\s*(?:"([^"]+)"|'([^']+)')""")
_N_ATTR = re.compile(r"""\bn\s*=\s*(?:"([^"]+)"|'([^']+)')""")
_HUNK = re.compile(r"^@@ -(\d+)(,\d+)? \+(\d+)(,\d+)? @@$")
_FID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*\Z")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}\Z")
_VIRTUAL_DOC = Path("/__camat_collation_virtual__.mei")


class PatchError(ValueError):
    """Raised when a proposal spec or XML precondition fails."""


@dataclass(frozen=True)
class EditOp:
    """One exact line-preserving XML replacement (or deletion when ``after == ''``)."""

    before: str
    after: str
    scope: str = "measures"  # "measures" | "document"


@dataclass(frozen=True)
class AppendOp:
    """Insert an XML fragment immediately before a target ``</measure>``."""

    measure_open: str
    xml: str
    indent: str = "   "


@dataclass(frozen=True)
class Proposal:
    """Declarative line-preserving patch for one editorial collation finding."""

    fid: str
    measures: tuple[str, ...]
    summary: str
    highlight_ids: tuple[str, ...] = ()
    edits: tuple[EditOp, ...] = ()
    guards: tuple[str, ...] = ()
    appends: tuple[AppendOp, ...] = ()
    visual_expected: bool = True


@dataclass(frozen=True)
class ProposalRegistry:
    """Validated collection of proposals pinned to a baseline MEI SHA-256."""

    baseline_sha256: str
    proposals: dict[str, Proposal]
    order: tuple[str, ...]


@dataclass(frozen=True)
class _LineEdit:
    start: int
    end: int
    replacement: tuple[str, ...]


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: str | Path) -> str:
    return sha256_bytes(Path(path).read_bytes())


def proposal_digest(proposal: Proposal, *, length: int = 12) -> str:
    """Stable content digest binding review approvals to the exact proposal payload."""
    payload = {
        "measures": list(proposal.measures),
        "guards": list(proposal.guards),
        "edits": [
            {"before": e.before, "after": e.after, "scope": e.scope}
            for e in proposal.edits
        ],
        "appends": [
            {"measure_open": a.measure_open, "xml": a.xml, "indent": a.indent}
            for a in proposal.appends
        ],
        "highlight_ids": list(proposal.highlight_ids),
        "visual_expected": proposal.visual_expected,
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return sha256_bytes(raw)[:length]


def _norm_measure_selector(value: int | str) -> str:
    if isinstance(value, bool):
        raise PatchError(f"Invalid measure selector: {value!r}")
    text = str(value).strip()
    if not text:
        raise PatchError(f"Invalid empty measure selector: {value!r}")
    return text


def _ids(fragment: str) -> set[str]:
    return {m[0] or m[1] for m in _ID_ATTR.findall(fragment)}


def load_proposals(path_or_data: str | Path | dict) -> ProposalRegistry:
    """Load and validate a ``proposals.json`` registry."""
    if isinstance(path_or_data, dict):
        data = path_or_data
    else:
        path = Path(path_or_data)
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise PatchError(f"{path}: cannot read proposals JSON ({exc})") from exc
    if not isinstance(data, dict):
        raise PatchError("proposals root must be a JSON object")

    allowed_root = {"$schema", "version", "baseline_sha256", "proposals"}
    unknown_root = sorted(set(data) - allowed_root)
    if unknown_root:
        raise PatchError(f"proposals: unknown top-level keys: {', '.join(unknown_root)}")

    version = data.get("version")
    if isinstance(version, bool) or version != 1:
        raise PatchError(f"proposals.version: expected 1, got {version!r}")

    sha = data.get("baseline_sha256")
    if not isinstance(sha, str) or not _SHA256_RE.match(sha):
        raise PatchError(f"proposals.baseline_sha256: expected 64 lower-case hex chars, got {sha!r}")

    raw_list = data.get("proposals")
    if not isinstance(raw_list, list):
        raise PatchError("proposals.proposals: expected a list")

    proposals: dict[str, Proposal] = {}
    order: list[str] = []
    allowed_prop = {
        "fid", "measures", "summary", "highlight_ids",
        "visual_expected", "guards", "edits", "append",
    }
    for idx, item in enumerate(raw_list):
        where = f"proposals[{idx}]"
        if not isinstance(item, dict):
            raise PatchError(f"{where}: expected an object")
        unknown = sorted(set(item) - allowed_prop)
        if unknown:
            raise PatchError(f"{where}: unknown keys: {', '.join(unknown)}")
        fid = item.get("fid")
        if not isinstance(fid, str) or not _FID_RE.match(fid):
            raise PatchError(f"{where}.fid: invalid id {fid!r}")
        if fid in proposals:
            raise PatchError(f"{where}.fid: duplicate id {fid!r}")

        raw_measures = item.get("measures")
        if not isinstance(raw_measures, list) or not raw_measures:
            raise PatchError(f"{where}.measures: expected non-empty list")
        measures = tuple(_norm_measure_selector(m) for m in raw_measures)

        summary = item.get("summary")
        if not isinstance(summary, str) or not summary.strip():
            raise PatchError(f"{where}.summary: expected non-empty string")

        raw_hl = item.get("highlight_ids", [])
        if not isinstance(raw_hl, list) or not all(isinstance(x, str) and x for x in raw_hl):
            raise PatchError(f"{where}.highlight_ids: expected list of non-empty strings")

        vis = item.get("visual_expected", True)
        if not isinstance(vis, bool):
            raise PatchError(f"{where}.visual_expected: expected boolean")

        raw_guards = item.get("guards", [])
        if not isinstance(raw_guards, list) or not all(isinstance(x, str) and x for x in raw_guards):
            raise PatchError(f"{where}.guards: expected list of non-empty strings")

        raw_edits = item.get("edits", [])
        if not isinstance(raw_edits, list):
            raise PatchError(f"{where}.edits: expected list")
        edits: list[EditOp] = []
        for eidx, ed in enumerate(raw_edits):
            if not isinstance(ed, dict):
                raise PatchError(f"{where}.edits[{eidx}]: expected object")
            unk_e = sorted(set(ed) - {"before", "after", "scope"})
            if unk_e:
                raise PatchError(f"{where}.edits[{eidx}]: unknown keys: {', '.join(unk_e)}")
            before = ed.get("before")
            after = ed.get("after")
            scope = ed.get("scope", "measures")
            if not isinstance(before, str) or not before:
                raise PatchError(f"{where}.edits[{eidx}].before: expected non-empty string")
            if not isinstance(after, str):
                raise PatchError(f"{where}.edits[{eidx}].after: expected string")
            if scope not in ("measures", "document"):
                raise PatchError(f"{where}.edits[{eidx}].scope: expected 'measures' or 'document'")
            edits.append(EditOp(before=before, after=after, scope=scope))

        raw_append = item.get("append")
        appends: list[AppendOp] = []
        if raw_append is not None:
            append_items = raw_append if isinstance(raw_append, list) else [raw_append]
            for aidx, ap in enumerate(append_items):
                if not isinstance(ap, dict):
                    raise PatchError(f"{where}.append[{aidx}]: expected object")
                unk_a = sorted(set(ap) - {"measure_open", "xml", "indent"})
                if unk_a:
                    raise PatchError(f"{where}.append[{aidx}]: unknown keys: {', '.join(unk_a)}")
                mo = ap.get("measure_open")
                xml = ap.get("xml")
                ind = ap.get("indent", "   ")
                if not isinstance(mo, str) or not mo:
                    raise PatchError(f"{where}.append[{aidx}].measure_open: expected non-empty string")
                if not isinstance(xml, str) or not xml:
                    raise PatchError(f"{where}.append[{aidx}].xml: expected non-empty string")
                if not isinstance(ind, str):
                    raise PatchError(f"{where}.append[{aidx}].indent: expected string")
                appends.append(AppendOp(measure_open=mo, xml=xml, indent=ind))

        proposals[fid] = Proposal(
            fid=fid,
            measures=measures,
            summary=summary,
            highlight_ids=tuple(raw_hl),
            edits=tuple(edits),
            guards=tuple(raw_guards),
            appends=tuple(appends),
            visual_expected=vis,
        )
        order.append(fid)

    return ProposalRegistry(baseline_sha256=sha, proposals=proposals, order=tuple(order))


_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)


def _strip_xml_comments_preserve_lines(lines: list[str]) -> list[str]:
    """Replace XML comments with spaces while keeping exact line boundaries."""
    joined = "".join(lines)
    if "<!--" not in joined:
        return lines

    def _blank(match: re.Match) -> str:
        return re.sub(r"[^\r\n]", " ", match.group(0))

    cleaned = _COMMENT_RE.sub(_blank, joined)
    return cleaned.splitlines(keepends=True)


@dataclass(frozen=True)
class _MeasureSpan:
    line_range: range
    start_col: int
    close_tag_col: int
    end_col: int


def _scan_measure_ranges(
    lines: list[str],
) -> tuple[dict[str, list[_MeasureSpan]], dict[str, _MeasureSpan], dict[int, _MeasureSpan], set[int]]:
    """Index every ``<measure>`` block inside ``<music>`` by ``@n``, ``@xml:id``, and 1-based ordinal.

    Ignores XML comments and ``<meiHead><incip>``. Tracks exact opening and
    closing tag column spans so measure-scoped edits cannot modify sibling XML
    on boundary lines and appends never land inside comments.
    """
    clean_lines = _strip_xml_comments_preserve_lines(lines)
    by_n: dict[str, list[_MeasureSpan]] = {}
    by_id: dict[str, _MeasureSpan] = {}
    by_ord: dict[int, _MeasureSpan] = {}
    line_owners: dict[int, int] = {}
    shared_lines: set[int] = set()
    has_music = any("<music" in ln for ln in clean_lines)
    in_music = not has_music
    ordinal = 0

    current_start: int | None = None
    current_start_col = 0
    in_open_tag = False
    open_buf: list[str] = []
    current_n: str | None = None
    current_id: str | None = None

    def _record(
        start: int,
        stop: int,
        start_col: int,
        close_tag_col: int,
        end_col: int,
        m_n: str | None,
        m_id: str | None,
    ) -> None:
        nonlocal ordinal
        ordinal += 1
        rng = range(start, stop)
        span = _MeasureSpan(
            line_range=rng,
            start_col=start_col,
            close_tag_col=close_tag_col,
            end_col=end_col,
        )
        by_ord[ordinal] = span
        for li in rng:
            if li in line_owners:
                shared_lines.add(li)
            else:
                line_owners[li] = ordinal
        if m_n is not None:
            by_n.setdefault(m_n, []).append(span)
        if m_id is not None:
            if m_id in by_id:
                raise PatchError(f"Duplicate measure xml:id {m_id!r}")
            by_id[m_id] = span

    def _finish_open_tag(buf_text: str) -> tuple[str | None, str | None, bool, int]:
        gt = buf_text.find(">")
        head = buf_text[:gt] if gt != -1 else buf_text
        n_m = _N_ATTR.search(head)
        id_m = _ID_ATTR.search(head)
        m_n = (n_m.group(1) or n_m.group(2)) if n_m else None
        m_id = (id_m.group(1) or id_m.group(2)) if id_m else None
        self_closing = head.rstrip().endswith("/")
        return m_n, m_id, self_closing, (gt + 1 if gt != -1 else len(buf_text))

    for i, line in enumerate(clean_lines):
        if has_music:
            if not in_music:
                if "<music" in line:
                    in_music = True
                else:
                    continue
            elif "</music>" in line:
                in_music = False
                continue

        pos = 0
        while pos < len(line):
            if current_start is None:
                m_open = re.search(r"<measure(?:\s|>|/)", line[pos:])
                if not m_open:
                    break
                start_col = pos + m_open.start()
                current_start = i
                current_start_col = start_col
                chunk = line[start_col:]
                if ">" in chunk:
                    current_n, current_id, self_closing, adv = _finish_open_tag(chunk)
                    after_open = start_col + adv
                    if self_closing:
                        _record(current_start, i + 1, current_start_col, -1, after_open, current_n, current_id)
                        current_start = None
                        current_n = None
                        current_id = None
                        pos = after_open
                        continue
                    close_rel = line.find("</measure>", after_open)
                    if close_rel != -1:
                        end_col = close_rel + len("</measure>")
                        _record(current_start, i + 1, current_start_col, close_rel, end_col, current_n, current_id)
                        current_start = None
                        current_n = None
                        current_id = None
                        pos = end_col
                        continue
                    break
                else:
                    in_open_tag = True
                    open_buf = [chunk]
                    break
            elif in_open_tag:
                open_buf.append(line[pos:])
                if ">" in line[pos:]:
                    combined = "".join(open_buf)
                    current_n, current_id, self_closing, _ = _finish_open_tag(combined)
                    gt_in_line = line.find(">", pos)
                    after_open = gt_in_line + 1
                    in_open_tag = False
                    open_buf = []
                    if self_closing:
                        _record(current_start, i + 1, current_start_col, -1, after_open, current_n, current_id)
                        current_start = None
                        current_n = None
                        current_id = None
                        pos = after_open
                        continue
                    close_rel = line.find("</measure>", after_open)
                    if close_rel != -1:
                        end_col = close_rel + len("</measure>")
                        _record(current_start, i + 1, current_start_col, close_rel, end_col, current_n, current_id)
                        current_start = None
                        current_n = None
                        current_id = None
                        pos = end_col
                        continue
                break
            else:
                close_rel = line.find("</measure>", pos)
                if close_rel != -1:
                    end_col = close_rel + len("</measure>")
                    _record(current_start, i + 1, current_start_col, close_rel, end_col, current_n, current_id)
                    current_start = None
                    current_n = None
                    current_id = None
                    pos = end_col
                    continue
                break

    return by_n, by_id, by_ord, shared_lines


def _resolve_measure_ranges(
    lines: list[str],
    selectors: Iterable[str],
) -> tuple[dict[str, _MeasureSpan], dict[str, int], set[int]]:
    """Resolve selectors to ``(selector -> _MeasureSpan, selector -> 1-based ordinal, shared_lines)``."""
    by_n, by_id, by_ord, shared_lines = _scan_measure_ranges(lines)
    ord_by_span = {span: ord_idx for ord_idx, span in by_ord.items()}
    resolved: dict[str, _MeasureSpan] = {}
    ordinals: dict[str, int] = {}
    for sel in selectors:
        if sel in resolved:
            continue
        if sel.startswith("#"):
            mid = sel[1:]
            if not mid or mid not in by_id:
                raise PatchError(f"Missing measure {sel}")
            span = by_id[mid]
        elif sel.startswith("@") and sel[1:].isdigit():
            ord_idx = int(sel[1:])
            if ord_idx not in by_ord:
                raise PatchError(f"Missing measure ordinal {sel}")
            span = by_ord[ord_idx]
        else:
            hits = by_n.get(sel, [])
            if not hits:
                raise PatchError(f"Missing measure n={sel!r}")
            if len(hits) > 1:
                raise PatchError(
                    f"Measure n={sel!r} occurs {len(hits)} times; specify '#xml:id' or '@ordinal' instead"
                )
            span = hits[0]
        resolved[sel] = span
        ordinals[sel] = ord_by_span[span]
    return resolved, ordinals, shared_lines


def _locate(lines: list[str], indices: Sequence[int], expected: str, fid: str) -> _LineEdit:
    """Locate ``expected`` uniquely so EVERY matched line stays within ``indices``."""
    first_line, *rest = expected.splitlines()
    first_stripped = first_line.strip()
    idx_set = set(indices)
    hits = [i for i in indices if lines[i].strip() == first_stripped]
    if len(hits) != 1:
        raise PatchError(
            f"{fid}: expected 1 occurrence of {first_stripped!r}, found {len(hits)}"
        )
    i = hits[0]
    end = i + 1 + len(rest)
    if end > len(lines) or not all(k in idx_set for k in range(i, end)):
        raise PatchError(
            f"{fid}: multiline XML match starting at line {i + 1} extends outside allowed scope"
        )
    pad = lines[i][: len(lines[i]) - len(lines[i].lstrip())]
    expected_lines = [pad + first_stripped, *(pad + part for part in rest)]
    actual_lines = [line.rstrip("\r\n") for line in lines[i:end]]
    if actual_lines != expected_lines:
        raise PatchError(f"{fid}: unexpected XML context after {first_stripped!r}")
    return _LineEdit(i, end, ())


def _with_indent(lines: list[str], i: int, fragment: str, extra: str = "") -> tuple[str, ...]:
    if fragment == "":
        return ()
    line = lines[i]
    pad = line[: len(line) - len(line.lstrip())]
    eol = line[len(line.rstrip("\r\n")) :] or "\n"
    return tuple(pad + extra + part + eol for part in fragment.splitlines())


def _splice(lines: list[str], edits: Sequence[_LineEdit], start: int, end: int) -> list[str]:
    result: list[str] = []
    pos = start
    for edit in edits:
        if pos > edit.start:
            raise PatchError(f"Overlapping proposal edits at line {edit.start + 1}")
        result.extend(lines[pos : edit.start])
        result.extend(edit.replacement)
        pos = edit.end
    result.extend(lines[pos:end])
    return result


def _compact_diff(lines: list[str], edits: Sequence[_LineEdit]) -> str:
    """Unified diff of only the edited spans (+1 line context) with true line numbers."""
    groups: list[list[_LineEdit]] = []
    for edit in edits:
        if not groups or edit.start - groups[-1][-1].end > 2:
            groups.append([])
        groups[-1].append(edit)
    output: list[str] = []
    line_delta = 0
    for group in groups:
        start = max(0, group[0].start - 1)
        end = min(len(lines), group[-1].end + 1)
        before = [line.rstrip("\r\n") for line in lines[start:end]]
        after = [line.rstrip("\r\n") for line in _splice(lines, group, start, end)]
        hunk_lines = list(difflib.unified_diff(before, after, n=1, lineterm=""))
        for line in hunk_lines[2:]:
            match = _HUNK.match(line)
            if match:
                old, old_count, new, new_count = match.groups()
                line = (
                    f"@@ -{int(old) + start}{old_count or ''} "
                    f"+{int(new) + start + line_delta}{new_count or ''} @@"
                )
            output.append(line)
        line_delta += len(after) - len(before)
    return "\n".join(output)


def _element_owner_key(el, parents: dict) -> str:
    """Stable element identity for baseline-vs-post broken reference comparison."""
    eid = el.get(XML_ID)
    if eid:
        return f"#{eid}"
    parts: list[str] = []
    cur = el
    while cur is not None:
        par = parents.get(cur)
        tag = cur.tag.rsplit("}", 1)[-1] if isinstance(cur.tag, str) else ""
        if par is None:
            parts.append(tag)
            break
        same = [c for c in par if isinstance(c.tag, str) and c.tag == cur.tag]
        idx = next((i for i, c in enumerate(same) if c == cur), 0)
        parts.append(f"{tag}[{idx}]")
        cur = par
    return "/".join(reversed(parts))


def broken_local_refs(root, *, document_path: Path = _VIRTUAL_DOC) -> Counter[tuple[str, str, str]]:
    """Count ``(owner_key, attr, target_id)`` occurrences for every broken local MEI reference."""
    ids = {el.get(XML_ID) for el in root.iter() if el.get(XML_ID)}
    parents = {child: parent for parent in root.iter() for child in parent}
    doc_resolved = Path(document_path).resolve()
    broken: Counter[tuple[str, str, str]] = Counter()
    for el in root.iter():
        owner_key: str | None = None
        for attr in REFERENCE_ATTRS:
            val = el.get(attr)
            if not val:
                continue
            for tok in val.split():
                ptr = resolve_pointer(tok, el, doc_resolved, parents)
                if ptr.document == doc_resolved and ptr.has_fragment and ptr.fragment:
                    if ptr.fragment not in ids:
                        if owner_key is None:
                            owner_key = _element_owner_key(el, parents)
                        broken[(owner_key, attr, ptr.fragment)] += 1
    return broken


def _verify_measure_boundaries(
    fid: str,
    lines: list[str],
    located: _LineEdit,
    replacement: tuple[str, ...],
    selected_spans: Sequence[_MeasureSpan],
) -> None:
    """Ensure a measure-scoped edit never alters or injects XML outside the selected measure tags."""
    for sp in selected_spans:
        start_line = sp.line_range.start
        end_line = sp.line_range.stop - 1
        touches_start = located.start <= start_line < located.end
        touches_end = located.start <= end_line < located.end
        if not touches_start and not touches_end:
            continue

        orig_prefix = lines[start_line][: sp.start_col]
        orig_suffix = lines[end_line][sp.end_col :].rstrip("\r\n")

        if not replacement:
            if orig_prefix.strip() or orig_suffix.strip():
                raise PatchError(
                    f"{fid}: measure-scoped edit deletes XML outside measure boundaries on line {start_line + 1}"
                )
            continue

        clean_rep = _strip_xml_comments_preserve_lines(list(replacement))

        if touches_start:
            # Measure start line was rewritten: text before <measure must stay byte-identical
            first_raw = replacement[0] if located.start == start_line else None
            first_clean = clean_rep[0] if located.start == start_line else None
            if first_raw is not None and first_clean is not None:
                m_open = re.search(r"<measure(?:\s|>|/)", first_clean)
                if m_open is None:
                    raise PatchError(
                        f"{fid}: measure-scoped edit removed <measure> opening tag on line {start_line + 1}"
                    )
                if first_raw[: m_open.start()] != orig_prefix:
                    raise PatchError(
                        f"{fid}: measure-scoped edit modifies XML before <measure> on line {start_line + 1}"
                    )

        if touches_end:
            # Measure end line was rewritten: text after </measure> (or />) must stay byte-identical
            last_raw = replacement[-1] if located.end - 1 == end_line else None
            last_clean = clean_rep[-1] if located.end - 1 == end_line else None
            if last_raw is not None and last_clean is not None:
                if sp.close_tag_col >= 0:
                    close_pos = last_clean.find("</measure>")
                    if close_pos == -1:
                        raise PatchError(
                            f"{fid}: measure-scoped edit removed </measure> closing tag on line {end_line + 1}"
                        )
                    new_suffix = last_raw[close_pos + len("</measure>") :].rstrip("\r\n")
                else:
                    m_self = re.search(r"<measure\b[^>]*/>", last_clean)
                    if m_self is None:
                        raise PatchError(
                            f"{fid}: measure-scoped edit altered self-closing <measure/> boundary on line {end_line + 1}"
                        )
                    new_suffix = last_raw[m_self.end() :].rstrip("\r\n")
                if new_suffix != orig_suffix:
                    raise PatchError(
                        f"{fid}: measure-scoped edit modifies XML after </measure> on line {end_line + 1}"
                    )


def _plan_proposal(
    lines: list[str],
    spans: dict[str, _MeasureSpan],
    proposal: Proposal,
    *,
    shared_lines: set[int] = frozenset(),
) -> tuple[list[_LineEdit], dict]:
    fid = proposal.fid
    selected_spans = [spans[sel] for sel in proposal.measures]
    indices: list[int] = []
    seen_idx: set[int] = set()
    for sp in selected_spans:
        for i in sp.line_range:
            if i not in seen_idx:
                indices.append(i)
                seen_idx.add(i)
    indices.sort()
    all_indices = range(len(lines))

    for guard in proposal.guards:
        _locate(lines, indices, guard, fid)

    edits: list[_LineEdit] = []
    before_ids: set[str] = set()
    after_ids: set[str] = set()

    for op in proposal.edits:
        search_space = all_indices if op.scope == "document" else indices
        located = _locate(lines, search_space, op.before, fid)
        replacement = _with_indent(lines, located.start, op.after)
        if op.scope != "document":
            if any(li in shared_lines for li in range(located.start, located.end)):
                raise PatchError(
                    f"{fid}: line {located.start + 1} contains multiple <measure> elements; "
                    "measure-scoped line edits cannot safely rewrite shared measure lines"
                )
            _verify_measure_boundaries(fid, lines, located, replacement, selected_spans)
        edits.append(_LineEdit(located.start, located.end, replacement))
        before_ids.update(_ids(op.before))
        after_ids.update(_ids(op.after))

    # Group appends targeting the same single-line measure so multiple appends don't overlap
    single_line_appends: dict[tuple[int, int], list[AppendOp]] = {}
    for ap in proposal.appends:
        located = _locate(lines, indices, ap.measure_open, fid)
        if any(li in shared_lines for li in range(located.start, located.end)):
            raise PatchError(
                f"{fid}: line {located.start + 1} contains multiple <measure> elements; cannot append safely"
            )
        target_span = next(
            (sp for sp in selected_spans if sp.line_range.start == located.start),
            None,
        )
        if target_span is None:
            raise PatchError(f"{fid}: append measure_open did not match a resolved measure start")
        if target_span.close_tag_col < 0:
            raise PatchError(f"{fid}: cannot append into self-closing <measure/> at line {located.start + 1}")
        closing = target_span.line_range.stop - 1
        close_col = target_span.close_tag_col
        if lines[closing][:close_col].strip() == "":
            edits.append(_LineEdit(closing, closing, _with_indent(lines, closing, ap.xml, ap.indent)))
        else:
            single_line_appends.setdefault((closing, close_col), []).append(ap)
        after_ids.update(_ids(ap.xml))

    for (line_idx, close_pos), ops in single_line_appends.items():
        raw_line = lines[line_idx]
        eol = raw_line[len(raw_line.rstrip("\r\n")) :] or "\n"
        pad = raw_line[: len(raw_line) - len(raw_line.lstrip())]
        prefix = raw_line[:close_pos]
        suffix = raw_line[close_pos:].rstrip("\r\n")
        inserted = "".join(
            f"{eol}{pad}{op.indent}{part}" for op in ops for part in op.xml.splitlines()
        )
        edits.append(_LineEdit(line_idx, line_idx + 1, (f"{prefix}{inserted}{eol}{pad}{suffix}{eol}",)))

    edits.sort(key=lambda e: (e.start, e.end))
    diff = _compact_diff(lines, edits)
    if not diff:
        raise PatchError(f"{fid}: proposal produces no XML change")

    result = {
        "fid": fid,
        "proposal_hash": proposal_digest(proposal),
        "highlight_ids": list(proposal.highlight_ids),
        "deleted_ids": sorted(before_ids - after_ids),
        "xml_diff": diff,
        "visual_expected": proposal.visual_expected,
        "summary": proposal.summary,
        "touched_measures": list(proposal.measures),
    }
    return edits, result


def apply_proposals(
    mei_text: str,
    proposals: ProposalRegistry | dict[str, Proposal],
    fids: Sequence[str] | None = None,
    *,
    verify_baseline_sha256: str | None = None,
    document_path: str | Path | None = None,
) -> tuple[str, list[dict]]:
    """Apply selected proposals cleanly and verify XML, IDs, and MEI references."""
    if isinstance(proposals, ProposalRegistry):
        expected_sha = verify_baseline_sha256 if verify_baseline_sha256 is not None else proposals.baseline_sha256
        prop_map = proposals.proposals
        chosen = list(proposals.order) if fids is None else list(fids)
    else:
        expected_sha = verify_baseline_sha256
        prop_map = proposals
        chosen = list(prop_map) if fids is None else list(fids)

    if expected_sha is not None:
        actual_sha = sha256_bytes(mei_text.encode("utf-8"))
        if actual_sha != expected_sha:
            raise PatchError(
                f"Baseline MEI SHA-256 mismatch: got {actual_sha}, expected {expected_sha}"
            )

    if len(set(chosen)) != len(chosen):
        raise PatchError("Duplicate finding ID in apply batch")
    unknown = sorted(set(chosen) - prop_map.keys())
    if unknown:
        raise PatchError(f"Unknown proposal ID(s): {', '.join(unknown)}")
    if not chosen:
        return mei_text, []

    doc_path = Path(document_path).resolve() if document_path is not None else _VIRTUAL_DOC
    try:
        before_root = etree.fromstring(mei_text.encode("utf-8"))
    except etree.XMLSyntaxError as exc:
        raise PatchError(f"Baseline MEI is not well-formed XML: {exc}") from exc
    before_broken = broken_local_refs(before_root, document_path=doc_path)

    lines = mei_text.splitlines(keepends=True)
    needed = {sel for fid in chosen for sel in prop_map[fid].measures}
    ranges, _ordinals, shared_lines = _resolve_measure_ranges(lines, needed)

    edits: list[_LineEdit] = []
    results: list[dict] = []
    for fid in chosen:
        planned, result = _plan_proposal(lines, ranges, prop_map[fid], shared_lines=shared_lines)
        edits.extend(planned)
        results.append(result)

    new_text = "".join(_splice(lines, sorted(edits, key=lambda e: e.start), 0, len(lines)))
    try:
        root = etree.fromstring(new_text.encode("utf-8"))
    except etree.XMLSyntaxError as exc:
        raise PatchError(f"Invalid XML after applying {', '.join(chosen)}: {exc}") from exc

    after_broken = broken_local_refs(root, document_path=doc_path)
    # Element-scoped multiset diff catches new targets, added duplicates, and moved broken pointers
    new_broken = sorted((after_broken - before_broken).elements())
    if new_broken:
        details = ", ".join(f"{owner} {attr}='#{tid}'" for owner, attr, tid in new_broken[:6])
        raise PatchError(f"Dangling local MEI reference(s) after apply: {details}")

    for result in results:
        for id_ in result["highlight_ids"]:
            if not root.xpath("id($id)", id=id_):
                raise PatchError(f"{result['fid']}: missing highlight xml:id {id_!r} in proposed MEI")
        for id_ in result["deleted_ids"]:
            if root.xpath("id($id)", id=id_):
                raise PatchError(f"{result['fid']}: deleted xml:id {id_!r} still exists in proposed MEI")
            if any(tid == id_ for _owner, _attr, tid in after_broken):
                raise PatchError(f"{result['fid']}: dangling reference '#{id_}' remains after deletion")

    return new_text, results


def partition_disjoint_proposals(
    proposals: ProposalRegistry | dict[str, Proposal],
    fids: Sequence[str] | None = None,
    *,
    mei_text: str | None = None,
    conflict_keys_by_fid: Mapping[str, Iterable[object]] | None = None,
    isolate_all: bool = False,
) -> list[list[str]]:
    """Partition finding IDs into greedy batches with guaranteed conflict isolation.

    Proposals containing any ``scope='document'`` edit are always placed in
    their own singleton batch so global edits (e.g. ``<scoreDef>``) cannot
    affect another finding's preview render.
    """
    prop_map = proposals.proposals if isinstance(proposals, ProposalRegistry) else proposals
    ordered = (
        list(proposals.order)
        if fids is None and isinstance(proposals, ProposalRegistry)
        else (list(prop_map) if fids is None else list(fids))
    )
    if isolate_all:
        return [[fid] for fid in ordered]

    ordinals: dict[str, int] = {}
    if mei_text is not None and ordered:
        lines = mei_text.splitlines(keepends=True)
        needed = {sel for fid in ordered for sel in prop_map[fid].measures}
        _, ordinals, _ = _resolve_measure_ranges(lines, needed)

    singleton_batches: list[list[str]] = []
    batches: list[tuple[list[str], set[object]]] = []
    for fid in ordered:
        prop = prop_map[fid]
        if any(e.scope == "document" for e in prop.edits):
            singleton_batches.append([fid])
            continue
        if conflict_keys_by_fid is not None and fid in conflict_keys_by_fid:
            keys: set[object] = set(conflict_keys_by_fid[fid])
        else:
            keys = {ordinals.get(sel, sel) for sel in prop.measures}
        for batch, occupied in batches:
            if keys.isdisjoint(occupied):
                batch.append(fid)
                occupied.update(keys)
                break
        else:
            batches.append(([fid], set(keys)))
    return [batch for batch, _ in batches] + singleton_batches
