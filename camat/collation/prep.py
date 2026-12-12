"""Offline preparation harness for measure-by-measure facsimile vs MEI collation.

Generates under ``out_dir``:
- ``systems/facs/sys_XX.jpg`` & ``systems/vrv/sys_XX.png``
- ``measures/facs/mNNN.jpg`` & ``measures/vrv/mNNN.png``
- ``pages_vrv/pXX.svg``, ``pages_vrv/pXX.png``, ``pages_vrv/staff_n_by_id.json``
- ``digests/sys_XX.txt`` (structured MEI digests with exact ``xml:id``s)
- ``prog_hints.json`` (general programmatic pre-audit hints)
- ``manifest.json`` (baseline SHA-256, Verovio options, systems, measures, paths)
"""
from __future__ import annotations

import collections
from concurrent.futures import ThreadPoolExecutor
import csv
from fractions import Fraction
import json
from pathlib import Path
import re
import time
from typing import Any
from urllib.parse import urlsplit
import urllib.request

from lxml import etree
from PIL import Image
import verovio

from ..mei_editorial import EDITORIAL_CONTAINERS, iter_selected_children, select_editorial_branch
from .patches import sha256_bytes, sha256_file
from .svg_crop import SvgPageBoxes, parse_svg_page_boxes, patch_svg_fonts, rasterize_svg, stitch_images

MEI_NS = "{http://www.music-encoding.org/ns/mei}"
XML_ID = "{http://www.w3.org/XML/1998/namespace}id"

COLLATION_VEROVIO_OPTIONS: dict[str, Any] = {
    "breaks": "encoded",
    "condense": "auto",
    "mdivAll": True,
    "mnumInterval": 1,
    "scale": 35,
    "pageWidth": 3600,
    "pageHeight": 5000,
    "adjustPageHeight": True,
    "adjustPageWidth": True,
    "footer": "none",
    "header": "none",
    "svgViewBox": True,
}

_ACCID_SYM = {"s": "#", "f": "b", "n": "nat", "ss": "##", "x": "##", "ff": "bb"}
_STEP_SEMI = {"c": 0, "d": 2, "e": 4, "f": 5, "g": 7, "a": 9, "b": 11}
_ACCID_SEMI = {"s": 1, "f": -1, "n": 0, "ss": 2, "x": 2, "ff": -2}
_STANDARD_DYNAMS = {
    "p", "pp", "ppp", "mp", "mf", "f", "ff", "fff", "fp", "sf", "sfz",
    "(p)", "(pp)", "(ppp)", "(mp)", "(mf)", "(f)", "(ff)", "(fff)",
}
_IIIF_FULL_RE = re.compile(r"/full/[^/]+/[^/]+/[^/.]+\.[A-Za-z0-9]+\Z")
_CTRL_TAGS = {"harm", "dynam", "dir", "tempo", "hairpin", "trill", "fermata", "tie", "slur"}


def _local(tag: object) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _dur_frac(el) -> Fraction:
    d = el.get("dur")
    if not d:
        return Fraction(0)
    if d == "breve":
        val = Fraction(2)
    elif d == "long":
        val = Fraction(4)
    elif d == "maxima":
        val = Fraction(8)
    else:
        try:
            val = Fraction(1, int(d))
        except ValueError:
            return Fraction(0)
    dots = int(el.get("dots") or 0)
    if dots:
        add = val
        for _ in range(dots):
            add /= 2
            val += add
    return val


def _note_str(n) -> str:
    nid = n.get(XML_ID) or ""
    p = (n.get("pname") or "?").upper()
    o = n.get("oct") or "?"
    ac_el = n.find(f"{MEI_NS}accid")
    wr = n.get("accid") or (ac_el.get("accid") if ac_el is not None else None)
    ges = n.get("accid.ges") or (ac_el.get("accid.ges") if ac_el is not None else None)
    ac_txt = ""
    if wr:
        ac_txt = _ACCID_SYM.get(wr, wr)
        if ac_el is not None and ac_el.get("func") == "caution":
            ac_txt = f"({ac_txt})"
    elif ges:
        ac_txt = f"[{_ACCID_SYM.get(ges, ges)}]"
    dur = n.get("dur") or ""
    dots = "." * int(n.get("dots") or 0)
    extras: list[str] = []
    if n.get("grace"):
        extras.append(f"grace={n.get('grace')}")
    if n.get("stem.mod"):
        extras.append(f"smod={n.get('stem.mod')}")
    if n.get("head.mod"):
        extras.append(f"hmod={n.get('head.mod')}")
    if n.get("stem.dir"):
        extras.append(f"st={n.get('stem.dir')[0]}")
    for ar in n.findall(f"{MEI_NS}artic"):
        extras.append(f"art={ar.get('artic')}")
    if n.get("fermata"):
        extras.append("ferm")
    ex = ("{" + ",".join(extras) + "}") if extras else ""
    return f"{p}{ac_txt}{o}/{dur}{dots}{ex}#{nid}"


def _chord_str(ch) -> str:
    cid = ch.get(XML_ID) or ""
    dur = ch.get("dur") or ""
    dots = "." * int(ch.get("dots") or 0)
    notes: list[str] = []
    for n in ch.findall(f"{MEI_NS}note"):
        p = (n.get("pname") or "?").upper()
        o = n.get("oct") or "?"
        ac_el = n.find(f"{MEI_NS}accid")
        wr = n.get("accid") or (ac_el.get("accid") if ac_el is not None else None)
        ges = n.get("accid.ges") or (ac_el.get("accid.ges") if ac_el is not None else None)
        ac_txt = _ACCID_SYM.get(wr, wr) if wr else (f"[{_ACCID_SYM.get(ges, ges)}]" if ges else "")
        notes.append(f"{p}{ac_txt}{o}#{n.get(XML_ID) or ''}")
    extras: list[str] = []
    if ch.get("stem.dir"):
        extras.append(f"st={ch.get('stem.dir')[0]}")
    for ar in ch.findall(f"{MEI_NS}artic"):
        extras.append(f"art={ar.get('artic')}")
    ex = ("{" + ",".join(extras) + "}") if extras else ""
    return f"CH[{','.join(notes)}]/{dur}{dots}{ex}#{cid}"


def _format_container(container) -> list[str]:
    out: list[str] = []
    for ch in iter_selected_children(container):
        t = _local(ch.tag)
        if t == "note":
            out.append(_note_str(ch))
        elif t == "chord":
            out.append(_chord_str(ch))
        elif t == "rest":
            dots = "." * int(ch.get("dots") or 0)
            out.append(f"R/{ch.get('dur') or '?'}{dots}#{ch.get(XML_ID) or ''}")
        elif t == "mRest":
            out.append(f"mRest#{ch.get(XML_ID) or ''}")
        elif t == "mSpace":
            out.append(f"mSpace#{ch.get(XML_ID) or ''}")
        elif t == "space":
            dots = "." * int(ch.get("dots") or 0)
            out.append(f"SP/{ch.get('dur') or '?'}{dots}#{ch.get(XML_ID) or ''}")
        elif t == "beam":
            out.append(f"B({' '.join(_format_container(ch))})")
        elif t == "tuplet":
            out.append(f"TUP({ch.get('num')}:{ch.get('numbase')}: {' '.join(_format_container(ch))})")
        elif t == "clef":
            out.append(f"CLEF({ch.get('shape')}{ch.get('line') or ''})#{ch.get(XML_ID) or ''}")
        else:
            out.append(f"<{t}#{ch.get(XML_ID) or ''}>")
    return out


