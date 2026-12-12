"""Thin Antigravity run_workflow adapter: Phase 2 independent adversarial verification.

Args:
  run_dir: str (required — path relative to workspace root)
  templates_dir: str (optional — directory containing phase2_verify_prompt.md & schemas/)
  conventions_file: str (optional — plain-text/Markdown edition conventions block)
  chunk_size: int (findings per verifier agent, default 6)
  batch_size: int (concurrent verifier agents per wave, default 10)
  model: str (Antigravity model tier, default 'pro')
"""
import hashlib
import json
from pathlib import Path

ROOT = Path(WORKSPACES[0])
WORK = ROOT / args["run_dir"]
TPL_DIR = Path(args.get("templates_dir", Path(__file__).resolve().parent))
if not TPL_DIR.is_absolute():
    TPL_DIR = ROOT / TPL_DIR

AUDIT_DIR = WORK / "audit"
VER_DIR = AUDIT_DIR / "verified_chunks"
VER_DIR.mkdir(parents=True, exist_ok=True)

manifest = json.loads((WORK / "manifest.json").read_text(encoding="utf-8"))
combined = json.loads((AUDIT_DIR / "phase1_combined.json").read_text(encoding="utf-8"))
schema = json.loads((TPL_DIR / "schemas" / "collation-phase2.schema.json").read_text(encoding="utf-8"))
prompt_tpl = (TPL_DIR / "phase2_verify_prompt.md").read_text(encoding="utf-8")

conventions_txt = ""
if args.get("conventions_file"):
    cf = ROOT / args["conventions_file"]
    if cf.is_file():
        conventions_txt = "\nACTIVE EDITION CONVENTIONS:\n" + cf.read_text(encoding="utf-8").strip()

candidates = combined.get("candidates", [])
chunk_size = int(args.get("chunk_size", 6))
batch_size = int(args.get("batch_size", 10))
model_tier = str(args.get("model", "pro"))
SCHEMA_SHA = hashlib.sha256((TPL_DIR / "schemas" / "collation-phase2.schema.json").read_bytes()).hexdigest()
all_ms = [m for s in manifest["systems"] for m in s["measures"]]
by_ord = {int(m["measure_index"]): m for m in all_ms}
by_id = {m["measure_id"]: m for m in all_ms if m.get("measure_id")}
by_m = {str(m["measure"]): m for m in all_ms}


def _file_sha(rel_path):
    if not rel_path:
        return ""
    p = WORK / rel_path
    return hashlib.sha256(p.read_bytes()).hexdigest()[:16] if p.is_file() else "MISSING"


def build_prompt(cidx, chunk):
    blocks = []
    for c in chunk:
        m_str = str(c["measure"])
        m_rec = (
            by_ord.get(int(c["measure_index"]))
            if c.get("measure_index") is not None
            else (by_id.get(c.get("measure_id") or "") or by_m.get(m_str, {}))
        ) or {}
        full_facs = (WORK / m_rec["facs_measure_crop"]) if m_rec.get("facs_measure_crop") else "(none)"
        blocks.append(
            f"### {c['fid']} — m.{m_str} (p.{c.get('page_label', '?')}, {c.get('meter', '')}), "
            f"st.{c.get('staff', '')} [{c.get('category')} / {c.get('severity')}]\n"
            f"  - Zoomed facsimile crop: {WORK / c['zoom_facs'] if c.get('zoom_facs') else '(none)'}\n"
            f"  - Zoomed Verovio crop (red): {WORK / c['zoom_vrv'] if c.get('zoom_vrv') else '(none)'}\n"
            f"  - Full measure facsimile crop: {full_facs}\n"
            f"  - Raw MEI XML: {WORK / c['xml_ctx']}\n"
            f"  - Phase-1 claim:\n"
            f"      xml_ids: {c.get('xml_ids', [])} (invalid_ids: {c.get('invalid_xml_ids', [])})\n"
            f"      print_reading: {c.get('print_reading', '')}\n"
            f"      mei_reading: {c.get('mei_reading', '')}\n"
            f"      proposed_fix: {c.get('proposed_fix', '')}\n"
        )
    return prompt_tpl.format(
        work=manifest.get("work", "work"),
        chunk_index_pad=f"{cidx:02d}",
        finding_count=len(chunk),
        conventions_block=conventions_txt,
        findings_block="\n".join(blocks),
        fid_list=[c["fid"] for c in chunk],
    )


