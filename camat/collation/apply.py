"""Transactional, SHA-256-guarded application of adjudicated collation review marks."""
from __future__ import annotations

from collections import Counter
from contextlib import contextmanager
from datetime import date
import difflib
import os
from pathlib import Path
import re
import tempfile
from xml.sax.saxutils import escape as xml_escape

from lxml import etree

from .._review_marks import parse_review_marks
from .patches import (
    PatchError,
    ProposalRegistry,
    apply_proposals,
    broken_local_refs,
    load_proposals,
    proposal_digest,
    sha256_bytes,
    sha256_file,
)

_LAST_UPDATED_RE = re.compile(
    r'(<date\b[^>]*\btype="last-updated"[^>]*isodate=")([^"]+)("[^>]*>)([^<]*)(</date>)'
    r'|(<date\b[^>]*\bisodate=")([^"]+)("[^>]*\btype="last-updated"[^>]*>)([^<]*)(</date>)'
)

ALLOWED_RESOLVED_DECISIONS = {"apply", "keep_mei", "keep_no_change"}
MANUAL_FOLLOWUP_DECISIONS = {"other", "annotate"}


@contextmanager
def _exclusive_target_lock(target: Path):
    """Serialize transactional writes to ``target`` via a stable, never-unlinked lock file."""
    lock_key = sha256_bytes(str(target.resolve()).encode("utf-8"))[:20]
    lock_path = Path(tempfile.gettempdir()) / f"camat-apply-{lock_key}.lock"
    fh = lock_path.open("a+b")
    try:
        if os.name == "nt":
            import msvcrt

            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl

            fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        yield
    finally:
        try:
            if os.name == "nt":
                import msvcrt

                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        fh.close()


def parse_marks(source: str | Path) -> dict[str, dict[str, str]]:
    """Parse ``Copy summary`` output from ``camat-review-page`` v2."""
    try:
        return parse_review_marks(source, strict=True)
    except ValueError as exc:
        raise PatchError(str(exc)) from exc


_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)
_REVISION_DESC_RE = re.compile(r"<revisionDesc\b([^>]*?)(/?)>")


def _blank_xml_comments(text: str) -> str:
    """Replace XML comments with same-length spaces while preserving line & char offsets."""
    if "<!--" not in text:
        return text
    return _COMMENT_RE.sub(lambda m: re.sub(r"[^\r\n]", " ", m.group(0)), text)


def _prepend_revision_desc(mei_text: str, note: str, *, isodate: str, resp: str | None) -> str:
    resp_attr = f' resp="{xml_escape(resp)}"' if resp else ""
    clean = _blank_xml_comments(mei_text)
    matches = list(_REVISION_DESC_RE.finditer(clean))
    if len(matches) != 1:
        raise PatchError(f"Cannot prepend <revisionDesc> entry: found {len(matches)} live <revisionDesc> element(s)")
    m = matches[0]
    line_start = mei_text.rfind("\n", 0, m.start()) + 1
    line_end = mei_text.find("\n", m.end())
    if line_end == -1:
        line_end = len(mei_text)
    raw_line = mei_text[line_start : line_end + (1 if line_end < len(mei_text) else 0)]
    pad = raw_line[: len(raw_line) - len(raw_line.lstrip(" \t"))]
    eol = "\r\n" if raw_line.endswith("\r\n") else "\n"
    change_block = (
        f'{pad}   <change isodate="{xml_escape(isodate)}"{resp_attr}>{eol}'
        f"{pad}      <changeDesc>{eol}"
        f"{pad}         <p>{xml_escape(note)}</p>{eol}"
        f"{pad}      </changeDesc>{eol}"
        f"{pad}   </change>{eol}"
    )
    if m.group(2) == "/":
        # Expand self-closing <revisionDesc/> into an open/close container
        attrs = m.group(1).rstrip()
        expanded = f"<revisionDesc{attrs}>{eol}{change_block}{pad}</revisionDesc>"
        return mei_text[: m.start()] + expanded + mei_text[m.end() :]
    return mei_text[: m.end()] + eol + change_block.rstrip("\r\n") + mei_text[m.end() :]


