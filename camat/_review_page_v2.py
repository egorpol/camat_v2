"""Version 2 pre-apply 3-pane collation review page builder (Facsimile -> Current MEI -> Proposed MEI)."""
from __future__ import annotations

import collections
import html
from importlib.resources import files
import json
import os
from pathlib import Path
import re
import shutil
from string import Template
import tempfile
from urllib.parse import quote, urlsplit

from . import __version__
from ._review_marks import parse_review_marks

V2_TEMPLATE_FILES = ("collation.html", "collation.css", "collation.js")

V2_LABELS = {
    "source": "Facsimile",
    "current": "Current MEI",
    "proposed": "Proposed MEI",
}

DEFAULT_CATEGORIES = {
    "pitch": "Pitch / Chord",
    "accidental": "Accidental",
    "rhythm": "Rhythm / Dots",
    "rest": "Rest / Space",
    "figured_bass": "Figured bass",
    "ornament": "Ornament / Grace",
    "slur_tie": "Slur / Tie",
    "articulation": "Articulation",
    "dynamic_text": "Dynamic / Text",
    "clef_barline": "Clef / Barline",
    "voicing_beam": "Voicing / Beam",
    "print_note": "Print note",
    "other": "Other",
}

DEFAULT_ENCODING_CHOICES = [
    {"value": "apply", "label": "apply proposed fix"},
    {"value": "keep_mei", "label": "keep MEI (no change)"},
    {"value": "other", "label": "other / revise (see note)"},
]

DEFAULT_PRINT_NOTE_CHOICES = [
    {"value": "keep_no_change", "label": "keep MEI as-is (acknowledge print note)"},
    {"value": "annotate", "label": "keep MEI + add editorial annot (manual follow-up)"},
    {"value": "other", "label": "other (see note)"},
]

_V2_KEYS = {
    "$schema", "version", "title", "subtitle", "description", "summary_header",
    "storage_key", "labels", "categories", "conventions", "stats", "rechecks",
    "rejected", "prefilled", "marks_file", "systems", "findings",
}
_V2_LABEL_KEYS = {"source", "current", "proposed"}
_V2_FINDING_KEYS = {
    "id", "label", "measure", "measure_end", "staff", "category", "severity",
    "confidence", "verdict", "print_note", "source_reading", "current_reading",
    "proposed_fix", "verifier_note", "xml_ids", "source", "current", "proposed",
    "xml_diff", "proposal_hash", "visual_expected", "deleted_ids", "highlight_ids",
    "choices", "extras",
}
_V2_IMAGE_KEYS = {"src", "caption", "full_src", "width", "height"}
_V2_CHOICE_KEYS = {"value", "label"}
_V2_CONV_KEYS = {"code", "text"}
_V2_STAT_KEYS = {"value", "label"}
_V2_RECHECK_KEYS = {"label", "reason", "evidence"}
_V2_REJECTED_KEYS = {"id", "location", "staff", "category", "claim", "reason"}
_V2_SYSTEM_KEYS = {"id", "label", "source_image", "current_image", "findings", "audited"}

_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*\Z")
_STORAGE_KEY_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,63}\Z")
_CHOICE_VAL_RE = re.compile(r"[a-z0-9][a-z0-9_-]*\Z")
_PROPOSAL_HASH_RE = re.compile(r"[0-9a-f]{8,64}\Z")
_ALLOWED_IMAGE_EXTS = frozenset({".png", ".jpg", ".jpeg", ".webp", ".gif"})
_SEVERITIES = ("high", "medium", "low")


def _esc(value: object) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def _unknown(obj: dict, allowed: set[str], where: str, problems: list[str]) -> None:
    for key in sorted(set(obj) - allowed):
        problems.append(f"{where}{key}: unknown key (expected one of {', '.join(sorted(allowed))})")


def _opt_str(obj: dict, key: str, problems: list[str], *, where: str = "", default: str = "") -> str:
    val = obj.get(key, default)
    if not isinstance(val, str):
        problems.append(f"{where}{key}: expected text, got {type(val).__name__}")
        return default
    return val


def _is_url(value: str) -> bool:
    return urlsplit(value).scheme in ("http", "https")