CACHE_KEYS_FILE = VER_DIR / "phase2_cache_keys.json"
cache_keys = json.loads(CACHE_KEYS_FILE.read_text(encoding="utf-8")) if CACHE_KEYS_FILE.is_file() else {}


def _chunk_cache_key(cidx, ch):
    evidence_hashes = []
    for c in ch:
        m_str = str(c["measure"])
        m_rec = (
            by_ord.get(int(c["measure_index"]))
            if c.get("measure_index") is not None
            else (by_id.get(c.get("measure_id") or "") or by_m.get(m_str, {}))
        ) or {}
        evidence_hashes.append({
            "fid": c.get("fid"),
            "zoom_facs": _file_sha(c.get("zoom_facs")),
            "zoom_vrv": _file_sha(c.get("zoom_vrv")),
            "full_facs": _file_sha(m_rec.get("facs_measure_crop")),
            "xml_ctx": _file_sha(c.get("xml_ctx")),
        })
    payload = {
        "baseline_sha256": manifest.get("baseline_sha256", ""),
        "schema_sha": SCHEMA_SHA,
        "model": model_tier,
        "prompt_sha": hashlib.sha256(build_prompt(cidx, ch).encode("utf-8")).hexdigest(),
        "evidence": evidence_hashes,
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]


chunks = [candidates[i : i + chunk_size] for i in range(0, len(candidates), chunk_size)]
todo = [
    (i + 1, ch) for i, ch in enumerate(chunks)
    if not (
        (VER_DIR / f"chunk_{i + 1:02d}.json").exists()
        and cache_keys.get(f"chunk_{i + 1:02d}.json") == _chunk_cache_key(i + 1, ch)
    )
]
log(f"Phase 2 verification ({manifest.get('work')}): {len(candidates)} findings in {len(chunks)} chunks ({len(chunks) - len(todo)} cached, {len(todo)} to run)")


async def verify_chunk(pair):
    cidx, ch = pair
    key_name = f"chunk_{cidx:02d}.json"
    out_file = VER_DIR / key_name
    fids = [c["fid"] for c in ch]
    try:
        res = await agent(
            build_prompt(cidx, ch),
            schema=schema,
            role=f"Verify {fids[0]}–{fids[-1]} ({len(ch)})",
            type_name="research",
            model=model_tier,
        )
        out_file.write_text(json.dumps(res, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        cache_keys[key_name] = _chunk_cache_key(cidx, ch)
        CACHE_KEYS_FILE.write_text(json.dumps(cache_keys, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        vc = {}
        for v in res.get("verdicts", []):
            vc[v["verdict"]] = vc.get(v["verdict"], 0) + 1
        return {"ok": True, "chunk": cidx, "counts": vc}
    except Exception as exc:
        return {"ok": False, "chunk": cidx, "error": str(exc)}


failed = []
for i in range(0, len(todo), batch_size):
    batch = todo[i : i + batch_size]
    phase(f"Verify chunks {batch[0][0]:02d}–{batch[-1][0]:02d}")
    results = await parallel(batch, verify_chunk)
    for r in results:
        if r["ok"]:
            log(f"  chunk_{r['chunk']:02d}: {r['counts']}")
        else:
            failed.append(r)
            log(f"  chunk_{r['chunk']:02d}: FAILED — {r['error']}")

all_verdicts = {}
for i in range(1, len(chunks) + 1):
    cf = VER_DIR / f"chunk_{i:02d}.json"
    if cf.exists():
        data = json.loads(cf.read_text(encoding="utf-8"))
        for v in data.get("verdicts", []):
            all_verdicts[v["fid"]] = v

merged = []
counts = {"confirmed": 0, "revised": 0, "false_positive": 0, "missing": 0}
for c in candidates:
    v = all_verdicts.get(c["fid"])
    if v:
        counts[v["verdict"]] = counts.get(v["verdict"], 0) + 1
        merged.append({**c, "verification": v})
    else:
        counts["missing"] += 1
        merged.append({**c, "verification": None})

(AUDIT_DIR / "phase2_verified.json").write_text(
    json.dumps({"counts": counts, "failed_chunks": failed, "items": merged}, indent=2, ensure_ascii=False) + "\n",
    encoding="utf-8",
)
print(json.dumps({"counts": counts, "failed_chunks": failed}))