def _update_last_updated(mei_text: str, isodate: str) -> str:
    clean = _blank_xml_comments(mei_text)
    matches = list(_LAST_UPDATED_RE.finditer(clean))
    if len(matches) != 1:
        raise PatchError(
            f'Could not find unique live <date type="last-updated" isodate="..."> to update (found {len(matches)})'
        )
    m = matches[0]
    if m.group(1) is not None:
        repl = f"{m.group(1)}{isodate}{m.group(3)}{isodate}{m.group(5)}"
    else:
        repl = f"{m.group(6)}{isodate}{m.group(8)}{isodate}{m.group(10)}"
    return mei_text[: m.start()] + repl + mei_text[m.end() :]


def apply_marks(
    mei_path: str | Path,
    proposals_path: str | Path | ProposalRegistry,
    marks_source: str | Path,
    *,
    dry_run: bool = False,
    allow_partial: bool = False,
    skip_other: bool = False,
    require_proposal_hash: bool = True,
    revision_note: str | None = None,
    resp: str | None = None,
    isodate: str | None = None,
    update_last_updated: bool = False,
    check_relaxng: bool = False,
    check_verovio: bool = False,
) -> dict:
    """Apply ``apply``-adjudicated proposals to ``mei_path`` with full transactional safety.

    Enforces:
    - baseline MEI SHA-256 match (checked on entry AND re-verified under an
      exclusive lock immediately before atomic replacement),
    - complete adjudication coverage (every proposal in ``proposals.json`` must
      have a resolved decision unless ``allow_partial=True``),
    - manual follow-up gating (``other`` and ``annotate`` fail unless
      ``skip_other=True``),
    - proposal content hash binding (``[sha:...]`` in marks must match the
      exact proposal payload in ``proposals.json``; pass
      ``require_proposal_hash=True`` to refuse unhashed ``apply`` rows),
    - XML well-formedness, unique IDs, MEI reference integrity, and optional
      RelaxNG / Verovio gates.
    """
    mei_file = Path(mei_path).resolve()
    registry = (
        proposals_path
        if isinstance(proposals_path, ProposalRegistry)
        else load_proposals(proposals_path)
    )
    marks = parse_marks(marks_source)
    if not marks and registry.order:
        raise PatchError("No review marks found")

    missing_ids = [fid for fid in registry.order if fid not in marks]
    unanswered = [fid for fid, rec in marks.items() if rec["decision"] == "(no answer)"]
    all_unresolved = list(dict.fromkeys([*unanswered, *missing_ids]))
    if all_unresolved and not allow_partial:
        raise PatchError(f"Unanswered or missing review marks remain: {', '.join(all_unresolved)}")

    manual_ids = [fid for fid, rec in marks.items() if rec["decision"] in MANUAL_FOLLOWUP_DECISIONS]
    if manual_ids and not skip_other:
        raise PatchError(
            "Findings marked 'other' or 'annotate' require manual resolution before apply: "
            + ", ".join(manual_ids)
        )

    valid_decisions = ALLOWED_RESOLVED_DECISIONS | MANUAL_FOLLOWUP_DECISIONS | {"(no answer)"}
    unknown_decisions = [
        f"{fid}={rec['decision']}"
        for fid, rec in marks.items()
        if rec["decision"] not in valid_decisions
    ]
    if unknown_decisions:
        raise PatchError(f"Unknown review decision(s): {', '.join(unknown_decisions)}")

    unknown_apply = sorted(
        fid for fid, rec in marks.items()
        if rec["decision"] == "apply" and fid not in registry.proposals
    )
    if unknown_apply:
        raise PatchError(
            f"Findings marked 'apply' have no proposal in proposals.json: {', '.join(unknown_apply)}"
        )

    apply_ids = [fid for fid in registry.order if marks.get(fid, {}).get("decision") == "apply"]
    for fid in apply_ids:
        rec = marks[fid]
        expected_hash = proposal_digest(registry.proposals[fid])
        if rec["sha"]:
            if not expected_hash.startswith(rec["sha"]) and not rec["sha"].startswith(expected_hash):
                raise PatchError(
                    f"Proposal content hash mismatch for {fid}: marks approved sha={rec['sha']} "
                    f"but proposals.json has sha={expected_hash}"
                )
        elif require_proposal_hash:
            raise PatchError(
                f"Finding {fid} is missing a [sha:...] proposal hash binding in marks"
            )

    def _run_apply() -> dict:
        raw_bytes = mei_file.read_bytes()
        old_sha = sha256_bytes(raw_bytes)
        if registry.baseline_sha256 != old_sha:
            raise PatchError(
                f"Baseline MEI SHA-256 mismatch: {mei_file.name} has {old_sha}, "
                f"proposals expect {registry.baseline_sha256}"
            )
        text = raw_bytes.decode("utf-8")
        before_root = etree.fromstring(raw_bytes)
        before_broken = broken_local_refs(before_root, document_path=mei_file)
        new_text, results = apply_proposals(text, registry, apply_ids, document_path=mei_file)

        stamp = isodate or date.today().isoformat()
        if update_last_updated and apply_ids:
            new_text = _update_last_updated(new_text, stamp)
        if revision_note and apply_ids:
            new_text = _prepend_revision_desc(new_text, revision_note, isodate=stamp, resp=resp)

        try:
            final_root = etree.fromstring(new_text.encode("utf-8"))
        except etree.XMLSyntaxError as exc:
            raise PatchError(f"Post-apply XML validation failed: {exc}") from exc

        final_broken = broken_local_refs(final_root, document_path=mei_file)
        added_broken = sorted((final_broken - before_broken).elements())
        if added_broken:
            details = ", ".join(f"{owner} {attr}='#{tid}'" for owner, attr, tid in added_broken[:6])
            raise PatchError(f"Dangling local MEI reference(s) after revision metadata: {details}")

        if check_verovio:
            import verovio

            verovio.enableLog(verovio.LOG_ERROR)
            tk = verovio.toolkit()
            if not tk.loadData(new_text):
                raise PatchError("Verovio failed to load post-apply MEI")

        if check_relaxng:
            from ..mei_consistency_workflow import run_relaxng_validation

            with tempfile.TemporaryDirectory(prefix="camat-collate-rng-") as td:
                probe = Path(td) / mei_file.name
                probe.write_text(new_text, encoding="utf-8")
                rng_res = run_relaxng_validation([probe], root=Path(td))
                if rng_res.rows:
                    first = rng_res.rows[0]
                    raise PatchError(
                        f"MEI-CMN 5.1 RelaxNG validation failed ({len(rng_res.rows)} error(s)): {first}"
                    )

        new_sha = sha256_bytes(new_text.encode("utf-8"))
        diff_lines = list(
            difflib.unified_diff(
                text.splitlines(),
                new_text.splitlines(),
                fromfile=f"before/{mei_file.name}",
                tofile=f"after/{mei_file.name}",
                n=1,
                lineterm="",
            )
        )
        touched = sorted({m for r in results for m in r["touched_measures"]})
        counts = dict(Counter(rec["decision"] for rec in marks.values()))

        if not dry_run and new_text != text:
            tmp_path: Path | None = None
            try:
                with tempfile.NamedTemporaryFile(
                    mode="wb",
                    dir=mei_file.parent,
                    prefix=f".{mei_file.name}.",
                    suffix=".tmp",
                    delete=False,
                ) as tmp:
                    tmp_path = Path(tmp.name)
                    tmp.write(new_text.encode("utf-8"))
                    tmp.flush()
                    os.fsync(tmp.fileno())
                # Final pre-replace SHA verification under the exclusive lock
                current_sha = sha256_file(mei_file)
                if current_sha != old_sha:
                    raise PatchError(
                        f"Concurrent modification detected on {mei_file.name} before replace "
                        f"(expected {old_sha}, found {current_sha})"
                    )
                os.replace(tmp_path, mei_file)
                tmp_path = None
            finally:
                if tmp_path is not None:
                    try:
                        tmp_path.unlink()
                    except OSError:
                        pass

        return {
            "mei": str(mei_file),
            "dry_run": dry_run,
            "applied_ids": apply_ids,
            "applied_count": len(apply_ids),
            "touched_measures": touched,
            "decision_counts": counts,
            "old_sha256": old_sha,
            "new_sha256": new_sha,
            "diff": "\n".join(diff_lines),
            "changed": new_text != text,
        }

    if dry_run:
        return _run_apply()
    with _exclusive_target_lock(mei_file):
        return _run_apply()