def _check_asset(
    raw: object,
    base: Path,
    where: str,
    problems: list[str],
    *,
    required: bool = True,
) -> dict | None:
    if raw is None:
        if required:
            problems.append(f"{where}: expected an image object with 'src'")
        return None
    if not isinstance(raw, dict):
        problems.append(f"{where}: expected an object, got {type(raw).__name__}")
        return None
    _unknown(raw, _V2_IMAGE_KEYS, f"{where}.", problems)
    src = raw.get("src")
    if not isinstance(src, str) or not src:
        problems.append(f"{where}.src: expected a non-empty file path or http(s) URL")
        return None
    caption = _opt_str(raw, "caption", problems, where=f"{where}.")
    out: dict = {"caption": caption}
    if _is_url(src):
        out["url"] = src
    else:
        p = (base / src).resolve()
        if not p.is_file():
            problems.append(f"{where}.src: {p} does not exist")
        elif p.suffix.lower() not in _ALLOWED_IMAGE_EXTS:
            problems.append(
                f"{where}.src: {p.name} has unsupported/active extension {p.suffix!r} "
                f"(allowed raster images: {', '.join(sorted(_ALLOWED_IMAGE_EXTS))})"
            )
        else:
            out["path"] = p

    full_src = raw.get("full_src")
    if full_src is not None:
        if not isinstance(full_src, str) or not full_src:
            problems.append(f"{where}.full_src: expected a non-empty path or URL")
        elif _is_url(full_src):
            out["full_url"] = full_src
        else:
            fp = (base / full_src).resolve()
            if not fp.is_file():
                problems.append(f"{where}.full_src: {fp} does not exist")
            elif fp.suffix.lower() not in _ALLOWED_IMAGE_EXTS:
                problems.append(
                    f"{where}.full_src: {fp.name} has unsupported/active extension {fp.suffix!r} "
                    f"(allowed raster images: {', '.join(sorted(_ALLOWED_IMAGE_EXTS))})"
                )
            else:
                out["full_path"] = fp

    for dim in ("width", "height"):
        if dim in raw:
            v = raw[dim]
            if isinstance(v, bool) or not isinstance(v, int) or v < 1:
                problems.append(f"{where}.{dim}: expected positive integer, got {v!r}")
            else:
                out[dim] = v
    return out


def _load_prefilled_marks_file(
    path: Path,
    proposal_hashes_by_id: dict[str, str],
) -> dict[str, str]:
    """Import prior marks without carrying forward ``apply`` onto changed/unbound proposals."""
    parsed = parse_review_marks(path, strict=False)
    picks: dict[str, str] = {}
    for fid, rec in parsed.items():
        if fid not in proposal_hashes_by_id:
            continue
        decision = rec["decision"]
        if decision == "(no answer)":
            continue
        expected_hash = proposal_hashes_by_id[fid]
        if decision == "apply":
            imported_sha = rec.get("sha", "")
            if not expected_hash or not imported_sha or (
                not expected_hash.startswith(imported_sha)
                and not imported_sha.startswith(expected_hash)
            ):
                # Never carry forward an approval without a matching proposal hash
                continue
        picks[fid] = decision
    return picks


def _v2_template(name: str) -> str:
    return (files("camat") / "review_page_template" / name).read_text(encoding="utf-8")


