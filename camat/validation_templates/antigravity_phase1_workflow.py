"""Thin Antigravity run_workflow adapter: Phase 1 measure-by-measure visual collation.

Args:
  run_dir: str (required — path relative to workspace root, e.g. 'validation/runs/work-pass')
  templates_dir: str (optional — directory containing phase1_audit_prompt.md & schemas/)
  conventions_file: str (optional — plain-text/Markdown edition conventions block)
  negative_rules_file: str (optional — extra DO NOT REPORT bullets)
  start: int (1-based first sys_index, default 1)
  end: int (1-based last sys_index inclusive, default all systems)
  batch_size: int (concurrent agents per wave, default 10)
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
AUDIT_DIR.mkdir(parents=True, exist_ok=True)

manifest = json.loads((WORK / "manifest.json").read_text(encoding="utf-8"))
hints_all = json.loads((WORK / "prog_hints.json").read_text(encoding="utf-8"))
schema = json.loads((TPL_DIR / "schemas" / "collation-phase1.schema.json").read_text(encoding="utf-8"))
prompt_tpl = (TPL_DIR / "phase1_audit_prompt.md").read_text(encoding="utf-8")

conventions_txt = "(none specified — preserve the source print faithfully)"
if args.get("conventions_file"):
    cf = ROOT / args["conventions_file"]
    if cf.is_file():
        conventions_txt = cf.read_text(encoding="utf-8").strip()

neg_txt = ""
if args.get("negative_rules_file"):
    nf = ROOT / args["negative_rules_file"]
    if nf.is_file():
        neg_txt = "\n" + nf.read_text(encoding="utf-8").strip()

hints_by_sys = {}
for h in hints_all:
    hints_by_sys.setdefault(int(h.get("sys", 0)), []).append(h)

staff_roles = manifest.get("staff_roles", {})
ordered_staves = sorted(staff_roles, key=lambda k: (int(k) if str(k).isdigit() else 999, str(k)))
staff_order_txt = " | ".join(f"{n} {staff_roles[n]}" for n in ordered_staves)

all_sys_indices = [int(s["sys_index"]) for s in manifest.get("systems", [])]
start_idx = int(args["start"]) if args.get("start") is not None else (min(all_sys_indices) if all_sys_indices else 1)
end_idx = int(args["end"]) if args.get("end") is not None else (max(all_sys_indices) if all_sys_indices else 0)
batch_size = int(args.get("batch_size", 10))
model_tier = str(args.get("model", "pro"))
SCHEMA_SHA = hashlib.sha256((TPL_DIR / "schemas" / "collation-phase1.schema.json").read_bytes()).hexdigest()


def _file_sha(rel_path):
    if not rel_path:
        return ""
    p = WORK / rel_path
    return hashlib.sha256(p.read_bytes()).hexdigest()[:16] if p.is_file() else "MISSING"


def build_prompt(s):
    idx = int(s["sys_index"])
    ms = [m["measure"] for m in s["measures"]]
    meas_lines = "\n".join(
        f"  - m.{m['measure_n']}: FACS={WORK / m['facs_measure_crop']} | VRV={WORK / m['vrv_measure_crop']}"
        if m.get("facs_measure_crop")
        else f"  - m.{m['measure_n']}: VRV={WORK / m['vrv_measure_crop']}"
        for m in s["measures"]
    )
    rendered = s.get("rendered_staves") or [int(k) for k in ordered_staves if str(k).isdigit()]
    condensed_note = ""
    if len(ordered_staves) > 0 and len(rendered) < len(ordered_staves):
        all_nums = [int(k) for k in ordered_staves if str(k).isdigit()]
        tacet = [n for n in all_nums if n not in rendered]
        condensed_note = (
            f"\nCONDENSED SYSTEM: Verovio renders {len(rendered)} active staves: {rendered}. "
            f"Omitted tacet staves: {tacet}. Verify those tacet staves are also silent in the facsimile."
        )
    shints = hints_by_sys.get(idx, [])
    hints_block = (
        "\n".join(
            f"  - m.{h['m']} st.{h['staff']} [{h['kind']}] ids={h.get('ids', [])}: {h['detail']}"
            for h in shints
        )
        if shints
        else "  (none)"
    )
    return prompt_tpl.format(
        work=manifest.get("work", "work"),
        sys_index_pad=f"{idx:02d}",
        page_label=s.get("page_label", s["page_index"]),
        source_note=(f", {s['source_id']}" if s.get("source_id") else ""),
        sys_on_page=s.get("sys_on_page", 1),
        m_start=s["measures"][0]["measure_n"],
        m_end=s["measures"][-1]["measure_n"],
        measure_count=len(ms),
        measures_list=ms,
        facs_sys=str(WORK / s["facs_sys_crop"]) if s.get("facs_sys_crop") else "(none)",
        vrv_sys=str(WORK / s["vrv_sys_crop"]) if s.get("vrv_sys_crop") else "(none)",
        digest_path=str(WORK / s["digest"]),
        measure_crop_lines=meas_lines,
        staff_order=staff_order_txt or "(see digest)",
        condensed_note=condensed_note,
        hints_block=hints_block,
        conventions_block=conventions_txt,
        negative_rules_block=neg_txt,
    )


CACHE_KEYS_FILE = AUDIT_DIR / "phase1_cache_keys.json"
cache_keys = json.loads(CACHE_KEYS_FILE.read_text(encoding="utf-8")) if CACHE_KEYS_FILE.is_file() else {}


def _sys_cache_key(s):
    idx = int(s["sys_index"])
    evidence_hashes = {
        "facs_sys": _file_sha(s.get("facs_sys_crop")),
        "vrv_sys": _file_sha(s.get("vrv_sys_crop")),
        "digest": _file_sha(s.get("digest")),
        "measures": [
            {
                "ord": m.get("measure_index"),
                "facs": _file_sha(m.get("facs_measure_crop")),
                "vrv": _file_sha(m.get("vrv_measure_crop")),
            }
            for m in s.get("measures", [])
        ],
    }
    payload = {
        "baseline_sha256": manifest.get("baseline_sha256", ""),
        "schema_sha": SCHEMA_SHA,
        "model": model_tier,
        "sys_index": idx,
        "prompt_sha": hashlib.sha256(build_prompt(s).encode("utf-8")).hexdigest(),
        "evidence": evidence_hashes,
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()[:16]


async def audit_one(s):
    idx = int(s["sys_index"])
    key_name = f"sys_{idx:02d}.json"
    out_file = AUDIT_DIR / key_name
    try:
        res = await agent(
            build_prompt(s),
            schema=schema,
            role=f"Audit sys {idx:02d} (p.{s.get('page_label', s['page_index'])} m.{s['measures'][0]['measure_n']}-{s['measures'][-1]['measure_n']})",
            type_name="research",
            model=model_tier,
        )
        out_file.write_text(json.dumps(res, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        cache_keys[key_name] = _sys_cache_key(s)
        CACHE_KEYS_FILE.write_text(json.dumps(cache_keys, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        return {"ok": True, "sys_index": idx, "findings": len(res.get("findings", [])), "clean": len(res.get("clean_measures", []))}
    except Exception as exc:
        return {"ok": False, "sys_index": idx, "error": str(exc)}


target_systems = [s for s in manifest["systems"] if start_idx <= int(s["sys_index"]) <= end_idx]
todo = [
    s for s in target_systems
    if not (
        (AUDIT_DIR / f"sys_{int(s['sys_index']):02d}.json").exists()
        and cache_keys.get(f"sys_{int(s['sys_index']):02d}.json") == _sys_cache_key(s)
    )
]
cached = len(target_systems) - len(todo)
log(f"Phase 1 audit ({manifest.get('work')}): sys_{start_idx:02d}..sys_{end_idx:02d} ({len(target_systems)} total, {cached} cached, {len(todo)} to run)")

total_findings = 0
failed = []
for i in range(0, len(todo), batch_size):
    batch = todo[i : i + batch_size]
    phase(f"Systems {batch[0]['sys_index']:02d}–{batch[-1]['sys_index']:02d}")
    results = await parallel(batch, audit_one)
    for r in results:
        if r["ok"]:
            total_findings += r["findings"]
            log(f"  sys_{r['sys_index']:02d}: {r['findings']} findings, {r['clean']} clean")
        else:
            failed.append(r)
            log(f"  sys_{r['sys_index']:02d}: FAILED — {r['error']}")

print(json.dumps({"audited_now": len(todo) - len(failed), "failed": failed, "new_findings": total_findings, "cached_before": cached}))