def _extract_staff_events(staff_el) -> list[tuple]:
    """Return layer-1 event tuples for programmatic doubling & cross-system tie checks."""
    events: list[tuple] = []
    layers = [ch for ch in iter_selected_children(staff_el) if _local(ch.tag) == "layer"]
    if not layers:
        return events
    layer = next((l for l in layers if l.get("n") == "1"), layers[0])
    pos = Fraction(0)

    def walk(node, scale: Fraction = Fraction(1)) -> None:
        nonlocal pos
        for ch in iter_selected_children(node):
            t = _local(ch.tag)
            if t == "beam":
                walk(ch, scale)
            elif t == "tuplet":
                num = int(ch.get("num") or 1)
                numbase = int(ch.get("numbase") or 1)
                walk(ch, scale * Fraction(numbase, num))
            elif t == "note":
                if ch.get("grace"):
                    continue
                d = _dur_frac(ch) * scale
                p = ch.get("pname")
                o = int(ch.get("oct")) if ch.get("oct") else None
                ac_el = ch.find(f"{MEI_NS}accid")
                wr = ch.get("accid") or (ac_el.get("accid") if ac_el is not None else None)
                ges = ch.get("accid.ges") or (ac_el.get("accid.ges") if ac_el is not None else None)
                eff = wr or ges
                midi = None
                if p in _STEP_SEMI and o is not None:
                    midi = (o + 1) * 12 + _STEP_SEMI[p] + _ACCID_SEMI.get(eff or "", 0)
                art = ",".join(a.get("artic", "") for a in ch.findall(f"{MEI_NS}artic"))
                entries = [((p, str(o)), ch.get(XML_ID))] if p and o is not None and ch.get(XML_ID) else []
                events.append((pos, "note", midi, d, wr, ch.get(XML_ID), p, o, eff, art, entries))
                pos += d
            elif t == "chord":
                d = _dur_frac(ch) * scale
                midis: list[int] = []
                entries = []
                for n in ch.findall(f"{MEI_NS}note"):
                    p = n.get("pname")
                    o = int(n.get("oct")) if n.get("oct") else None
                    ac_el = n.find(f"{MEI_NS}accid")
                    wr = n.get("accid") or (ac_el.get("accid") if ac_el is not None else None)
                    ges = n.get("accid.ges") or (ac_el.get("accid.ges") if ac_el is not None else None)
                    eff = wr or ges
                    if p in _STEP_SEMI and o is not None:
                        midis.append((o + 1) * 12 + _STEP_SEMI[p] + _ACCID_SEMI.get(eff or "", 0))
                        if n.get(XML_ID):
                            entries.append(((p, str(o)), n.get(XML_ID)))
                events.append((pos, "chord", tuple(sorted(midis)), d, None, ch.get(XML_ID), None, None, None, "", entries))
                pos += d
            elif t in ("rest", "space"):
                d = _dur_frac(ch) * scale
                events.append((pos, t, None, d, None, ch.get(XML_ID), None, None, None, "", []))
                pos += d
            elif t in ("mRest", "mSpace"):
                events.append((pos, t, None, Fraction(-1), None, ch.get(XML_ID), None, None, None, "", []))

    walk(layer)
    return events


def _discover_staff_roles(tree) -> dict[str, str]:
    roles: dict[str, str] = {}
    music = tree.find(f"{MEI_NS}music")
    search_root = music if music is not None else tree
    for sd in search_root.iterfind(f".//{MEI_NS}staffDef"):
        sn = sd.get("n")
        if not sn or sn in roles:
            continue
        label = (sd.get("label") or "").strip()
        if not label:
            lbl_el = sd.find(f"{MEI_NS}label")
            if lbl_el is not None:
                label = " ".join("".join(lbl_el.itertext()).split())
        if not label:
            label = f"staff_{sn}"
        roles[sn] = label
    for st in search_root.iterfind(f".//{MEI_NS}staff"):
        sn = st.get("n")
        if sn and sn not in roles:
            roles[sn] = f"staff_{sn}"
    return dict(sorted(roles.items(), key=lambda kv: (int(kv[0]) if kv[0].isdigit() else 999, kv[0])))


def _page_label_for_surface(tree, surf_id: str, page_index: int) -> str:
    for pb in tree.iterfind(f".//{MEI_NS}music//{MEI_NS}pb"):
        if (pb.get("facs") or "").lstrip("#") == surf_id and pb.get("n"):
            return str(pb.get("n"))
    return str(page_index)


def _iiif_base(target: str) -> str | None:
    parts = urlsplit(target)
    if parts.scheme not in ("http", "https"):
        return None
    m = _IIIF_FULL_RE.search(parts.path)
    if not m:
        return None
    return f"{parts.scheme}://{parts.netloc}{parts.path[:m.start()]}"