def _check_v2_spec(spec: dict, base: Path, problems: list[str]) -> dict:
    _unknown(spec, _V2_KEYS, "", problems)
    version = spec.get("version", 2)
    if isinstance(version, bool) or version != 2:
        problems.append(f"version: expected 2 for collation review spec, got {version!r}")
    if not isinstance(spec.get("$schema", ""), str):
        problems.append("$schema: expected string")
    if not isinstance(spec.get("title"), str) or not spec["title"].strip():
        problems.append("title: expected non-empty text")
    subtitle = _opt_str(spec, "subtitle", problems)
    description = _opt_str(spec, "description", problems)
    summary_header = _opt_str(spec, "summary_header", problems)

    storage_key = spec.get("storage_key")
    if not isinstance(storage_key, str) or not _STORAGE_KEY_RE.match(storage_key):
        problems.append(
            f"storage_key: expected lower-case letters, digits and '-', got {storage_key!r}"
        )

    labels = dict(V2_LABELS)
    raw_labels = spec.get("labels", {})
    if not isinstance(raw_labels, dict):
        problems.append("labels: expected an object")
    else:
        _unknown(raw_labels, _V2_LABEL_KEYS, "labels.", problems)
        for k in _V2_LABEL_KEYS & set(raw_labels):
            labels[k] = _opt_str(raw_labels, k, problems, where="labels.", default=labels[k])

    categories = dict(DEFAULT_CATEGORIES)
    raw_cats = spec.get("categories", {})
    if not isinstance(raw_cats, dict):
        problems.append("categories: expected an object of category -> label")
    else:
        for k, v in raw_cats.items():
            if not isinstance(v, str):
                problems.append(f"categories.{k}: expected text")
            else:
                categories[k] = v

    conventions: list[dict] = []
    raw_conv = spec.get("conventions", [])
    if not isinstance(raw_conv, list):
        problems.append("conventions: expected a list")
    else:
        for i, item in enumerate(raw_conv):
            w = f"conventions[{i}]"
            if not isinstance(item, dict):
                problems.append(f"{w}: expected an object")
                continue
            _unknown(item, _V2_CONV_KEYS, f"{w}.", problems)
            code = _opt_str(item, "code", problems, where=f"{w}.")
            text = _opt_str(item, "text", problems, where=f"{w}.")
            if not code:
                problems.append(f"{w}.code: expected non-empty text")
            if not text:
                problems.append(f"{w}.text: expected non-empty text")
            conventions.append({"code": code, "text": text})

    stats: list[dict] = []
    raw_stats = spec.get("stats", [])
    if not isinstance(raw_stats, list):
        problems.append("stats: expected a list")
    else:
        for i, item in enumerate(raw_stats):
            w = f"stats[{i}]"
            if not isinstance(item, dict):
                problems.append(f"{w}: expected an object")
                continue
            _unknown(item, _V2_STAT_KEYS, f"{w}.", problems)
            val = _opt_str(item, "value", problems, where=f"{w}.")
            lbl = _opt_str(item, "label", problems, where=f"{w}.")
            if not val:
                problems.append(f"{w}.value: expected non-empty text")
            if not lbl:
                problems.append(f"{w}.label: expected non-empty text")
            stats.append({"value": val, "label": lbl})

    rechecks: list[dict] = []
    raw_rechecks = spec.get("rechecks", [])
    if not isinstance(raw_rechecks, list):
        problems.append("rechecks: expected a list")
    else:
        for i, item in enumerate(raw_rechecks):
            w = f"rechecks[{i}]"
            if not isinstance(item, dict):
                problems.append(f"{w}: expected an object")
                continue
            _unknown(item, _V2_RECHECK_KEYS, f"{w}.", problems)
            lbl = _opt_str(item, "label", problems, where=f"{w}.")
            reason = _opt_str(item, "reason", problems, where=f"{w}.")
            if not lbl:
                problems.append(f"{w}.label: expected non-empty text")
            if not reason:
                problems.append(f"{w}.reason: expected non-empty text")
            rec: dict = {"label": lbl, "reason": reason}
            ev = item.get("evidence")
            if ev is not None:
                if not isinstance(ev, str) or not ev:
                    problems.append(f"{w}.evidence: expected non-empty path or URL")
                elif _is_url(ev):
                    rec["evidence_url"] = ev
                else:
                    ep = (base / ev).resolve()
                    if not ep.is_file():
                        problems.append(f"{w}.evidence: {ep} does not exist")
                    elif ep.suffix.lower() not in _ALLOWED_IMAGE_EXTS:
                        problems.append(
                            f"{w}.evidence: {ep.name} has unsupported/active extension {ep.suffix!r} "
                            f"(allowed raster images: {', '.join(sorted(_ALLOWED_IMAGE_EXTS))})"
                        )
                    else:
                        rec["evidence_path"] = ep
            rechecks.append(rec)

    rejected: list[dict] = []
    raw_rej = spec.get("rejected", [])
    if not isinstance(raw_rej, list):
        problems.append("rejected: expected a list")
    else:
        for i, item in enumerate(raw_rej):
            w = f"rejected[{i}]"
            if not isinstance(item, dict):
                problems.append(f"{w}: expected an object")
                continue
            _unknown(item, _V2_REJECTED_KEYS, f"{w}.", problems)
            rid = _opt_str(item, "id", problems, where=f"{w}.")
            loc = _opt_str(item, "location", problems, where=f"{w}.")
            reason = _opt_str(item, "reason", problems, where=f"{w}.")
            if not rid:
                problems.append(f"{w}.id: expected non-empty text")
            rejected.append({
                "id": rid,
                "location": loc,
                "staff": _opt_str(item, "staff", problems, where=f"{w}."),
                "category": _opt_str(item, "category", problems, where=f"{w}."),
                "claim": _opt_str(item, "claim", problems, where=f"{w}."),
                "reason": reason,
            })

    raw_findings = spec.get("findings")
    findings: list[dict] = []
    seen_ids: set[str] = set()
    if not isinstance(raw_findings, list):
        problems.append("findings: expected a list")
    else:
        for i, item in enumerate(raw_findings):
            w = f"findings[{i}]"
            if not isinstance(item, dict):
                problems.append(f"{w}: expected an object")
                continue
            _unknown(item, _V2_FINDING_KEYS, f"{w}.", problems)
            fid = item.get("id")
            if not isinstance(fid, str) or not _ID_RE.match(fid):
                problems.append(f"{w}.id: expected letters, digits, '_', '.' or '-', got {fid!r}")
            elif fid in seen_ids:
                problems.append(f"{w}.id: {fid!r} is used twice")
            if isinstance(fid, str):
                seen_ids.add(fid)

            label = item.get("label")
            if not isinstance(label, str) or not label.strip():
                problems.append(f"{w}.label: expected non-empty text")
                label = str(fid or "")

            measure = item.get("measure")
            if measure is not None and (isinstance(measure, bool) or not isinstance(measure, (int, str))):
                problems.append(f"{w}.measure: expected integer or text")
            measure_end = item.get("measure_end")
            if measure_end is not None and (isinstance(measure_end, bool) or not isinstance(measure_end, (int, str))):
                problems.append(f"{w}.measure_end: expected integer, text, or null")

            category = _opt_str(item, "category", problems, where=f"{w}.", default="other") or "other"
            severity = item.get("severity", "medium")
            if severity not in _SEVERITIES:
                problems.append(f"{w}.severity: expected one of {', '.join(_SEVERITIES)}, got {severity!r}")

            print_note = item.get("print_note", category == "print_note")
            if not isinstance(print_note, bool):
                problems.append(f"{w}.print_note: expected boolean")
                print_note = False

            visual_expected = item.get("visual_expected", True)
            if not isinstance(visual_expected, bool):
                problems.append(f"{w}.visual_expected: expected boolean")
                visual_expected = True

            for list_key in ("xml_ids", "deleted_ids", "highlight_ids"):
                raw_l = item.get(list_key, [])
                if not isinstance(raw_l, list) or not all(isinstance(x, str) for x in raw_l):
                    problems.append(f"{w}.{list_key}: expected list of strings")

            source_asset = _check_asset(item.get("source"), base, f"{w}.source", problems, required=True)
            current_asset = _check_asset(item.get("current"), base, f"{w}.current", problems, required=True)
            proposed_asset = _check_asset(item.get("proposed"), base, f"{w}.proposed", problems, required=False)

            extras: list[dict] = []
            raw_extras = item.get("extras", [])
            if not isinstance(raw_extras, list):
                problems.append(f"{w}.extras: expected list")
            else:
                for eidx, ex in enumerate(raw_extras):
                    checked_ex = _check_asset(ex, base, f"{w}.extras[{eidx}]", problems, required=True)
                    if checked_ex is not None:
                        extras.append(checked_ex)

            choices = DEFAULT_PRINT_NOTE_CHOICES if print_note else DEFAULT_ENCODING_CHOICES
            if "choices" in item:
                raw_ch = item["choices"]
                if not isinstance(raw_ch, list) or len(raw_ch) < 2:
                    problems.append(f"{w}.choices: expected list of at least 2 options")
                else:
                    parsed_ch: list[dict] = []
                    for cidx, ch in enumerate(raw_ch):
                        cw = f"{w}.choices[{cidx}]"
                        if not isinstance(ch, dict):
                            problems.append(f"{cw}: expected object")
                            continue
                        _unknown(ch, _V2_CHOICE_KEYS, f"{cw}.", problems)
                        cv = ch.get("value")
                        cl = ch.get("label")
                        if not isinstance(cv, str) or not _CHOICE_VAL_RE.match(cv):
                            problems.append(f"{cw}.value: expected lower-case token, got {cv!r}")
                        if not isinstance(cl, str) or not cl.strip():
                            problems.append(f"{cw}.label: expected non-empty text")
                        parsed_ch.append({"value": str(cv or ""), "label": str(cl or "")})
                    choices = parsed_ch

            prop_hash = item.get("proposal_hash", "")
            if prop_hash is not None and prop_hash != "":
                if not isinstance(prop_hash, str) or not _PROPOSAL_HASH_RE.match(prop_hash):
                    problems.append(f"{w}.proposal_hash: expected 8-64 lower-case hex chars, got {prop_hash!r}")
                    prop_hash = ""
            else:
                prop_hash = ""

            findings.append({
                "id": str(fid or ""),
                "label": label,
                "measure": "" if measure is None else str(measure),
                "measure_end": None if measure_end is None else str(measure_end),
                "staff": _opt_str(item, "staff", problems, where=f"{w}."),
                "category": category,
                "severity": severity if severity in _SEVERITIES else "medium",
                "confidence": _opt_str(item, "confidence", problems, where=f"{w}."),
                "verdict": _opt_str(item, "verdict", problems, where=f"{w}."),
                "print_note": print_note,
                "source_reading": _opt_str(item, "source_reading", problems, where=f"{w}."),
                "current_reading": _opt_str(item, "current_reading", problems, where=f"{w}."),
                "proposed_fix": _opt_str(item, "proposed_fix", problems, where=f"{w}."),
                "verifier_note": _opt_str(item, "verifier_note", problems, where=f"{w}."),
                "xml_ids": list(item.get("xml_ids", [])) if isinstance(item.get("xml_ids", []), list) else [],
                "source": source_asset,
                "current": current_asset,
                "proposed": proposed_asset,
                "xml_diff": _opt_str(item, "xml_diff", problems, where=f"{w}."),
                "proposal_hash": prop_hash,
                "visual_expected": visual_expected,
                "deleted_ids": list(item.get("deleted_ids", [])) if isinstance(item.get("deleted_ids", []), list) else [],
                "highlight_ids": list(item.get("highlight_ids", [])) if isinstance(item.get("highlight_ids", []), list) else [],
                "choices": choices,
                "extras": extras,
            })

    proposal_hashes_by_id = {f["id"]: f["proposal_hash"] for f in findings}
    prefilled: dict[str, str] = {}
    marks_file = spec.get("marks_file")
    if marks_file is not None:
        if not isinstance(marks_file, str) or not marks_file:
            problems.append("marks_file: expected non-empty path")
        else:
            mp = (base / marks_file).resolve()
            if not mp.is_file():
                problems.append(f"marks_file: {mp} does not exist")
            else:
                prefilled.update(_load_prefilled_marks_file(mp, proposal_hashes_by_id))

    raw_prefilled = spec.get("prefilled", {})
    if not isinstance(raw_prefilled, dict):
        problems.append("prefilled: expected an object mapping finding id -> decision")
    else:
        for k, v in raw_prefilled.items():
            if not isinstance(v, str):
                problems.append(f"prefilled.{k}: expected string")
            elif k in seen_ids:
                prefilled[k] = v

    systems: list[dict] = []
    raw_systems = spec.get("systems", [])
    if not isinstance(raw_systems, list):
        problems.append("systems: expected a list")
    else:
        for i, item in enumerate(raw_systems):
            w = f"systems[{i}]"
            if not isinstance(item, dict):
                problems.append(f"{w}: expected an object")
                continue
            _unknown(item, _V2_SYSTEM_KEYS, f"{w}.", problems)
            sid = item.get("id")
            if not isinstance(sid, str) or not _ID_RE.match(sid):
                problems.append(f"{w}.id: expected valid id, got {sid!r}")
            lbl = _opt_str(item, "label", problems, where=f"{w}.")
            if not lbl:
                problems.append(f"{w}.label: expected non-empty text")
            s_img = _check_asset({"src": item.get("source_image")}, base, f"{w}.source_image", problems, required=True)
            c_img = _check_asset({"src": item.get("current_image")}, base, f"{w}.current_image", problems, required=True)
            fs = item.get("findings", [])
            if not isinstance(fs, list) or not all(isinstance(x, str) for x in fs):
                problems.append(f"{w}.findings: expected list of strings")
                fs = []
            audited = item.get("audited", True)
            if not isinstance(audited, bool):
                problems.append(f"{w}.audited: expected boolean")
                audited = True
            systems.append({
                "id": str(sid or f"sys-{i + 1}"),
                "label": lbl,
                "source_image": s_img,
                "current_image": c_img,
                "findings": list(fs),
                "audited": audited,
            })

    return {
        "title": spec.get("title", ""),
        "subtitle": subtitle,
        "description": description,
        "summary_header": summary_header or f"{spec.get('title', 'Collation review')}:",
        "storage_key": storage_key or "",
        "labels": labels,
        "categories": categories,
        "conventions": conventions,
        "stats": stats,
        "rechecks": rechecks,
        "rejected": rejected,
        "prefilled": prefilled,
        "systems": systems,
        "findings": findings,
    }


def _diff_html(xml_diff: str, visual_expected: bool) -> str:
    if not xml_diff:
        return ""
    lines = []
    for line in xml_diff.splitlines():
        cls = {"-": "removed", "+": "added"}.get(line[:1], "context")
        lines.append(f'<span class="{cls}">{_esc(line)}</span>')
    default_open = " open data-default-open" if not visual_expected else ""
    diff_body = "\n".join(lines)
    return (
        f'<details class="xmldiff"{default_open}><summary>XML diff</summary>'
        f'<pre aria-label="Exact XML diff">{diff_body}</pre></details>'
    )


def _dim_attrs(asset: dict | None) -> str:
    if not asset or not asset.get("width") or not asset.get("height"):
        return ""
    return f' width="{int(asset["width"])}" height="{int(asset["height"])}"'


def _build_all_systems_html(title: str, systems: list[dict], labels: dict, staged_src) -> str:
    blocks = []
    for s in systems:
        s_url = staged_src(s["source_image"], f"systems/{s['id']}-source")
        c_url = staged_src(s["current_image"], f"systems/{s['id']}-current")
        fs = s["findings"]
        if fs:
            tag = f'<span class="tag found">{len(fs)} finding(s): {_esc(", ".join(fs))}</span>'
        elif s.get("audited", True):
            tag = '<span class="tag clean">All clean</span>'
        else:
            tag = '<span class="tag pending">Not yet audited</span>'
        blocks.append(
            f'<section class="sys" id="{_esc(s["id"])}">'
            f'<h2>{_esc(s["label"])} {tag}</h2>'
            f'<figure><img src="{_esc(s_url)}" loading="lazy" alt="{_esc(labels["source"])} {_esc(s["label"])}">'
            f'<figcaption>{_esc(labels["source"])}</figcaption></figure>'
            f'<figure><img src="{_esc(c_url)}" loading="lazy" alt="{_esc(labels["current"])} {_esc(s["label"])}">'
            f'<figcaption>{_esc(labels["current"])}</figcaption></figure>'
            f"</section>"
        )
    return (
        "<!doctype html>\n<html lang=\"en\">\n<head>\n<meta charset=\"utf-8\">\n"
        f"<title>{_esc(title)} — All Systems</title>\n"
        "<style>"
        "body{margin:0;background:#fafaf7;color:#1d1d1b;font:15px/1.45 system-ui,sans-serif}"
        "main{max-width:1400px;margin:0 auto;padding:16px}h1{font-size:1.3rem}"
        ".sys{background:#fff;border:1px solid #ddd;border-radius:8px;padding:12px;margin:0 0 18px}"
        ".sys h2{font-size:1rem;margin:0 0 8px}"
        ".tag{font-size:.82rem;padding:2px 8px;border-radius:999px;margin-left:8px;font-weight:600}"
        ".tag.clean{background:#e6f4ea;color:#137333}.tag.found{background:#fce8e6;color:#b3261e}.tag.pending{background:#eef1f5;color:#555}"
        "figure{margin:0 0 8px}figure img{width:100%;height:auto;border:1px solid #ddd;background:#fff;cursor:zoom-in;display:block}"
        "figcaption{font-size:.82rem;color:#666}"
        "dialog{max-width:96vw;max-height:94vh;padding:0;border:0;background:#fff}"
        "dialog img{max-width:96vw;max-height:94vh;display:block}"
        "</style>\n</head>\n<body>\n<main>\n"
        f"<h1>{_esc(title)} — All Systems ({len(systems)})</h1>\n"
        '<p><a href="index.html">&larr; Back to findings review</a></p>\n'
        + "\n".join(blocks)
        + '\n</main>\n<dialog id="dlg"><img alt=""></dialog>\n'
        '<script>const dlg=document.getElementById("dlg");'
        'document.querySelectorAll("figure img").forEach(im=>im.addEventListener("click",()=>{'
        'dlg.querySelector("img").src=im.src;dlg.showModal();}));'
        'dlg.addEventListener("click",()=>dlg.close());</script>\n</body>\n</html>\n'
    )