def fetch_pages(
    mei_path: str | Path,
    out_dir: str | Path,
    *,
    max_full_width: int = 4500,
    cap_width: int = 4200,
    workers: int = 4,
    timeout: int = 60,
) -> list[dict]:
    """Download and cache full-page IIIF/HTTP images declared in ``mei_path`` into ``out_dir/pages``.

    Cache filenames include an 8-character hash of the exact source URL so
    changing a surface's target URL never silently reuses an older scan.
    """
    mei_path = Path(mei_path).resolve()
    pages_dir = Path(out_dir).resolve() / "pages"
    pages_dir.mkdir(parents=True, exist_ok=True)
    tree = etree.parse(str(mei_path))

    jobs: list[tuple[int, str, str, int | None, int | None, str]] = []
    for idx, surf in enumerate(tree.iterfind(f".//{MEI_NS}surface"), 1):
        sid = surf.get(XML_ID) or f"surface_{idx}"
        g = surf.find(f"{MEI_NS}graphic")
        if g is None or not g.get("target"):
            continue
        target = g.get("target", "")
        gw = int(float(g.get("width"))) if g.get("width") else None
        gh = int(float(g.get("height"))) if g.get("height") else None
        plabel = _page_label_for_surface(tree, sid, idx)
        jobs.append((idx, sid, target, gw, gh, plabel))

    def _fetch_one(item: tuple[int, str, str, int | None, int | None, str]) -> dict:
        idx, sid, target, gw, gh, plabel = item
        parts = urlsplit(target)
        is_http = parts.scheme in ("http", "https")
        url_tag = sha256_bytes(target.encode("utf-8"))[:8]
        base = _iiif_base(target)
        if base is not None:
            info = None
            for attempt in range(4):
                try:
                    with urllib.request.urlopen(f"{base}/info.json", timeout=timeout) as resp:
                        info = json.load(resp)
                    break
                except Exception:
                    if attempt == 3:
                        raise
                    time.sleep(2 + 2 * attempt)
            mw, mh = int(info["width"]), int(info["height"])
            size_seg = "full" if mw <= max_full_width else f"{cap_width},"
            img_url = f"{base}/full/{size_seg}/0/default.jpg"
            file_name = f"page_{idx:04d}_{url_tag}.jpg"
            dest = pages_dir / file_name
            if not (dest.exists() and dest.stat().st_size > 10_000):
                for attempt in range(4):
                    try:
                        with urllib.request.urlopen(img_url, timeout=max(timeout, 120)) as resp:
                            data = resp.read()
                        if len(data) < 10_000:
                            raise RuntimeError(f"short IIIF response ({len(data)} bytes) for {img_url}")
                        dest.write_bytes(data)
                        break
                    except Exception:
                        if attempt == 3:
                            raise
                        time.sleep(2 + 2 * attempt)
            with Image.open(dest) as im:
                iw, ih = im.size
            return {
                "page_index": idx,
                "page_label": plabel,
                "surface_id": sid,
                "source_id": Path(base).name,
                "target": target,
                "iiif_base": base,
                "graphic_w": gw or iw,
                "graphic_h": gh or ih,
                "master_w": iw,
                "master_h": ih,
                "file": file_name,
                "bytes": dest.stat().st_size,
            }
        if is_http:
            ext = Path(parts.path).suffix.lower() or ".jpg"
            file_name = f"page_{idx:04d}_{url_tag}{ext}"
            dest = pages_dir / file_name
            if not dest.exists():
                with urllib.request.urlopen(target, timeout=max(timeout, 120)) as resp:
                    dest.write_bytes(resp.read())
            with Image.open(dest) as im:
                iw, ih = im.size
            return {
                "page_index": idx,
                "page_label": plabel,
                "surface_id": sid,
                "source_id": Path(parts.path).stem,
                "target": target,
                "graphic_w": gw or iw,
                "graphic_h": gh or ih,
                "master_w": iw,
                "master_h": ih,
                "file": file_name,
                "bytes": dest.stat().st_size,
            }
        local_path = Path(target).expanduser()
        if not local_path.is_absolute():
            local_path = (mei_path.parent / local_path).resolve()
        if not local_path.is_file():
            raise FileNotFoundError(f"Surface {sid}: local graphic not found: {local_path}")
        with Image.open(local_path) as im:
            iw, ih = im.size
        return {
            "page_index": idx,
            "page_label": plabel,
            "surface_id": sid,
            "source_id": local_path.stem,
            "target": target,
            "graphic_w": gw or iw,
            "graphic_h": gh or ih,
            "master_w": iw,
            "master_h": ih,
            "file": str(local_path),
            "bytes": local_path.stat().st_size,
        }

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        results = list(pool.map(_fetch_one, jobs))
    results.sort(key=lambda r: r["page_index"])
    (pages_dir / "pages_meta.json").write_text(
        json.dumps(results, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return results


def _open_page_image(pm: dict, pages_root: Path | None) -> Path:
    f = Path(pm["file"])
    if f.is_absolute():
        return f
    assert pages_root is not None
    return pages_root / f


def _validate_cached_entry(entry: dict, target: str, pages_root: Path) -> bool:
    """Confirm a cached ``pages_meta.json`` entry matches the MEI surface and exists on disk."""
    img_path = _open_page_image(entry, pages_root)
    if not img_path.is_file():
        return False
    is_remote = urlsplit(target).scheme in ("http", "https")
    if is_remote:
        cur_base = _iiif_base(target)
        has_target = bool(entry.get("target"))
        has_base = bool(entry.get("iiif_base"))
        if not has_target and not has_base:
            # Unverifiable legacy entry cannot certify a remote URL
            return False
        if has_target and entry["target"] != target:
            return False
        if cur_base and has_base and entry["iiif_base"] != cur_base:
            return False
        if not has_target and (not cur_base or not has_base):
            return False
        return True
    if entry.get("target") and entry["target"] != target:
        return False
    return True


def _resolve_pages_meta(
    tree,
    mei_path: Path,
    work_dir: Path,
    *,
    pages_dir: Path | None,
    pages_json: Path | None,
    skip_facsimile: bool,
) -> tuple[list[dict], Path | None]:
    """Resolve and validate page image metadata offline without triggering network I/O."""
    if skip_facsimile:
        return [], None

    surfaces = list(tree.iterfind(f".//{MEI_NS}surface"))
    if not surfaces:
        return [], None

    candidate_dir = Path(pages_dir).resolve() if pages_dir else (work_dir / "pages")
    meta_file = candidate_dir / "pages_meta.json"
    cached_by_surf: dict[str, dict] = {}
    if meta_file.is_file():
        for entry in json.loads(meta_file.read_text(encoding="utf-8")):
            if entry.get("surface_id"):
                cached_by_surf[entry["surface_id"]] = entry

    pdf_map: dict[str, Path] = {}
    if pages_json is not None:
        pj = Path(pages_json).resolve()
        pj_data = json.loads(pj.read_text(encoding="utf-8"))
        for entry in pj_data.get("pages", []):
            img_name = entry.get("image")
            if img_name:
                pdf_map[img_name] = (pj.parent / img_name).resolve()

    resolved: list[dict] = []
    remote_missing: list[str] = []
    used_cache = False

    for idx, surf in enumerate(surfaces, 1):
        sid = surf.get(XML_ID) or f"surface_{idx}"
        g = surf.find(f"{MEI_NS}graphic")
        if g is None or not g.get("target"):
            continue
        target = g.get("target", "")
        parts = urlsplit(target)
        gw = int(float(g.get("width"))) if g.get("width") else None
        gh = int(float(g.get("height"))) if g.get("height") else None
        plabel = _page_label_for_surface(tree, sid, idx)

        cached = cached_by_surf.get(sid)
        if cached is not None and _validate_cached_entry(cached, target, candidate_dir):
            norm = dict(cached)
            norm.setdefault("page_label", plabel)
            norm.setdefault("source_id", norm.get("bsb_image") or Path(norm["file"]).stem)
            norm["target"] = target
            norm["page_index"] = idx
            # Resolve external cache files to absolute paths so merged metadata in work_dir/pages is self-sufficient
            resolved_img = _open_page_image(norm, candidate_dir).resolve()
            norm["file"] = str(resolved_img)
            if not norm.get("master_w") or not norm.get("master_h"):
                with Image.open(resolved_img) as im:
                    norm["master_w"], norm["master_h"] = im.size
            norm["graphic_w"] = gw or norm.get("graphic_w") or norm.get("width") or norm["master_w"]
            norm["graphic_h"] = gh or norm.get("graphic_h") or norm.get("height") or norm["master_h"]
            resolved.append(norm)
            used_cache = True
            continue

        if parts.scheme in ("http", "https"):
            remote_missing.append(f"{sid} ({target})")
            continue

        local_path: Path | None = None
        if target in pdf_map and pdf_map[target].is_file():
            local_path = pdf_map[target]
        elif Path(target).name in pdf_map and pdf_map[Path(target).name].is_file():
            local_path = pdf_map[Path(target).name]
        else:
            p = Path(target).expanduser()
            p = p if p.is_absolute() else (mei_path.parent / p).resolve()
            if p.is_file():
                local_path = p

        if local_path is None:
            raise FileNotFoundError(
                f"Surface {sid}: cannot find local facsimile image for target {target!r} "
                f"(pass --pages-dir, --pages-json, or --skip-facsimile)"
            )
        with Image.open(local_path) as im:
            iw, ih = im.size
        resolved.append({
            "page_index": idx,
            "page_label": plabel,
            "surface_id": sid,
            "source_id": local_path.stem,
            "target": target,
            "graphic_w": gw or iw,
            "graphic_h": gh or ih,
            "master_w": iw,
            "master_h": ih,
            "file": str(local_path),
            "bytes": local_path.stat().st_size,
        })

    if remote_missing:
        raise RuntimeError(
            f"{len(remote_missing)} remote IIIF/HTTP facsimile surface(s) are missing or stale in "
            f"{candidate_dir}: {', '.join(remote_missing[:3])}. Run 'camat-collate fetch-pages' first, "
            f"pass --pages-dir, or pass --skip-facsimile."
        )

    if resolved:
        out_pages = work_dir / "pages"
        out_pages.mkdir(parents=True, exist_ok=True)
        (out_pages / "pages_meta.json").write_text(
            json.dumps(resolved, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        return resolved, out_pages
    return [], None


def _unselected_editorial_elements(root) -> set:
    """Return the set of lxml elements inside unselected ``<choice>``/``<app>``/``<subst>`` branches.

    Holding element references (rather than ``id()`` integers) keeps lxml proxy
    objects alive and matches reliably by underlying C node identity.
    """
    skipped: set = set()

    def _mark(node) -> None:
        skipped.add(node)
        for ch in node:
            if isinstance(ch.tag, str):
                _mark(ch)

    def _walk(node) -> None:
        if _local(node.tag) in EDITORIAL_CONTAINERS:
            selected = select_editorial_branch(node)
            for ch in node:
                if not isinstance(ch.tag, str):
                    continue
                if selected is not None and ch == selected:
                    _walk(ch)
                else:
                    _mark(ch)
            return
        for ch in node:
            if isinstance(ch.tag, str):
                _walk(ch)

    _walk(root)
    return skipped


def prepare_run(
    mei_path: str | Path,
    out_dir: str | Path,
    *,
    pages_dir: str | Path | None = None,
    pages_json: str | Path | None = None,
    lint_csv: str | Path | None = None,
    lint_work: str | None = None,
    work_name: str | None = None,
    staff_roles: dict[str, str] | None = None,
    doubling_pairs: list[tuple[str, str]] | None = None,
    verovio_options: dict[str, Any] | None = None,
    skip_facsimile: bool = False,
    page_raster_width: int = 2400,
    workers: int = 4,
) -> dict:
    """Build offline collation assets (crops, digests, hints, manifest) for an MEI work."""
    mei_path = Path(mei_path).resolve()
    work_dir = Path(out_dir).resolve()
    for sub in ("systems/facs", "systems/vrv", "measures/facs", "measures/vrv", "pages_vrv", "digests", "audit", "review"):
        (work_dir / sub).mkdir(parents=True, exist_ok=True)

    baseline_sha256 = sha256_file(mei_path)
    tree = etree.parse(str(mei_path))
    pages_meta, pages_root = _resolve_pages_meta(
        tree,
        mei_path,
        work_dir,
        pages_dir=Path(pages_dir) if pages_dir else None,
        pages_json=Path(pages_json) if pages_json else None,
        skip_facsimile=skip_facsimile,
    )
    meta_by_surf = {p["surface_id"]: p for p in pages_meta}

    roles = _discover_staff_roles(tree)
    if staff_roles:
        roles.update({str(k): str(v) for k, v in staff_roles.items()})
    staff_n_by_id = {
        s.get(XML_ID): int(s.get("n"))
        for s in tree.iterfind(f".//{MEI_NS}music//{MEI_NS}staff")
        if s.get(XML_ID) and (s.get("n") or "").isdigit()
    }
    (work_dir / "pages_vrv" / "staff_n_by_id.json").write_text(
        json.dumps(staff_n_by_id, indent=2) + "\n", encoding="utf-8"
    )

    zones: dict[str, dict] = {}
    for surf in tree.iterfind(f".//{MEI_NS}surface"):
        sid = surf.get(XML_ID) or ""
        pm = meta_by_surf.get(sid)
        for z in surf.iterfind(f"{MEI_NS}zone"):
            zid = z.get(XML_ID)
            if not zid:
                continue
            try:
                box = [int(float(z.get(a))) for a in ("ulx", "uly", "lrx", "lry")]
            except (TypeError, ValueError):
                continue
            zones[zid] = {
                "surface_id": sid,
                "page_index": pm["page_index"] if pm else 1,
                "page_label": pm.get("page_label", str(pm["page_index"])) if pm else "1",
                "source_id": pm.get("source_id", "") if pm else "",
                "box": box,
                "graphic_w": pm["graphic_w"] if pm else None,
                "graphic_h": pm["graphic_h"] if pm else None,
            }

    music = tree.find(f"{MEI_NS}music")
    if music is None:
        raise ValueError(f"{mei_path}: missing <music> element")
    skip_editorial = _unselected_editorial_elements(music)

    all_measure_els = [
        m for m in music.iterfind(f".//{MEI_NS}measure")
        if m not in skip_editorial
    ]
    raw_ns = [m.get("n") for m in all_measure_els]
    unique_int_ns = (
        bool(raw_ns)
        and all(n is not None and n.isdigit() and n == str(int(n)) and int(n) >= 0 for n in raw_ns)
        and len(set(raw_ns)) == len(raw_ns)
    )
    measure_staff_ns: dict[str, list[int]] = {}
    fallback_staff_ns = [int(k) for k in roles if str(k).isdigit()]

    systems: list[dict] = []
    measures_info: list[dict] = []
    cur_sys: dict | None = None
    cur_page: dict | None = None
    page_sys_num = 0
    sys_counter = 0
    source_measure_ordinal = 0
    clef: dict[str, str] = {}
    key: dict[str, str] = {}
    meter = ""

    prog_hints: list[dict] = []
    id_info: dict[str, dict] = {}
    all_meas_staff_evs: dict[tuple[int, str], list[tuple]] = {}

    def _start_system(page_info: dict, *, new_page: bool) -> dict:
        nonlocal sys_counter, page_sys_num
        sys_counter += 1
        page_sys_num = 1 if new_page else (page_sys_num + 1)
        sys_rec = {
            "sys_index": sys_counter,
            "page_index": page_info["page_index"],
            "sys_on_page": page_sys_num,
            "page_label": page_info.get("page_label", str(page_info["page_index"])),
            "source_id": page_info.get("source_id", ""),
            "surface_id": page_info.get("surface_id", ""),
            "measures": [],
            "digest_lines": [],
        }
        systems.append(sys_rec)
        return sys_rec

    for el in music.iter():
        tag = _local(el.tag)
        if tag == "measure":
            # Canonical 1-based source ordinal matches patches.py @ordinal even with <app>/<rdg>!
            source_measure_ordinal += 1
            if el in skip_editorial:
                continue
        elif el in skip_editorial:
            continue

        if tag == "mdiv":
            # Start a fresh system boundary for a subsequent movement if measures were already seen
            if cur_sys is not None and cur_sys["measures"]:
                cur_sys = None
            continue
        if tag in ("scoreDef", "staffDef"):
            if el.get("meter.count"):
                meter = f"{el.get('meter.count')}/{el.get('meter.unit')}"
            ms = el.find(f"{MEI_NS}meterSig")
            if ms is not None and ms.get("count"):
                meter = f"{ms.get('count')}/{ms.get('unit')}"
            ks = el.find(f"{MEI_NS}keySig")
            if tag == "scoreDef" and (el.get("key.sig") or (ks is not None and ks.get("sig"))):
                sig = el.get("key.sig") or ks.get("sig")
                for sn in roles:
                    key[sn] = sig
            for sd in ([el] if tag == "staffDef" else el.iter(f"{MEI_NS}staffDef")):
                sn = sd.get("n")
                ms_sd = sd.find(f"{MEI_NS}meterSig")
                if ms_sd is not None and ms_sd.get("count"):
                    meter = f"{ms_sd.get('count')}/{ms_sd.get('unit')}"
                elif sd.get("meter.count"):
                    meter = f"{sd.get('meter.count')}/{sd.get('meter.unit')}"
                c = sd.find(f"{MEI_NS}clef")
                shape = sd.get("clef.shape") or (c.get("shape") if c is not None else None)
                line = sd.get("clef.line") or (c.get("line") if c is not None else None)
                if shape and sn:
                    clef[sn] = f"{shape}{line or ''}"
                k = sd.find(f"{MEI_NS}keySig")
                sig = sd.get("key.sig") or (k.get("sig") if k is not None else None)
                if sig and sn:
                    key[sn] = sig
        elif tag == "pb":
            sid = (el.get("facs") or "").lstrip("#")
            if sid and sid in meta_by_surf:
                cur_page = meta_by_surf[sid]
            else:
                next_pidx = (cur_page["page_index"] + 1) if cur_page else 1
                cur_page = {
                    "page_index": next_pidx,
                    "page_label": el.get("n") or str(next_pidx),
                    "source_id": sid,
                    "surface_id": sid,
                }
            cur_sys = _start_system(cur_page, new_page=True)
        elif tag == "sb":
            if cur_page is None:
                cur_page = pages_meta[0] if pages_meta else {
                    "page_index": 1, "page_label": "1", "source_id": "", "surface_id": ""
                }
            cur_sys = _start_system(cur_page, new_page=False)
        elif tag == "measure":
            measure_counter = source_measure_ordinal
            zids = [tok.lstrip("#") for tok in (el.get("facs") or "").split() if tok.strip()]
            zid = next((tok for tok in zids if tok in zones), "")
            z = zones.get(zid)
            if z and z["surface_id"] in meta_by_surf:
                target_page = meta_by_surf[z["surface_id"]]
                # Start a new audit system when facsimile surface changes without an explicit <pb>
                if cur_sys is not None and cur_sys["measures"] and cur_sys.get("surface_id") and cur_sys["surface_id"] != z["surface_id"]:
                    cur_page = target_page
                    cur_sys = _start_system(cur_page, new_page=True)
            if cur_sys is None:
                if z and z["surface_id"] in meta_by_surf:
                    cur_page = meta_by_surf[z["surface_id"]]
                elif cur_page is None:
                    cur_page = pages_meta[0] if pages_meta else {
                        "page_index": 1, "page_label": "1", "source_id": "", "surface_id": ""
                    }
                cur_sys = _start_system(cur_page, new_page=True)

            raw_n = el.get("n") or str(measure_counter)
            m_key: int | str = int(raw_n) if unique_int_ns else raw_n
            crop_stem = f"m{int(raw_n):03d}" if unique_int_ns else f"m{measure_counter:03d}"
            mid = el.get(XML_ID) or ""
            st_ns_here = [int(st.get("n")) for st in el.findall(f"{MEI_NS}staff") if (st.get("n") or "").isdigit()]
            if mid and st_ns_here:
                measure_staff_ns[mid] = st_ns_here
            # Authoritative facsimile surface comes from the measure's own @facs zone (independent of <pb>).
            facs_surface_id = z["surface_id"] if z else cur_page.get("surface_id", "")
            facs_page_label = z["page_label"] if z else cur_page.get("page_label", str(cur_page["page_index"]))
            facs_source_id = z["source_id"] if z else cur_page.get("source_id", "")
            bar_left = el.get("left")
            bar_right = el.get("right")

            for st in el.findall(f"{MEI_NS}staff"):
                if st in skip_editorial:
                    continue
                sn = st.get("n") or ""
                for ev in st.iter():
                    if ev in skip_editorial:
                        continue
                    et = _local(ev.tag)
                    eid = ev.get(XML_ID)
                    if eid and et in ("note", "chord", "rest", "mRest", "mSpace", "space", "clef"):
                        ac_el = ev.find(f"{MEI_NS}accid") if et == "note" else None
                        wr = ev.get("accid") or (ac_el.get("accid") if ac_el is not None else None)
                        ges = ev.get("accid.ges") or (ac_el.get("accid.ges") if ac_el is not None else None)
                        id_info[eid] = {
                            "m": m_key,
                            "measure_index": measure_counter,
                            "st": sn,
                            "tag": et,
                            "pname": ev.get("pname"),
                            "oct": ev.get("oct"),
                            "wr": wr,
                            "ges": ges,
                            "dur": ev.get("dur"),
                        }
                    if et == "note" and ev.get("grace"):
                        prog_hints.append({
                            "m": m_key,
                            "measure_index": measure_counter,
                            "sys": cur_sys["sys_index"],
                            "staff": sn,
                            "kind": "grace_note",
                            "ids": [eid] if eid else [],
                            "detail": (
                                f"grace={ev.get('grace')} stem.mod={ev.get('stem.mod')} "
                                f"head.mod={ev.get('head.mod')} pitch={ev.get('pname')}{ev.get('oct')} "
                                "(verify slashed vs unslashed and grace type)"
                            ),
                        })

            clef_start = dict(clef)
            key_start = dict(key)
            src_lbl = f" {facs_source_id}" if facs_source_id else ""
            hdr = f"=== m.{raw_n} (id={mid}, p.{facs_page_label}{src_lbl}, {meter}"
            if bar_left:
                hdr += f", left={bar_left}"
            if bar_right:
                hdr += f", right={bar_right}"
            if el.get("metcon"):
                hdr += f", metcon={el.get('metcon')}"
            hdr += ") ==="
            mlines = [hdr]
            clef_summary = " ".join(f"s{n}:{clef_start.get(n, '?')}/{key_start.get(n, '?')}" for n in roles)
            mlines.append(f"  STATE: {clef_summary}")

            ctrls: list[str] = []
            for ch in el:
                ct = _local(ch.tag)
                if ct == "staff":
                    continue
                cid = ch.get(XML_ID) or ""
                if ct == "harm":
                    figs = ["".join(f.itertext()).strip() for f in ch.findall(f".//{MEI_NS}f")]
                    ctrls.append(f"FB(st={ch.get('staff')},t={ch.get('tstamp')}: {'/'.join(figs)})#{cid}")
                elif ct in ("dynam", "dir", "tempo"):
                    txt = "".join(ch.itertext()).strip()
                    ctrls.append(f"{ct.upper()}(st={ch.get('staff')},t={ch.get('tstamp')},pl={ch.get('place', '')}: '{txt}')#{cid}")
                elif ct == "hairpin":
                    ctrls.append(f"HAIRPIN(st={ch.get('staff')},t={ch.get('tstamp')}->{ch.get('tstamp2')},form={ch.get('form')})#{cid}")
                elif ct in ("trill", "fermata"):
                    ctrls.append(f"{ct.upper()}(st={ch.get('staff')},t={ch.get('tstamp', '')},sid={ch.get('startid', '')})#{cid}")
                elif ct in ("tie", "slur"):
                    ctrls.append(
                        f"{ct.upper()}(st={ch.get('staff')},s={ch.get('startid', '')},e={ch.get('endid', '')},"
                        f"t={ch.get('tstamp', '')},t2={ch.get('tstamp2', '')})#{cid}"
                    )
                else:
                    ctrls.append(f"{ct}({dict(ch.attrib)})")
            if ctrls:
                mlines.append("  CTRL: " + " | ".join(ctrls))

            staff_evs: dict[str, list[tuple]] = {}
            for st in el.findall(f"{MEI_NS}staff"):
                sn = st.get("n") or ""
                evs = _extract_staff_events(st)
                staff_evs[sn] = evs
                all_meas_staff_evs[(measure_counter, sn)] = evs
                for lay in st.findall(f"{MEI_NS}layer"):
                    ln = lay.get("n") or "1"
                    toks = _format_container(lay)
                    mlines.append(f"  st{sn}({roles.get(sn, f'staff_{sn}')}) L{ln}: " + " ".join(toks))

            cur_sys["digest_lines"].extend(mlines)
            cur_sys["digest_lines"].append("")

            if bar_right and bar_right != "end":
                prog_hints.append({
                    "m": m_key,
                    "measure_index": measure_counter,
                    "sys": cur_sys["sys_index"],
                    "staff": "all",
                    "kind": "barline_attr",
                    "ids": [mid] if mid else [],
                    "detail": f"explicit right='{bar_right}' on internal bar",
                })

            for ch in el:
                ct = _local(ch.tag)
                cid = ch.get(XML_ID)
                if ct == "hairpin":
                    prog_hints.append({
                        "m": m_key,
                        "measure_index": measure_counter,
                        "sys": cur_sys["sys_index"],
                        "staff": ch.get("staff") or "",
                        "kind": "hairpin",
                        "ids": [cid] if cid else [],
                        "detail": f"hairpin form={ch.get('form')} t={ch.get('tstamp')}->{ch.get('tstamp2')}",
                    })
                elif ct == "dynam":
                    txt = "".join(ch.itertext()).strip()
                    if txt and txt not in _STANDARD_DYNAMS:
                        prog_hints.append({
                            "m": m_key,
                            "measure_index": measure_counter,
                            "sys": cur_sys["sys_index"],
                            "staff": ch.get("staff") or "",
                            "kind": "unusual_dynam",
                            "ids": [cid] if cid else [],
                            "detail": f"unusual dynam text '{txt}' at st={ch.get('staff')} t={ch.get('tstamp')}",
                        })
                elif ct == "harm":
                    figs = ["".join(f.itertext()).strip() for f in ch.findall(f".//{MEI_NS}f")]
                    if any(any(ch_c in fg for ch_c in "456789(♮♭♯+#/") for fg in figs):
                        prog_hints.append({
                            "m": m_key,
                            "measure_index": measure_counter,
                            "sys": cur_sys["sys_index"],
                            "staff": ch.get("staff") or "",
                            "kind": "fb_check",
                            "ids": [cid] if cid else [],
                            "detail": f"figured bass {'/'.join(figs)} at t={ch.get('tstamp')}",
                        })
                if ct in _CTRL_TAGS and ch.get("staff") and ch.get("startid"):
                    target_id = ch.get("startid", "").lstrip("#")
                    target_info = id_info.get(target_id)
                    if target_info and target_info["st"] and target_info["st"] != ch.get("staff"):
                        prog_hints.append({
                            "m": m_key,
                            "measure_index": measure_counter,
                            "sys": cur_sys["sys_index"],
                            "staff": ch.get("staff") or "",
                            "kind": "staff_startid_mismatch",
                            "ids": [x for x in (cid, target_id) if x],
                            "detail": (
                                f"<{ct}> declares staff='{ch.get('staff')}' but startid='#{target_id}' "
                                f"belongs to staff='{target_info['st']}'"
                            ),
                        })

            for s_a, s_b in doubling_pairs or ():
                e_a = [e for e in staff_evs.get(str(s_a), []) if e[1] == "note" and e[2] is not None]
                e_b = [e for e in staff_evs.get(str(s_b), []) if e[1] == "note" and e[2] is not None]
                if len(e_a) >= 4 and len(e_a) == len(e_b) and [e[0] for e in e_a] == [e[0] for e in e_b]:
                    same_pc = sum(1 for a, b in zip(e_a, e_b) if (a[2] % 12) == (b[2] % 12))
                    if 0 < len(e_a) - same_pc <= 2 and same_pc / len(e_a) >= 0.7:
                        excs = [
                            f"t={float(a[0]) + 1:.2g}: st{s_a}={a[6]}{a[8] or ''}{a[7]}#{a[5]} "
                            f"vs st{s_b}={b[6]}{b[8] or ''}{b[7]}#{b[5]}"
                            for a, b in zip(e_a, e_b)
                            if (a[2] % 12) != (b[2] % 12)
                        ]
                        prog_hints.append({
                            "m": m_key,
                            "measure_index": measure_counter,
                            "sys": cur_sys["sys_index"],
                            "staff": f"{s_a}+{s_b}",
                            "kind": "doubling_exception",
                            "ids": [],
                            "detail": f"{same_pc}/{len(e_a)} match PC; diffs: " + "; ".join(excs),
                        })

            for cl in el.iter(f"{MEI_NS}clef"):
                st_anc = next((a for a in cl.iterancestors() if _local(a.tag) == "staff"), None)
                if st_anc is not None and cl.get("shape"):
                    st_n = st_anc.get("n") or ""
                    clef[st_n] = f"{cl.get('shape')}{cl.get('line') or ''}"
                    prog_hints.append({
                        "m": m_key,
                        "measure_index": measure_counter,
                        "sys": cur_sys["sys_index"],
                        "staff": st_n,
                        "kind": "inline_clef",
                        "ids": [cl.get(XML_ID)] if cl.get(XML_ID) else [],
                        "detail": f"inline clef {cl.get('shape')}{cl.get('line') or ''} on st.{st_n}",
                    })

            for tie in el.findall(f"{MEI_NS}tie"):
                sid_t = (tie.get("startid") or "").lstrip("#")
                eid_t = (tie.get("endid") or "").lstrip("#")
                if not sid_t or not eid_t:
                    prog_hints.append({
                        "m": m_key,
                        "measure_index": measure_counter,
                        "sys": cur_sys["sys_index"],
                        "staff": tie.get("staff") or "",
                        "kind": "tie_missing_id",
                        "ids": [tie.get(XML_ID)] if tie.get(XML_ID) else [],
                        "detail": f"tie missing startid/endid: {dict(tie.attrib)}",
                    })

            mrec = {
                "measure_index": measure_counter,
                "measure": m_key,
                "measure_n": raw_n,
                "crop_stem": crop_stem,
                "measure_id": mid,
                "zone_id": zid,
                "facs_surface_id": facs_surface_id,
                "sys_index": cur_sys["sys_index"],
                "page_index": z["page_index"] if z else cur_page["page_index"],
                "sys_on_page": cur_sys["sys_on_page"],
                "page_label": facs_page_label,
                "source_id": facs_source_id,
                "meter": meter,
                "zone_box": z["box"] if z else None,
            }
            cur_sys["measures"].append(mrec)
            measures_info.append(mrec)

    systems = [s for s in systems if s["measures"]]
    # Contiguously renumber non-empty systems (1..N) so leading <pb/><sb/> cannot create sys_index gaps
    old_to_new_sys: dict[int, int] = {}
    page_sys_counts: dict[int, int] = collections.Counter()
    for new_idx, s in enumerate(systems, 1):
        old_to_new_sys[s["sys_index"]] = new_idx
        page_sys_counts[s["page_index"]] += 1
        s["sys_index"] = new_idx
        s["sys_on_page"] = page_sys_counts[s["page_index"]]
        for mrec in s["measures"]:
            mrec["sys_index"] = new_idx
            mrec["sys_on_page"] = s["sys_on_page"]
    for h in prog_hints:
        if h.get("sys") in old_to_new_sys:
            h["sys"] = old_to_new_sys[h["sys"]]
    sys_of_midx = {m["measure_index"]: m["sys_index"] for m in measures_info}
    sys_of_mkey = {m["measure"]: m["sys_index"] for m in measures_info}

    # Full-work tie pitch check
    existing_tie_pairs: set[tuple[str, str]] = set()
    for tie in music.findall(f".//{MEI_NS}tie"):
        if tie in skip_editorial:
            continue
        sid_t = (tie.get("startid") or "").lstrip("#")
        eid_t = (tie.get("endid") or "").lstrip("#")
        if sid_t and eid_t:
            existing_tie_pairs.add((sid_t, eid_t))
        a, b = id_info.get(sid_t), id_info.get(eid_t)
        if a and b and (a["pname"] != b["pname"] or a["oct"] != b["oct"]):
            prog_hints.append({
                "m": a["m"],
                "measure_index": a["measure_index"],
                "sys": sys_of_midx.get(a["measure_index"], 0),
                "staff": a["st"],
                "kind": "tie_pitch_mismatch",
                "ids": [x for x in (tie.get(XML_ID), sid_t, eid_t) if x],
                "detail": f"tie {a['pname']}{a['oct']}#{sid_t} -> {b['pname']}{b['oct']}#{eid_t}",
            })

    # Cross-page & cross-system same-pitch tie candidates
    for i in range(len(systems) - 1):
        s1, s2 = systems[i], systems[i + 1]
        m1_rec, m2_rec = s1["measures"][-1], s2["measures"][0]
        is_page_break = m1_rec["facs_surface_id"] != m2_rec["facs_surface_id"] or s1["page_index"] != s2["page_index"]
        kind = "cross_page_tie_candidate" if is_page_break else "cross_sys_tie_candidate"
        for sn in roles:
            e1 = all_meas_staff_evs.get((m1_rec["measure_index"], sn), [])
            e2 = all_meas_staff_evs.get((m2_rec["measure_index"], sn), [])
            if not e1 or not e2:
                continue
            last_ev, first_ev = e1[-1], e2[0]
            if last_ev[1] not in ("note", "chord") or first_ev[1] not in ("note", "chord"):
                continue
            p1 = {po: nid for po, nid in last_ev[10]}
            p2 = {po: nid for po, nid in first_ev[10]}
            for po in sorted(set(p1) & set(p2)):
                id1, id2 = p1[po], p2[po]
                if (id1, id2) not in existing_tie_pairs:
                    pitch_lbl = f"{po[0].upper()}{po[1]}"
                    detail = (
                        f"{'CROSS-PAGE' if is_page_break else 'cross-system'} same-pitch boundary "
                        f"m.{m1_rec['measure_n']}(#{id1}) -> m.{m2_rec['measure_n']}(#{id2}) "
                        f"pitch {pitch_lbl} with no <tie>"
                    )
                    prog_hints.append({
                        "m": m1_rec["measure"],
                        "measure_index": m1_rec["measure_index"],
                        "sys": s1["sys_index"],
                        "staff": sn,
                        "kind": kind,
                        "ids": [id1, id2],
                        "detail": detail,
                    })
                    if is_page_break:
                        prog_hints.append({
                            "m": m2_rec["measure"],
                            "measure_index": m2_rec["measure_index"],
                            "sys": s2["sys_index"],
                            "staff": sn,
                            "kind": kind,
                            "ids": [id1, id2],
                            "detail": detail,
                        })

    if lint_csv is not None:
        lp = Path(lint_csv)
        if lp.is_file():
            with lp.open(encoding="utf-8") as fh:
                for row in csv.DictReader(fh):
                    if lint_work and row.get("work") and row.get("work") != lint_work:
                        continue
                    raw_m = (row.get("measure") or row.get("measure_n") or "").strip()
                    m_val: int | str = int(raw_m) if unique_int_ns and raw_m.isdigit() else raw_m
                    ids = [x.strip() for x in (row.get("xml_ids") or row.get("xml_id") or "").split(",") if x.strip()]
                    prog_hints.append({
                        "m": m_val,
                        "sys": sys_of_mkey.get(m_val, 0),
                        "staff": row.get("staff") or row.get("staff_n") or "",
                        "kind": f"lint_{row.get('check', 'item')}",
                        "ids": ids,
                        "detail": row.get("detail") or row.get("message") or "",
                    })

    for s in systems:
        ulys = [m["zone_box"][1] for m in s["measures"] if m["zone_box"]]
        if ulys and (max(ulys) - min(ulys) > 500):
            prog_hints.append({
                "m": s["measures"][0]["measure"],
                "measure_index": s["measures"][0]["measure_index"],
                "sys": s["sys_index"],
                "staff": "all",
                "kind": "system_zone_y_spread",
                "ids": [],
                "detail": f"sys {s['sys_index']} zone uly spread {min(ulys)}..{max(ulys)} (possible misplaced <sb> or zone)",
            })

    # Write digests
    for s in systems:
        m0, m1 = s["measures"][0]["measure_n"], s["measures"][-1]["measure_n"]
        title_name = work_name or mei_path.stem
        src_note = f" {s['source_id']}" if s.get("source_id") else ""
        header = (
            f"# {title_name} — System {s['sys_index']:02d} "
            f"(p.{s['page_label']}{src_note} sys {s['sys_on_page']}, mm. {m0}–{m1})\n"
            f"# Facsimile crop: systems/facs/sys_{s['sys_index']:02d}.jpg | "
            f"Verovio render: systems/vrv/sys_{s['sys_index']:02d}.png\n\n"
        )
        (work_dir / "digests" / f"sys_{s['sys_index']:02d}.txt").write_text(
            header + "\n".join(s["digest_lines"]), encoding="utf-8"
        )

    # Facsimile cropping — always opened via each measure's OWN facs_surface_id!
    if pages_meta:
        surf_images: dict[str, Image.Image] = {}
        try:
            for sid, pm in meta_by_surf.items():
                surf_images[sid] = Image.open(_open_page_image(pm, pages_root))

            for s in systems:
                by_surf_boxes: dict[str, list[list[int]]] = collections.defaultdict(list)
                for m in s["measures"]:
                    sid = m.get("facs_surface_id") or ""
                    if not m.get("zone_box") or sid not in meta_by_surf:
                        continue
                    pm = meta_by_surf[sid]
                    img = surf_images[sid]
                    iw, ih = img.size
                    sx = iw / (pm["graphic_w"] or iw)
                    sy = ih / (pm["graphic_h"] or ih)
                    ulx, uly, lrx, lry = m["zone_box"]
                    mx0 = max(0, int((ulx - 160) * sx))
                    my0 = max(0, int((uly - 200) * sy))
                    mx1 = min(iw, int((lrx + 160) * sx))
                    my1 = min(ih, int((lry + 200) * sy))
                    mrel = f"measures/facs/{m['crop_stem']}.jpg"
                    img.crop((mx0, my0, mx1, my1)).convert("RGB").save(work_dir / mrel, quality=92)
                    m["facs_measure_crop"] = mrel
                    by_surf_boxes[sid].append(m["zone_box"])

                if by_surf_boxes:
                    sys_parts: list[Image.Image] = []
                    for sid, boxes in by_surf_boxes.items():
                        pm = meta_by_surf[sid]
                        img = surf_images[sid]
                        iw, ih = img.size
                        sx = iw / (pm["graphic_w"] or iw)
                        sy = ih / (pm["graphic_h"] or ih)
                        x0 = max(0, int((min(b[0] for b in boxes) - 750) * sx))
                        y0 = max(0, int((min(b[1] for b in boxes) - 240) * sy))
                        x1 = min(iw, int((max(b[2] for b in boxes) + 160) * sx))
                        y1 = min(ih, int((max(b[3] for b in boxes) + 240) * sy))
                        sys_parts.append(img.crop((x0, y0, x1, y1)).convert("RGB"))
                    sys_crop = stitch_images(sys_parts) if len(sys_parts) > 1 else sys_parts[0]
                    if sys_crop.width > 2600:
                        nh = round(sys_crop.height * (2600 / sys_crop.width))
                        sys_crop = sys_crop.resize((2600, nh), Image.Resampling.LANCZOS)
                    rel = f"systems/facs/sys_{s['sys_index']:02d}.jpg"
                    sys_crop.save(work_dir / rel, quality=92)
                    s["facs_sys_crop"] = rel
        finally:
            for im in surf_images.values():
                im.close()

    # Verovio rendering (mdivAll=True so multi-movement scores render completely!)
    vrv_opts = {**COLLATION_VEROVIO_OPTIONS, **(verovio_options or {})}
    verovio.enableLog(verovio.LOG_ERROR)
    tk = verovio.toolkit()
    tk.setOptions(vrv_opts)
    if not tk.loadFile(str(mei_path)):
        raise ValueError(f"Verovio could not load {mei_path}")
    n_pages = tk.getPageCount()

    svg_info: dict[int, SvgPageBoxes] = {}
    render_jobs: list[tuple[int, str, Path]] = []
    for pidx in range(1, n_pages + 1):
        svg_str = patch_svg_fonts(tk.renderToSVG(pidx))
        svg_path = work_dir / "pages_vrv" / f"p{pidx:02d}.svg"
        png_path = work_dir / "pages_vrv" / f"p{pidx:02d}.png"
        svg_path.write_text(svg_str, encoding="utf-8")
        svg_info[pidx] = parse_svg_page_boxes(
            svg_str.encode("utf-8"),
            staff_n_by_id,
            measure_staff_ns=measure_staff_ns,
            fallback_staff_ns=fallback_staff_ns,
        )
        render_jobs.append((pidx, svg_str, png_path))

    def _raster_job(item: tuple[int, str, Path]) -> int:
        pidx, svg_str, png_path = item
        png_path.write_bytes(rasterize_svg(svg_str, width=page_raster_width))
        return pidx

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        list(pool.map(_raster_job, render_jobs))

    # Map every rendered <g class='measure'> across all Verovio pages back to manifest measures!
    rendered_by_id: dict[str, tuple[int, Any]] = {}
    rendered_flat: list[tuple[int, Any]] = []
    for pidx in range(1, n_pages + 1):
        for rm in svg_info[pidx].ordered_measures:
            rendered_flat.append((pidx, rm))
            if rm.svg_id and rm.svg_id not in rendered_by_id:
                rendered_by_id[rm.svg_id] = (pidx, rm)

    missing_rendered: list[str] = []
    for idx_zero, m in enumerate(measures_info):
        mid = m["measure_id"]
        if mid:
            # Explicit xml:id MUST match exactly — never steal a neighbor's render if Verovio skipped this bar
            hit = rendered_by_id.get(mid)
        else:
            hit = rendered_flat[idx_zero] if len(rendered_flat) == len(measures_info) else None
        if hit is None:
            missing_rendered.append(f"m.{m['measure_n']} (#{mid or m['measure_index']})")
            continue
        vrv_pidx, rm = hit
        m["vrv_page_index"] = vrv_pidx
        m["vrv_sys_on_page"] = rm.sys_on_page
        m["vrv_svg_id"] = rm.svg_id
        m["vrv_page_measure_ord"] = rm.page_measure_ord
        m["rendered_staves"] = rm.rendered_staves

    if missing_rendered:
        raise ValueError(
            f"Verovio did not render {len(missing_rendered)} measure(s) from {mei_path.name}: "
            f"{', '.join(missing_rendered[:6])}"
        )

    # Slice Verovio measure & system crops using each measure's ACTUAL rendered vrv_page_index!
    vrv_pngs = {pidx: Image.open(work_dir / "pages_vrv" / f"p{pidx:02d}.png") for pidx in range(1, n_pages + 1)}
    try:
        for m in measures_info:
            vp = m["vrv_page_index"]
            pb = svg_info[vp]
            rm = pb.ordered_measures[m["vrv_page_measure_ord"]]
            png = vrv_pngs[vp]
            pw, ph = png.size
            sx, sy = pw / pb.vb_w, ph / pb.vb_h
            mb = rm.measure_box
            msb = rm.system_box or mb
            mx0 = max(0, int((mb[0] - 450) * sx))
            my0 = max(0, int((msb[1] - 550) * sy))
            mx1 = min(pw, int((mb[2] + 450) * sx))
            my1 = min(ph, int((msb[3] + 850) * sy))
            mrel = f"measures/vrv/{m['crop_stem']}.png"
            png.crop((mx0, my0, mx1, my1)).save(work_dir / mrel)
            m["vrv_measure_crop"] = mrel

        for s in systems:
            # Group system's measures by their actual (vrv_page_index, vrv_sys_on_page)
            parts: list[Image.Image] = []
            staves_union: set[int] = set()
            grouped: list[tuple[int, int, list[dict]]] = []
            for m in s["measures"]:
                staves_union.update(m.get("rendered_staves") or ())
                key_ps = (m["vrv_page_index"], m["vrv_sys_on_page"])
                if not grouped or (grouped[-1][0], grouped[-1][1]) != key_ps:
                    grouped.append((key_ps[0], key_ps[1], [m]))
                else:
                    grouped[-1][2].append(m)
            s["rendered_staves"] = sorted(staves_union)
            for vp, vsys, grp in grouped:
                pb = svg_info[vp]
                png = vrv_pngs[vp]
                pw, ph = png.size
                sx, sy = pw / pb.vb_w, ph / pb.vb_h
                rms = [pb.ordered_measures[m["vrv_page_measure_ord"]] for m in grp]
                mbs = [rm.measure_box for rm in rms]
                sb = rms[0].system_box or mbs[0]
                x0 = max(0, int((min(b[0] for b in mbs) - 500) * sx))
                y0 = max(0, int((sb[1] - 650) * sy))
                x1 = min(pw, int((max(b[2] for b in mbs) + 550) * sx))
                y1 = min(ph, int((sb[3] + 850) * sy))
                if vp == 1 and vsys == 1 and len(grouped) == 1:
                    x0 = 0
                parts.append(png.crop((x0, y0, x1, y1)).convert("RGB"))
            if parts:
                crop = stitch_images(parts) if len(parts) > 1 else parts[0]
                rel = f"systems/vrv/sys_{s['sys_index']:02d}.png"
                crop.save(work_dir / rel)
                s["vrv_sys_crop"] = rel
    finally:
        for im in vrv_pngs.values():
            im.close()

    manifest_systems = []
    for s in systems:
        sc = {k: v for k, v in s.items() if k != "digest_lines"}
        sc["digest"] = f"digests/sys_{s['sys_index']:02d}.txt"
        manifest_systems.append(sc)

    manifest = {
        "version": 1,
        "work": work_name or mei_path.stem,
        "mei": str(mei_path),
        "baseline_sha256": baseline_sha256,
        "pages_dir": str(pages_root) if pages_root else None,
        "unique_int_measures": unique_int_ns,
        "staff_roles": roles,
        "verovio_options": vrv_opts,
        "total_pages": n_pages,
        "total_systems": len(manifest_systems),
        "total_measures": len(measures_info),
        "systems": manifest_systems,
    }
    (work_dir / "prog_hints.json").write_text(
        json.dumps(prog_hints, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    (work_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return {
        "work": manifest["work"],
        "baseline_sha256": baseline_sha256,
        "total_pages": n_pages,
        "total_systems": len(manifest_systems),
        "total_measures": len(measures_info),
        "hints": len(prog_hints),
        "hint_counts": dict(collections.Counter(h["kind"] for h in prog_hints)),
    }