def build_v2_review_page(data: dict, base: Path, out: Path, error_cls) -> dict:
    """Validate a v2 3-pane collation spec and write the self-contained HTML folder into ``out``."""
    problems: list[str] = []
    if out.exists():
        problems.append(f"OUT {out} exists; each review goes into a new folder")
    checked = _check_v2_spec(data, base, problems)
    if problems:
        raise error_cls(problems)

    files_plan: dict[str, bytes | Path] = {}
    copied_by_source: dict[Path, str] = {}

    def stage_path(src_path: Path, stem: str) -> str:
        if src_path in copied_by_source:
            return copied_by_source[src_path]
        rel = f"{stem}{src_path.suffix.lower() or '.bin'}"
        files_plan[rel] = src_path
        copied_by_source[src_path] = rel
        return rel

    def asset_src(asset: dict, stem: str) -> str:
        if "url" in asset:
            return asset["url"]
        return quote(stage_path(asset["path"], stem))

    def full_link(asset: dict, stem: str) -> str:
        if "full_url" in asset:
            return f' — <a href="{_esc(asset["full_url"])}" target="_blank">full bar</a>'
        if "full_path" in asset:
            rel = quote(stage_path(asset["full_path"], stem))
            return f' — <a href="{_esc(rel)}" target="_blank">full bar</a>'
        return ""

    labels = checked["labels"]
    categories = checked["categories"]
    findings = checked["findings"]
    encoding_findings = [f for f in findings if not f["print_note"]]
    print_notes = [f for f in findings if f["print_note"]]

    cat_counts = collections.Counter(f["category"] for f in findings)
    sev_counts = collections.Counter(f["severity"] for f in encoding_findings)

    filter_btns = [
        f'<button type="button" class="fbtn active" data-filter="all" aria-pressed="true">All ({len(findings)})</button>',
        f'<button type="button" class="fbtn" data-filter="encoding">Encoding fixes ({len(encoding_findings)})</button>',
    ]
    if print_notes:
        filter_btns.append(f'<button type="button" class="fbtn" data-filter="cat:print_note">Print notes ({len(print_notes)})</button>')
    for sev in _SEVERITIES:
        if sev_counts[sev]:
            filter_btns.append(f'<button type="button" class="fbtn" data-filter="sev:{sev}">{sev.title()} ({sev_counts[sev]})</button>')
    for cat in sorted(cat_counts, key=lambda c: (list(categories).index(c) if c in categories else 999, c)):
        if cat != "print_note" and cat_counts[cat]:
            filter_btns.append(
                f'<button type="button" class="fbtn" data-filter="cat:{_esc(cat)}">'
                f'{_esc(categories.get(cat, cat))} ({cat_counts[cat]})</button>'
            )
    filter_btns.append(f'<button type="button" class="fbtn" data-filter="unanswered">Unanswered ({len(findings)})</button>')

    # Collect unique batch decision choices in order
    batch_choices: list[tuple[str, str]] = []
    seen_batch: set[str] = set()
    for f in findings:
        for ch in f["choices"]:
            if ch["value"] != "other" and ch["value"] not in seen_batch:
                seen_batch.add(ch["value"])
                batch_choices.append((ch["value"], ch["label"]))
    batch_options = "".join(
        f'<option value="{_esc(v)}">{_esc(lbl)}</option>' for v, lbl in batch_choices
    )

    cards_html: list[str] = []
    crop_count = 0
    for f in findings:
        fid = f["id"]
        is_pn = f["print_note"]
        cat = f["category"]
        sev = f["severity"]
        src_url = asset_src(f["source"], f"crops/{fid}_source")
        cur_url = asset_src(f["current"], f"crops/{fid}_current")
        crop_count += 2

        src_cap = f["source"]["caption"] or labels["source"]
        cur_cap = f["current"]["caption"] or labels["current"]
        src_full = full_link(f["source"], f"crops/{fid}_source_full")
        cur_full = full_link(f["current"], f"crops/{fid}_current_full")

        proposed_html = ""
        if not is_pn:
            badges = []
            if not f["visual_expected"]:
                badges.append('<span class="badge">XML metadata only</span>')
            if f["deleted_ids"]:
                badges.append(
                    f'<span class="badge">{"Deletion only" if not f["highlight_ids"] else "Includes deletion"}</span>'
                )
            prop = f["proposed"]
            if prop is not None:
                prop_url = asset_src(prop, f"crops/{fid}_proposed")
                crop_count += 1
                prop_cap = prop["caption"] or labels["proposed"]
                prop_body = (
                    f'<img src="{_esc(prop_url)}" alt="{_esc(labels["proposed"])} {_esc(fid)}" '
                    f'loading="lazy" tabindex="0" role="button"{_dim_attrs(prop)}>'
                )
            else:
                prop_cap = labels["proposed"]
                prop_body = '<p class="missing-crop">Proposed crop unavailable</p>'
            proposed_html = (
                f'<figure class="proposed">{prop_body}'
                f'<figcaption>{_esc(prop_cap)} {" ".join(badges)}</figcaption></figure>'
            )

        extras_html = ""
        for eidx, ex in enumerate(f["extras"], 1):
            ex_url = asset_src(ex, f"images/{fid}_extra_{eidx}")
            extras_html += (
                f'<figure class="extra"><img src="{_esc(ex_url)}" alt="{_esc(ex["caption"] or fid)}" '
                f'loading="lazy" tabindex="0" role="button"{_dim_attrs(ex)}>'
                f'<figcaption>{_esc(ex["caption"])}</figcaption></figure>'
            )

        facts_items: list[str] = []
        if f["source_reading"]:
            facts_items.append(f'<li><b>{_esc(labels["source"])}:</b> {_esc(f["source_reading"])}</li>')
        if f["current_reading"] or f["xml_ids"]:
            ids_html = (
                ", ".join(f"<code>{_esc(x)}</code>" for x in f["xml_ids"])
                if f["xml_ids"]
                else "<i>(new / measure-level)</i>"
            )
            facts_items.append(
                f'<li><b>{_esc(labels["current"])}:</b> {_esc(f["current_reading"])} '
                f'<span class="ids">[{ids_html}]</span></li>'
            )
        if f["proposed_fix"]:
            facts_items.append(f'<li><b>Proposed fix:</b> {_esc(f["proposed_fix"])}</li>')
        if f["verifier_note"]:
            facts_items.append(f'<li><b>Verifier check:</b> {_esc(f["verifier_note"])}</li>')
        facts_html = f'<ul class="facts">{"".join(facts_items)}</ul>' if facts_items else ""

        badges_html = [
            f'<span class="badge cat">{_esc(categories.get(cat, cat))}</span>',
            f'<span class="badge sev-{_esc(sev)}">{_esc(sev)}</span>',
        ]
        if f["confidence"]:
            badges_html.append(f'<span class="badge conf">conf: {_esc(f["confidence"])}</span>')
        if f["verdict"]:
            badges_html.append(f'<span class="badge ver">{_esc(f["verdict"])}</span>')

        opts_html = "".join(
            f'<label><input type="radio" name="q_{_esc(fid)}" value="{_esc(ch["value"])}"> {_esc(ch["label"])}</label>'
            for ch in f["choices"]
        ) + '<button type="button" class="clear-pick" title="Clear selection">clear</button>'

        card_cls = "card print-note" if is_pn else ("card sev-high" if sev == "high" else "card")
        grid_cls = "two" if is_pn else "three"
        diff_block = "" if is_pn else _diff_html(f["xml_diff"], f["visual_expected"])

        cards_html.append(
            f'<section class="{card_cls}" id="{_esc(fid)}" data-id="{_esc(fid)}" '
            f'data-measure="{_esc(f["measure"])}" data-cat="{_esc(cat)}" data-sev="{_esc(sev)}" '
            f'data-print-note="{str(is_pn).lower()}" data-proposal-hash="{_esc(f["proposal_hash"])}" tabindex="-1">\n'
            f'  <div class="card-head"><h2>{_esc(f["label"])}</h2>'
            f'<div class="badges">{"".join(badges_html)}</div></div>\n'
            f"  {facts_html}\n"
            f'  <div class="imgs {grid_cls}">\n'
            f'    <figure><img src="{_esc(src_url)}" alt="{_esc(src_cap)}" loading="lazy" '
            f'tabindex="0" role="button"{_dim_attrs(f["source"])}>'
            f"<figcaption>{_esc(src_cap)}{src_full}</figcaption></figure>\n"
            f'    <figure><img src="{_esc(cur_url)}" alt="{_esc(cur_cap)}" loading="lazy" '
            f'tabindex="0" role="button"{_dim_attrs(f["current"])}>'
            f"<figcaption>{_esc(cur_cap)}{cur_full}</figcaption></figure>\n"
            f"    {proposed_html}\n"
            f"  </div>\n"
            f"  {extras_html}\n"
            f"  {diff_block}\n"
            f'  <div class="opts">{opts_html}</div>\n'
            f'  <textarea aria-label="Editorial note for {_esc(fid)}" placeholder="Editorial note (optional)"></textarea>\n'
            f"</section>"
        )

    conventions_html = ""
    if checked["conventions"]:
        conv_items = "".join(
            f'<li><code>{_esc(c["code"])}</code> — {_esc(c["text"])}</li>'
            for c in checked["conventions"]
        )
        conventions_html = f'<div class="conv"><b>Active conventions:</b><ul>{conv_items}</ul></div>'

    rechecks_html = ""
    if checked["rechecks"]:
        rec_items = []
        for idx, rec in enumerate(checked["rechecks"], 1):
            link = ""
            if "evidence_url" in rec:
                link = f' <a href="{_esc(rec["evidence_url"])}" target="_blank">Recheck image</a>'
            elif "evidence_path" in rec:
                rel = quote(stage_path(rec["evidence_path"], f"images/recheck_{idx}"))
                link = f' <a href="{_esc(rel)}" target="_blank">Recheck image</a>'
            rec_items.append(f'<li><strong>{_esc(rec["label"])}</strong> {_esc(rec["reason"])}{link}</li>')
        rechecks_html = (
            '<aside class="rechecks"><strong>Rechecked &amp; confirmed false positive</strong>'
            f'<ul>{"".join(rec_items)}</ul></aside>'
        )

    stats_html = ""
    if checked["stats"]:
        tiles = "".join(
            f'<div class="stat"><div class="num">{_esc(s["value"])}</div>'
            f'<div class="lbl">{_esc(s["label"])}</div></div>'
            for s in checked["stats"]
        )
        stats_html = f'<div class="stats">{tiles}</div>'

    rejected_html = ""
    if checked["rejected"]:
        rows = "".join(
            f'<tr><td>{_esc(r["id"])}</td><td>{_esc(r["location"])}</td><td>{_esc(r["staff"])}</td>'
            f'<td>{_esc(r["category"])}</td><td>{_esc(r["claim"])}</td><td>{_esc(r["reason"])}</td></tr>'
            for r in checked["rejected"]
        )
        rejected_html = (
            f'<details class="rejected"><summary>Rejected candidates ({len(checked["rejected"])})</summary>'
            "<table><thead><tr><th>ID</th><th>Location</th><th>Staff</th><th>Category</th>"
            f"<th>Claim</th><th>Reason rejected</th></tr></thead><tbody>{rows}</tbody></table></details>"
        )

    has_systems = bool(checked["systems"])
    lead_parts: list[str] = []
    if checked["subtitle"]:
        lead_parts.append(_esc(checked["subtitle"]))
    if has_systems:
        lead_parts.append(f'Also browse <a href="all_systems.html">all {len(checked["systems"])} systems</a>.')
    lead_parts.append("Click any image to zoom; use &larr;/&rarr; to flip panes. Marks persist in this browser.")
    lead_html = f'<p class="lead">{" ".join(lead_parts)}</p>'
    intro_html = f'<div class="intro">{checked["description"]}</div>' if checked["description"] else ""

    cards_body = (
        "\n".join(cards_html)
        if cards_html
        else '<p class="empty-findings">No active findings — all collated measures match the source.</p>'
    )
    runtime = {
        "storage_key": checked["storage_key"],
        "title": checked["title"],
        "summary_header": checked["summary_header"],
        "prefilled": checked["prefilled"],
        "findings": [
            {
                "id": f["id"],
                "measure": f["measure"],
                "category": f["category"],
                "print_note": f["print_note"],
                "proposal_hash": f["proposal_hash"],
            }
            for f in findings
        ],
    }

    files_plan["index.html"] = Template(_v2_template("collation.html")).substitute(
        camat_version=_esc(__version__),
        title=_esc(checked["title"]),
        lead=lead_html,
        intro=intro_html,
        conventions=conventions_html,
        rechecks=rechecks_html,
        stats=stats_html,
        filters="".join(filter_btns),
        total_findings=str(len(findings)),
        batch_options=batch_options,
        proposed_label=_esc(labels["proposed"]),
        cards=cards_body,
        rejected=rejected_html,
        data=json.dumps(runtime, ensure_ascii=False).replace("<", "\\u003c"),
    ).encode("utf-8")

    for name in V2_TEMPLATE_FILES[1:]:
        files_plan[name] = _v2_template(name).encode("utf-8")

    if has_systems:
        files_plan["all_systems.html"] = _build_all_systems_html(
            checked["title"], checked["systems"], labels, asset_src
        ).encode("utf-8")

    out.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=f".{out.name}.", dir=out.parent))
    try:
        stage.chmod(0o755)
        total_bytes = 0
        for target, source in files_plan.items():
            dest = stage / target
            dest.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(source, Path):
                shutil.copyfile(source, dest)
            else:
                dest.write_bytes(source)
            total_bytes += dest.stat().st_size
        if out.exists():
            raise error_cls([f"OUT {out} appeared while the page was being built"])
        os.rename(stage, out)
    except BaseException:
        shutil.rmtree(stage, ignore_errors=True)
        raise

    return {
        "version": 2,
        "out": str(out),
        "cards": len(findings),
        "encoding_findings": len(encoding_findings),
        "print_notes": len(print_notes),
        "rejected": len(checked["rejected"]),
        "systems": len(checked["systems"]),
        "rows": 0,
        "renders": 0,
        "crops": crop_count,
        "warnings": [],
        "files": sorted(files_plan),
        "bytes": total_bytes,
    }
