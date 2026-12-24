"""End-to-end and unit tests for camat.collation (camat-collate CLI & library)."""
from __future__ import annotations

import json
from pathlib import Path
import shutil

from PIL import Image, ImageDraw
import pytest

from camat.collation import (
    PatchError,
    apply_marks,
    apply_proposals,
    build_collation_review,
    init_validation_templates,
    load_proposals,
    parse_marks,
    partition_disjoint_proposals,
    prepare_phase2,
    prepare_run,
    render_previews,
    zoom_measures,
)
from camat.collation import cli as collate_cli
from camat.collation.patches import sha256_file
from camat.collation.templates import SCHEMA_FILES, STAMP_FILE, TEMPLATE_FILES
from camat import review_page as rp


REPO = Path(__file__).resolve().parents[1]


def _make_page_image(path: Path, size: tuple[int, int] = (1200, 900)) -> Path:
    img = Image.new("RGB", size, (250, 248, 240))
    draw = ImageDraw.Draw(img)
    for y in (180, 200, 220, 240, 260, 520, 540, 560, 580, 600):
        draw.line([(80, y), (1120, y)], fill=(40, 40, 40), width=2)
    img.save(path, quality=92)
    return path


def _synthetic_mei(*, remote_target: bool = False, n_staves: int = 2) -> str:
    """Two-page, two-system MEI with rich programmatic hint triggers."""
    g1 = (
        "https://images.example.org/iiif/2/p0001/full/1200,/0/default.jpg"
        if remote_target
        else "page1.jpg"
    )
    g2 = (
        "https://images.example.org/iiif/2/p0002/full/1200,/0/default.jpg"
        if remote_target
        else "page2.jpg"
    )
    staff_defs = []
    for s in range(1, n_staves + 1):
        clef_shape, clef_line = ("F", "4") if s == n_staves else ("G", "2")
        staff_defs.append(
            f'                  <staffDef n="{s}" lines="5" label="Part {s}">\n'
            f'                     <clef shape="{clef_shape}" line="{clef_line}"/>\n'
            f'                     <keySig sig="1s"/>\n'
            f'                     <meterSig count="4" unit="4"/>\n'
            f"                  </staffDef>"
        )
    extra_staves_m1 = "".join(
        f'\n                     <staff n="{s}" xml:id="m1_s{s}"><layer n="1">'
        f'<mRest xml:id="m1_s{s}_mr"/></layer></staff>'
        for s in range(3, n_staves + 1)
    )
    extra_staves_m2 = "".join(
        f'\n                     <staff n="{s}" xml:id="m2_s{s}"><layer n="1">'
        f'<mRest xml:id="m2_s{s}_mr"/></layer></staff>'
        for s in range(3, n_staves + 1)
    )
    extra_staves_m3 = "".join(
        f'\n                     <staff n="{s}" xml:id="m3_s{s}"><layer n="1">'
        f'<mRest xml:id="m3_s{s}_mr"/></layer></staff>'
        for s in range(3, n_staves + 1)
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<mei xmlns="http://www.music-encoding.org/ns/mei" meiversion="5.1">\n'
        "   <meiHead>\n"
        "      <fileDesc>\n"
        "         <titleStmt>\n"
        "            <title>Synthetic Collation Test</title>\n"
        '            <respStmt><persName xml:id="resp.editor">Test Editor</persName></respStmt>\n'
        "         </titleStmt>\n"
        '         <pubStmt><date isodate="2026-12-01" type="last-updated">2026-12-01</date></pubStmt>\n'
        "      </fileDesc>\n"
        "      <revisionDesc>\n"
        '         <change isodate="2026-12-01"><changeDesc><p>Initial.</p></changeDesc></change>\n'
        "      </revisionDesc>\n"
        "   </meiHead>\n"
        "   <music>\n"
        "      <facsimile>\n"
        '         <surface xml:id="surf_1">\n'
        f'            <graphic target="{g1}" width="1200" height="900"/>\n'
        '            <zone xml:id="z_m1" ulx="120" uly="140" lrx="560" lry="340"/>\n'
        '            <zone xml:id="z_m2" ulx="560" uly="140" lrx="1040" lry="340"/>\n'
        "         </surface>\n"
        '         <surface xml:id="surf_2">\n'
        f'            <graphic target="{g2}" width="1200" height="900"/>\n'
        '            <zone xml:id="z_m3" ulx="120" uly="140" lrx="600" lry="340"/>\n'
        "         </surface>\n"
        "      </facsimile>\n"
        "      <body>\n"
        "         <mdiv>\n"
        "            <score>\n"
        "               <scoreDef>\n"
        "                  <staffGrp>\n"
        + "\n".join(staff_defs)
        + "\n"
        "                  </staffGrp>\n"
        "               </scoreDef>\n"
        "               <section>\n"
        '                  <pb n="1" facs="#surf_1"/>\n'
        '                  <measure xml:id="m1" n="1" facs="#z_m1" right="dbl">\n'
        '                     <staff n="1" xml:id="m1_s1">\n'
        '                        <layer n="1">\n'
        '                           <note xml:id="n1_gr" pname="a" oct="4" dur="8" grace="acc" stem.mod="1slash"/>\n'
        '                           <note xml:id="n1_1" pname="g" oct="4" dur="4"/>\n'
        '                           <note xml:id="n1_2" pname="a" oct="4" dur="4"/>\n'
        '                           <note xml:id="n1_3" pname="b" oct="4" dur="4"/>\n'
        '                           <note xml:id="n1_4" pname="c" oct="5" dur="4"/>\n'
        "                        </layer>\n"
        "                     </staff>\n"
        '                     <staff n="2" xml:id="m1_s2">\n'
        '                        <layer n="1">\n'
        '                           <note xml:id="n1_b1" pname="g" oct="3" dur="2"/>\n'
        '                           <note xml:id="n1_b2" pname="d" oct="3" dur="2"/>\n'
        "                        </layer>\n"
        f"                     </staff>{extra_staves_m1}\n"
        '                     <harm xml:id="h1" staff="2" tstamp="3"><fb><f>6</f></fb></harm>\n'
        '                     <dynam xml:id="d1" staff="2" startid="#n1_1">8pp)</dynam>\n'
        "                  </measure>\n"
        '                  <measure xml:id="m2" n="2" facs="#z_m2">\n'
        '                     <staff n="1" xml:id="m2_s1">\n'
        '                        <layer n="1">\n'
        '                           <note xml:id="n2_1" pname="d" oct="5" dur="2"/>\n'
        '                           <note xml:id="n2_2" pname="g" oct="4" dur="2"/>\n'
        "                        </layer>\n"
        "                     </staff>\n"
        '                     <staff n="2" xml:id="m2_s2">\n'
        '                        <layer n="1">\n'
        '                           <note xml:id="n2_b1" pname="g" oct="3" dur="1"/>\n'
        "                        </layer>\n"
        f"                     </staff>{extra_staves_m2}\n"
        '                     <arpeg xml:id="arp_m2" staff="1" plist="#n2_1"/>\n'
        "                  </measure>\n"
        '                  <pb n="2" facs="#surf_2"/>\n'
        '                  <measure xml:id="m3" n="3" facs="#z_m3" right="end">\n'
        '                     <staff n="1" xml:id="m3_s1">\n'
        '                        <layer n="1">\n'
        '                           <note xml:id="n3_1" pname="g" oct="4" dur="1"/>\n'
        "                        </layer>\n"
        "                     </staff>\n"
        '                     <staff n="2" xml:id="m3_s2">\n'
        '                        <layer n="1">\n'
        '                           <clef xml:id="cl3" shape="C" line="4"/>\n'
        '                           <note xml:id="n3_b1" pname="g" oct="3" dur="1"/>\n'
        "                        </layer>\n"
        f"                     </staff>{extra_staves_m3}\n"
        "                  </measure>\n"
        '                  <annot xml:id="ed.note" type="editorial" plist="#n1_1">Note.</annot>\n'
        "               </section>\n"
        "            </score>\n"
        "         </mdiv>\n"
        "      </body>\n"
        "   </music>\n"
        "</mei>\n"
    )


@pytest.fixture
def fixture_mei(tmp_path: Path) -> Path:
    ed = tmp_path / "edition"
    ed.mkdir()
    _make_page_image(ed / "page1.jpg")
    _make_page_image(ed / "page2.jpg")
    mei_path = ed / "demo.mei"
    mei_path.write_text(_synthetic_mei(), encoding="utf-8")
    return mei_path


# --- 1. Declarative patch engine tests ---

def test_patches_edits_guards_append_document_scope_and_batching(fixture_mei: Path):
    text = fixture_mei.read_text(encoding="utf-8")
    sha = sha256_file(fixture_mei)
    reg = load_proposals({
        "version": 1,
        "baseline_sha256": sha,
        "proposals": [
            {
                "fid": "F001",
                "measures": [1],
                "summary": "Fix pitch G4 to F#4 and update editorial plist.",
                "highlight_ids": ["n1_1"],
                "guards": ['<note xml:id="n1_2" pname="a" oct="4" dur="4"/>'],
                "edits": [
                    {
                        "before": '<note xml:id="n1_1" pname="g" oct="4" dur="4"/>',
                        "after": '<note xml:id="n1_1" pname="f" oct="4" dur="4" accid.ges="s"/>',
                    },
                    {
                        "before": '<annot xml:id="ed.note" type="editorial" plist="#n1_1">Note.</annot>',
                        "after": '<annot xml:id="ed.note" type="editorial" plist="#n1_1 #n1_2">Note.</annot>',
                        "scope": "document",
                    },
                ],
            },
            {
                "fid": "F002",
                "measures": [1],
                "summary": "Append slur in m.1.",
                "highlight_ids": ["demo.m1.s1.slur"],
                "append": {
                    "measure_open": '<measure xml:id="m1" n="1" facs="#z_m1" right="dbl">',
                    "xml": '<slur xml:id="demo.m1.s1.slur" staff="1" startid="#n1_2" endid="#n1_3"/>',
                },
            },
            {
                "fid": "F003",
                "measures": ["#m2"],
                "summary": "Remove hidden arpeg.",
                "highlight_ids": [],
                "visual_expected": False,
                "edits": [
                    {
                        "before": '<arpeg xml:id="arp_m2" staff="1" plist="#n2_1"/>',
                        "after": "",
                    }
                ],
            },
        ],
    })
    # F001 has scope="document" -> MUST get its own singleton batch; F002 (m.1) and F003 (#m2) pack together
    batches = partition_disjoint_proposals(reg)
    assert len(batches) == 2
    assert any(b == ["F001"] for b in batches)
    assert any("F002" in b and "F003" in b for b in batches)

    new_text, results = apply_proposals(text, reg)
    assert len(results) == 3
    assert 'pname="f" oct="4" dur="4" accid.ges="s"' in new_text
    assert 'xml:id="demo.m1.s1.slur"' in new_text
    assert 'arp_m2' not in new_text
    assert results[2]["deleted_ids"] == ["arp_m2"]
    assert results[2]["visual_expected"] is False
    assert "@@" in results[0]["xml_diff"]


def test_patches_reject_bad_sha_missing_highlight_duplicate_id_and_dangling_ref(fixture_mei: Path):
    text = fixture_mei.read_text(encoding="utf-8")
    sha = sha256_file(fixture_mei)

    # Wrong SHA
    bad_sha = load_proposals({"version": 1, "baseline_sha256": "0" * 64, "proposals": []})
    with pytest.raises(PatchError, match="SHA-256 mismatch"):
        apply_proposals(text, bad_sha)

    # Missing highlight_id after edit
    bad_hl = load_proposals({
        "version": 1,
        "baseline_sha256": sha,
        "proposals": [{
            "fid": "F1", "measures": [2], "summary": "Delete arpeg",
            "highlight_ids": ["arp_m2"],
            "edits": [{"before": '<arpeg xml:id="arp_m2" staff="1" plist="#n2_1"/>', "after": ""}],
        }],
    })
    with pytest.raises(PatchError, match="missing highlight xml:id"):
        apply_proposals(text, bad_hl)

    # Duplicate xml:id
    dup_id = load_proposals({
        "version": 1,
        "baseline_sha256": sha,
        "proposals": [{
            "fid": "F1", "measures": [2], "summary": "Dup id",
            "append": {
                "measure_open": '<measure xml:id="m2" n="2" facs="#z_m2">',
                "xml": '<dir xml:id="n2_1" staff="1" tstamp="1">x</dir>',
            },
        }],
    })
    with pytest.raises(PatchError, match="Invalid XML"):
        apply_proposals(text, dup_id)

    # Dangling #n1_1 reference (referenced by d1 and ed.note)
    dangling = load_proposals({
        "version": 1,
        "baseline_sha256": sha,
        "proposals": [{
            "fid": "F1", "measures": [1], "summary": "Delete referenced note",
            "edits": [{"before": '<note xml:id="n1_1" pname="g" oct="4" dur="4"/>', "after": ""}],
        }],
    })
    with pytest.raises(PatchError, match="Dangling local MEI reference.*#n1_1"):
        apply_proposals(text, dangling)


def test_patches_refuse_ambiguous_repeated_measure_n(fixture_mei: Path):
    text = fixture_mei.read_text(encoding="utf-8").replace('xml:id="m3" n="3"', 'xml:id="m3" n="1"')
    sha = sha256_file(fixture_mei)
    # Recompute sha for modified text
    from camat.collation.patches import sha256_bytes

    reg = load_proposals({
        "version": 1,
        "baseline_sha256": sha256_bytes(text.encode("utf-8")),
        "proposals": [{
            "fid": "F1", "measures": [1], "summary": "Ambiguous n=1",
            "edits": [{"before": '<note xml:id="n1_1" pname="g" oct="4" dur="4"/>',
                       "after": '<note xml:id="n1_1" pname="a" oct="4" dur="4"/>'}],
        }],
    })
    with pytest.raises(PatchError, match="occurs 2 times; specify '#xml:id'"):
        apply_proposals(text, reg)
    # Using #m1 succeeds unambiguously
    reg_id = load_proposals({
        "version": 1,
        "baseline_sha256": sha256_bytes(text.encode("utf-8")),
        "proposals": [{
            "fid": "F1", "measures": ["#m1"], "summary": "Unambiguous #m1",
            "edits": [{"before": '<note xml:id="n1_1" pname="g" oct="4" dur="4"/>',
                       "after": '<note xml:id="n1_1" pname="a" oct="4" dur="4"/>'}],
        }],
    })
    new_text, _ = apply_proposals(text, reg_id)
    assert 'xml:id="n1_1" pname="a"' in new_text


# --- 2. Offline guard for remote IIIF ---

def test_prep_refuses_uncached_remote_iiif_without_fetch_pages(tmp_path: Path):
    mei_path = tmp_path / "remote.mei"
    mei_path.write_text(_synthetic_mei(remote_target=True), encoding="utf-8")
    with pytest.raises(RuntimeError, match="camat-collate fetch-pages"):
        prepare_run(mei_path, tmp_path / "run")


# --- 3. Full end-to-end offline collation pipeline ---

def test_full_collation_pipeline_prep_zoom_phase2_preview_review_apply(fixture_mei: Path, tmp_path: Path):
    run_dir = tmp_path / "demo-pass"

    # Step 1: prep
    prep_rep = prepare_run(fixture_mei, run_dir, work_name="demo_work", workers=2)
    assert prep_rep["total_pages"] == 2
    assert prep_rep["total_systems"] == 2
    assert prep_rep["total_measures"] == 3
    kinds = set(prep_rep["hint_counts"])
    assert {
        "grace_note", "barline_attr", "unusual_dynam", "fb_check",
        "staff_startid_mismatch", "inline_clef", "cross_page_tie_candidate",
    } <= kinds
    assert (run_dir / "manifest.json").is_file()
    assert (run_dir / "digests/sys_01.txt").is_file()
    assert (run_dir / "systems/facs/sys_01.jpg").is_file()
    assert (run_dir / "systems/vrv/sys_01.png").is_file()
    assert (run_dir / "measures/vrv/m001.png").is_file()

    # Step 2: ad-hoc cross-page zoom
    z_info = zoom_measures(run_dir, "2-3", out_prefix="review/crops/cross_2_3", highlight_ids=["n2_2", "n3_1"])
    assert Path(z_info["facs"]).is_file() and Path(z_info["vrv"]).is_file()

    # Step 3: Phase-1 outputs -> prepare-phase2
    (run_dir / "audit/sys_01.json").write_text(json.dumps({
        "sys_index": 1,
        "measures_checked": [1, 2],
        "clean_measures": [],
        "findings": [
            {
                "measure": 1, "staff": "1", "category": "pitch", "severity": "high",
                "xml_ids": ["n1_1"], "print_reading": "F#4", "mei_reading": "G4",
                "proposed_fix": "Change G4 to F#4.", "confidence": "high", "zoomed_checked": True,
            },
            {
                "measure": 1, "staff": "2", "category": "dynamic_text", "severity": "medium",
                "xml_ids": ["d1"], "print_reading": "p on staff 1", "mei_reading": "8pp) on staff 2",
                "proposed_fix": "Fix dynam text and staff.", "confidence": "high", "zoomed_checked": True,
            },
            {
                "measure": 2, "staff": "1", "category": "ornament", "severity": "low",
                "xml_ids": ["arp_m2"], "print_reading": "No arpeg", "mei_reading": "Single-note arpeg",
                "proposed_fix": "Delete arpeg.", "confidence": "high", "zoomed_checked": True,
            },
        ],
    }, indent=2), encoding="utf-8")
    (run_dir / "audit/sys_02.json").write_text(json.dumps({
        "sys_index": 2,
        "measures_checked": [3],
        "clean_measures": [3],
        "findings": [],
    }, indent=2), encoding="utf-8")

    p2_rep = prepare_phase2(run_dir, fid_prefix="F", workers=2)
    assert p2_rep["checked_measures_count"] == 3
    assert p2_rep["candidate_count"] == 3
    assert (run_dir / "audit/xml_ctx/F001.xml").is_file()
    assert (run_dir / "review/crops/F001_facs.jpg").is_file()
    assert (run_dir / "review/crops/F001_vrv.png").is_file()

    # Step 4: Phase-2 verdicts (confirm all 3)
    items = []
    for cand in p2_rep["candidates"]:
        items.append({
            **cand,
            "verification": {
                "fid": cand["fid"], "verdict": "confirmed", "category": cand["category"],
                "severity": cand["severity"], "verified_xml_ids": cand["xml_ids"],
                "verified_print_reading": cand["print_reading"],
                "verified_mei_reading": cand["mei_reading"],
                "verified_proposed_fix": cand["proposed_fix"],
                "verifier_note": "Verified on crop.", "confidence": "high",
            },
        })
    (run_dir / "audit/phase2_verified.json").write_text(
        json.dumps({"counts": {"confirmed": 3}, "items": items}, indent=2), encoding="utf-8"
    )

    # Step 5: Declarative proposals + isolated 3-pane preview (F001, F002, F003 all on Verovio p.1 -> 3 isolated batches)
    proposals_path = run_dir / "audit/proposals.json"
    proposals_path.write_text(json.dumps({
        "version": 1,
        "baseline_sha256": prep_rep["baseline_sha256"],
        "proposals": [
            {
                "fid": "F001", "measures": [1], "summary": "Change G4 to F#4.",
                "highlight_ids": ["n1_1"],
                "edits": [{
                    "before": '<note xml:id="n1_1" pname="g" oct="4" dur="4"/>',
                    "after": '<note xml:id="n1_1" pname="f" oct="4" dur="4" accid.ges="s"/>',
                }],
            },
            {
                "fid": "F002", "measures": [1], "summary": "Fix dynam text and staff.",
                "highlight_ids": ["d1"],
                "edits": [{
                    "before": '<dynam xml:id="d1" staff="2" startid="#n1_1">8pp)</dynam>',
                    "after": '<dynam xml:id="d1" staff="1" startid="#n1_1">p</dynam>',
                }],
            },
            {
                "fid": "F003", "measures": [2], "summary": "Delete hidden arpeg.",
                "highlight_ids": [], "visual_expected": False,
                "edits": [{
                    "before": '<arpeg xml:id="arp_m2" staff="1" plist="#n2_1"/>',
                    "after": "",
                }],
            },
        ],
    }, indent=2), encoding="utf-8")

    prev_rep = render_previews(run_dir, proposals_path, workers=2)
    assert prev_rep["rendered"] == 3
    assert prev_rep["batches"] == 3  # page-level isolation: m.1 and m.2 share Verovio p.1
    f1_prop = (run_dir / "audit" / prev_rep["items"]["F001"]["prop_path"]).resolve()
    assert f1_prop.is_file()
    assert f1_prop.name.startswith("F001_prop_") and f1_prop.name != "F001_prop.png"
    assert prev_rep["items"]["F001"]["changed_pixels"] > 0
    assert prev_rep["items"]["F003"]["deleted_ids"] == ["arp_m2"]
    assert prev_rep["items"]["F003"]["proposal_hash"]

    # Step 6: Build 3-pane review page (both via camat-collate review and camat-review-page --run)
    review_out = tmp_path / "review_html"
    rev_rep = build_collation_review(run_dir, review_out)
    assert rev_rep["version"] == 2
    assert rev_rep["encoding_findings"] == 3
    assert (review_out / "index.html").is_file()
    assert (review_out / "all_systems.html").is_file()
    html_text = (review_out / "index.html").read_text(encoding="utf-8")
    assert html_text.count('class="imgs three"') == 3
    assert "Proposed MEI (Verovio, change in green)" in html_text

    # Also test camat-review-page --run CLI shortcut
    cli_review_out = tmp_path / "review_cli"
    assert rp.main(["--run", str(run_dir), str(cli_review_out)]) == 0
    assert (cli_review_out / "index.html").is_file()

    # Step 7: Adjudicated marks -> dry-run + transactional apply (with proposal hash binding)
    h1 = prev_rep["items"]["F001"]["proposal_hash"]
    h2 = prev_rep["items"]["F002"]["proposal_hash"]
    h3 = prev_rep["items"]["F003"]["proposal_hash"]
    marks_path = run_dir / "marks.txt"
    marks_path.write_text(
        "demo_work measure-by-measure review:\n"
        f"- F001 (m.1 [pickup], pitch) [sha:{h1}]: apply\n"
        f"- F002 (m.1, dynamic_text) [sha:{h2}]: keep_mei | editor prefers keeping original for now\n"
        f"- F003 (m.2, ornament) [sha:{h3}]: apply\n",
        encoding="utf-8",
    )
    parsed = parse_marks(marks_path)
    assert parsed["F001"] == {"decision": "apply", "note": "", "sha": h1}
    assert parsed["F002"]["note"] == "editor prefers keeping original for now"

    dry = apply_marks(fixture_mei, proposals_path, marks_path, dry_run=True, require_proposal_hash=True, check_verovio=True)
    assert dry["applied_ids"] == ["F001", "F003"]
    assert dry["changed"] is True
    assert sha256_file(fixture_mei) == prep_rep["baseline_sha256"]  # untouched

    applied = apply_marks(
        fixture_mei,
        proposals_path,
        marks_path,
        dry_run=False,
        revision_note="Applied F001 and F003 after 3-pane visual review.",
        resp="#resp.editor",
        isodate="2026-12-12",
        update_last_updated=True,
        check_verovio=True,
        check_relaxng=(shutil.which("xmllint") is not None),
    )
    assert applied["applied_ids"] == ["F001", "F003"]
    assert applied["new_sha256"] != applied["old_sha256"]
    updated_text = fixture_mei.read_text(encoding="utf-8")
    assert 'xml:id="n1_1" pname="f" oct="4" dur="4" accid.ges="s"' in updated_text
    assert 'xml:id="d1" staff="2" startid="#n1_1">8pp)</dynam>' in updated_text  # kept!
    assert "arp_m2" not in updated_text
    assert 'isodate="2026-12-12" type="last-updated">2026-12-12</date>' in updated_text
    assert "Applied F001 and F003 after 3-pane visual review." in updated_text

    # Re-applying against mutated MEI must refuse with SHA-256 mismatch
    with pytest.raises(PatchError, match="SHA-256 mismatch"):
        apply_marks(fixture_mei, proposals_path, marks_path)


def test_apply_refuses_unanswered_and_other_by_default(fixture_mei: Path, tmp_path: Path):
    sha = sha256_file(fixture_mei)
    prop = tmp_path / "proposals.json"
    prop.write_text(json.dumps({"version": 1, "baseline_sha256": sha, "proposals": []}), encoding="utf-8")

    with pytest.raises(PatchError, match="Unanswered or missing review marks remain: F001"):
        apply_marks(fixture_mei, prop, "- F001 (m.1, pitch): (no answer)\n")

    with pytest.raises(PatchError, match="marked 'other'"):
        apply_marks(fixture_mei, prop, "- F001 (m.1, pitch): other | revise manually\n")


def test_staff_band_zoom_on_dense_seven_staff_score(tmp_path: Path):
    ed = tmp_path / "dense"
    ed.mkdir()
    _make_page_image(ed / "page1.jpg")
    _make_page_image(ed / "page2.jpg")
    mei_path = ed / "dense.mei"
    mei_path.write_text(_synthetic_mei(n_staves=7), encoding="utf-8")
    run_dir = tmp_path / "dense_run"
    prepare_run(mei_path, run_dir, verovio_options={"condense": "none"}, workers=2)

    full_z = zoom_measures(run_dir, "1", out_prefix="review/crops/full_m1")
    band_z = zoom_measures(run_dir, "1", staves=[1, 2], out_prefix="review/crops/band_m1")
    # Staff-band crop on a 7-staff system should be vertically tighter than full system crop
    assert band_z["vrv_size"][1] < full_z["vrv_size"][1]
    assert band_z["facs_size"][1] < full_z["facs_size"][1]


def test_init_validation_templates_and_all_schemas_valid(tmp_path: Path):
    jsonschema = pytest.importorskip("jsonschema")
    dest = tmp_path / "tpl"
    rep = init_validation_templates(dest)
    assert len(rep["files"]) == len(TEMPLATE_FILES) + len(SCHEMA_FILES)
    stamp = json.loads((dest / STAMP_FILE).read_text(encoding="utf-8"))
    for rel, expected_sha in stamp["files"].items():
        p = dest / rel
        assert p.is_file()
        assert sha256_file(p) == expected_sha
        if rel.endswith(".json"):
            jsonschema.Draft7Validator.check_schema(json.loads(p.read_text(encoding="utf-8")))

    # Second call without overwrite refuses
    with pytest.raises(FileExistsError):
        init_validation_templates(dest, overwrite=False)
    # CLI with --overwrite succeeds
    assert collate_cli.main(["init-templates", str(dest), "--overwrite"]) == 0


# --- 4. Regression tests from cross-vendor review ---

def test_patches_block_scope_escape_and_newly_introduced_dangling_refs_and_support_single_line_append(fixture_mei: Path):
    from camat.collation.patches import sha256_bytes

    text = fixture_mei.read_text(encoding="utf-8")
    sha = sha256_bytes(text.encode("utf-8"))

    # 1. Multiline measure-scoped edit bleeding past </measure> into next <measure> must fail
    bleed = load_proposals({
        "version": 1, "baseline_sha256": sha,
        "proposals": [{
            "fid": "B1", "measures": [1], "summary": "Attempt escape past m1",
            "edits": [{
                "before": '</measure>\n<measure xml:id="m2" n="2" facs="#z_m2">',
                "after": '</measure>\n<measure xml:id="m2" n="2" facs="#z_m2" right="dbl">',
            }],
        }],
    })
    with pytest.raises(PatchError, match="outside allowed scope"):
        apply_proposals(text, bleed)

    # 2. Newly introduced dangling local reference corresp="#missing" must fail
    bad_ref = load_proposals({
        "version": 1, "baseline_sha256": sha,
        "proposals": [{
            "fid": "B2", "measures": [1], "summary": "Add broken ref",
            "edits": [{
                "before": '<note xml:id="n1_1" pname="g" oct="4" dur="4"/>',
                "after": '<note xml:id="n1_1" pname="g" oct="4" dur="4" corresp="#missing"/>',
            }],
        }],
    })
    with pytest.raises(PatchError, match="Dangling local MEI reference"):
        apply_proposals(text, bad_ref)

    # 3. External URI with #fragment and prose #hash are valid (not false-positive dangling refs)
    ext_ref = load_proposals({
        "version": 1, "baseline_sha256": sha,
        "proposals": [{
            "fid": "B3", "measures": [1], "summary": "Add external URI ref",
            "edits": [{
                "before": '<note xml:id="n1_1" pname="g" oct="4" dur="4"/>',
                "after": '<note xml:id="n1_1" pname="g" oct="4" dur="4" corresp="https://example.org/x#n1_1"/>',
            }],
        }],
    })
    updated, _ = apply_proposals(text, ext_ref)
    assert 'https://example.org/x#n1_1' in updated

    # 4. Canonical selector partitioning treats '1' and '#m1' as conflicting
    alias_reg = load_proposals({
        "version": 1, "baseline_sha256": sha,
        "proposals": [
            {"fid": "A1", "measures": [1], "summary": "Edit via n=1",
             "edits": [{"before": '<note xml:id="n1_1" pname="g" oct="4" dur="4"/>',
                        "after": '<note xml:id="n1_1" pname="f" oct="4" dur="4"/>'}]},
            {"fid": "A2", "measures": ["#m1"], "summary": "Edit via #m1",
             "edits": [{"before": '<note xml:id="n1_2" pname="a" oct="4" dur="4"/>',
                        "after": '<note xml:id="n1_2" pname="b" oct="4" dur="4"/>'}]},
        ],
    })
    batches = partition_disjoint_proposals(alias_reg, mei_text=text)
    assert len(batches) == 2

    # 5. Multiline <measure> opening tag & single-line <measure> append
    special_mei = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<mei xmlns="http://www.music-encoding.org/ns/mei" meiversion="5.1">\n'
        "  <meiHead><fileDesc><titleStmt><title>T</title></titleStmt><pubStmt/></fileDesc></meiHead>\n"
        "  <music><body><mdiv><score><scoreDef><staffGrp><staffDef n=\"1\" lines=\"5\"/></staffGrp></scoreDef><section>\n"
        '    <measure\n      xml:id="mm1"\n      n="1">\n'
        '      <staff n="1">\n'
        '        <layer n="1">\n'
        '          <note xml:id="x1" pname="c" oct="4" dur="1"/>\n'
        "        </layer>\n"
        "      </staff>\n"
        "    </measure>\n"
        '    <measure xml:id="mm2" n="2"><staff n="1"><layer n="1"><note xml:id="x2" pname="d" oct="4" dur="1"/></layer></staff></measure>\n'
        "  </section></score></mdiv></body></music>\n</mei>\n"
    )
    sp_reg = load_proposals({
        "version": 1, "baseline_sha256": sha256_bytes(special_mei.encode("utf-8")),
        "proposals": [
            {"fid": "S1", "measures": ["#mm1"], "summary": "Edit inside multiline-open measure",
             "edits": [{"before": '<note xml:id="x1" pname="c" oct="4" dur="1"/>',
                        "after": '<note xml:id="x1" pname="e" oct="4" dur="1"/>'}]},
            {"fid": "S2", "measures": [2], "summary": "Append inside single-line measure",
             "highlight_ids": ["d_m2"],
             "append": {"measure_open": '<measure xml:id="mm2" n="2"><staff n="1"><layer n="1"><note xml:id="x2" pname="d" oct="4" dur="1"/></layer></staff></measure>',
                        "xml": '<dir xml:id="d_m2" staff="1" tstamp="1">p</dir>'}},
        ],
    })
    sp_out, _ = apply_proposals(special_mei, sp_reg)
    assert 'xml:id="x1" pname="e"' in sp_out
    assert '<dir xml:id="d_m2" staff="1" tstamp="1">p</dir>' in sp_out


def test_apply_rejects_omitted_proposal_annotate_and_hash_mismatch(fixture_mei: Path, tmp_path: Path):
    sha = sha256_file(fixture_mei)
    prop = tmp_path / "proposals.json"
    prop.write_text(json.dumps({
        "version": 1,
        "baseline_sha256": sha,
        "proposals": [
            {"fid": "F001", "measures": [1], "summary": "Change pitch",
             "edits": [{"before": '<note xml:id="n1_1" pname="g" oct="4" dur="4"/>',
                        "after": '<note xml:id="n1_1" pname="a" oct="4" dur="4"/>'}]},
            {"fid": "F002", "measures": [2], "summary": "Delete arpeg",
             "edits": [{"before": '<arpeg xml:id="arp_m2" staff="1" plist="#n2_1"/>', "after": ""}]},
        ],
    }), encoding="utf-8")

    # Omitting F002 from marks must fail unless allow_partial=True
    with pytest.raises(PatchError, match="Unanswered or missing review marks remain: F002"):
        apply_marks(fixture_mei, prop, "- F001 (m.1, pitch): apply\n", dry_run=True)

    # annotate is treated as manual follow-up (fails unless skip_other=True)
    with pytest.raises(PatchError, match="annotate"):
        apply_marks(
            fixture_mei, prop,
            "- F001 (m.1, pitch): apply\n- F002 (m.2, ornament): keep_mei\n- F003 (m.3, print_note): annotate\n",
            dry_run=True,
        )

    # Mismatched [sha:...] binding fails
    with pytest.raises(PatchError, match="Proposal content hash mismatch for F001"):
        apply_marks(
            fixture_mei, prop,
            "- F001 (m.1, pitch) [sha:000000000000]: apply\n- F002 (m.2, ornament): keep_mei\n",
            dry_run=True,
        )

    # Missing [sha:...] fails BY DEFAULT (require_proposal_hash=True default)
    with pytest.raises(PatchError, match="missing a \\[sha:...\\]"):
        apply_marks(
            fixture_mei, prop,
            "- F001 (m.1, pitch): apply\n- F002 (m.2, ornament): keep_mei\n",
            dry_run=True,
        )
    # Opting out explicitly via require_proposal_hash=False still allows unhashed marks
    opt_out = apply_marks(
        fixture_mei, prop,
        "- F001 (m.1, pitch): apply\n- F002 (m.2, ornament): keep_mei\n",
        dry_run=True,
        require_proposal_hash=False,
    )
    assert opt_out["applied_ids"] == ["F001"]


def test_facsimile_crops_use_zone_surface_even_without_pb(tmp_path: Path):
    """Measure linked to surface 2 without a <pb> must crop from surface 2 (blue), not surface 1 (red)."""
    ed = tmp_path / "surf_test"
    ed.mkdir()
    Image.new("RGB", (800, 600), (220, 20, 20)).save(ed / "surf1.jpg", quality=95)
    Image.new("RGB", (800, 600), (20, 20, 220)).save(ed / "surf2.jpg", quality=95)
    mei_path = ed / "no_pb.mei"
    mei_path.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<mei xmlns="http://www.music-encoding.org/ns/mei" meiversion="5.1">\n'
        "  <meiHead><fileDesc><titleStmt><title>S</title></titleStmt><pubStmt/></fileDesc></meiHead>\n"
        "  <music><facsimile>\n"
        '    <surface xml:id="s1"><graphic target="surf1.jpg" width="800" height="600"/>'
        '<zone xml:id="z1" ulx="100" uly="100" lrx="300" lry="250"/></surface>\n'
        '    <surface xml:id="s2"><graphic target="surf2.jpg" width="800" height="600"/>'
        '<zone xml:id="z2" ulx="100" uly="100" lrx="300" lry="250"/></surface>\n'
        "  </facsimile><body><mdiv><score><scoreDef><staffGrp>"
        '<staffDef n="1" lines="5"><clef shape="G" line="2"/><meterSig count="4" unit="4"/></staffDef>'
        "</staffGrp></scoreDef><section>\n"
        '    <measure xml:id="m1" n="1" facs="#z1"><staff n="1"><layer n="1"><note xml:id="n1" pname="c" oct="4" dur="1"/></layer></staff></measure>\n'
        '    <measure xml:id="m2" n="2" facs="#z2"><staff n="1"><layer n="1"><note xml:id="n2" pname="d" oct="4" dur="1"/></layer></staff></measure>\n'
        "  </section></score></mdiv></body></music>\n</mei>\n",
        encoding="utf-8",
    )
    run_dir = tmp_path / "run"
    prepare_run(mei_path, run_dir, workers=2)
    with Image.open(run_dir / "measures/facs/m001.jpg") as im1:
        r1, _g1, b1 = im1.getpixel((im1.width // 2, im1.height // 2))
    with Image.open(run_dir / "measures/facs/m002.jpg") as im2:
        r2, _g2, b2 = im2.getpixel((im2.width // 2, im2.height // 2))
    assert r1 > 180 and b1 < 60
    assert b2 > 180 and r2 < 60

    z2 = zoom_measures(run_dir, "2", out_prefix="review/crops/m2_only")
    with Image.open(z2["facs"]) as zim:
        rz, _gz, bz = zim.getpixel((zim.width // 2, zim.height // 2))
    assert bz > 180 and rz < 60


def test_multimovement_mdivall_and_ordinal_coverage_and_unhighlighted_diff(tmp_path: Path):
    """Two-movement MEI with repeated n='1' renders both movements and counts 2 checked bars."""
    ed = tmp_path / "two_mdiv"
    ed.mkdir()
    mei_path = ed / "two.mei"
    mei_path.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<mei xmlns="http://www.music-encoding.org/ns/mei" meiversion="5.1">\n'
        "  <meiHead><fileDesc><titleStmt><title>Two</title></titleStmt><pubStmt/></fileDesc></meiHead>\n"
        "  <music><body>\n"
        '    <mdiv xml:id="md1"><score><scoreDef><staffGrp><staffDef n="1" lines="5"><clef shape="G" line="2"/><meterSig count="4" unit="4"/></staffDef></staffGrp></scoreDef><section>\n'
        '      <measure xml:id="m1_a" n="1"><staff n="1"><layer n="1"><note xml:id="na1" pname="c" oct="4" dur="1"/></layer></staff></measure>\n'
        "    </section></score></mdiv>\n"
        '    <mdiv xml:id="md2"><score><scoreDef><staffGrp><staffDef n="1" lines="5"><clef shape="G" line="2"/><meterSig count="4" unit="4"/></staffDef></staffGrp></scoreDef><section>\n'
        '      <pb n="2"/>\n'
        '      <measure xml:id="m1_b" n="1"><staff n="1"><layer n="1"><note xml:id="nb1" pname="g" oct="4" dur="1"/></layer></staff></measure>\n'
        "    </section></score></mdiv>\n"
        "  </body></music>\n</mei>\n",
        encoding="utf-8",
    )
    run_dir = tmp_path / "two_run"
    rep = prepare_run(mei_path, run_dir, skip_facsimile=True, workers=2)
    assert rep["total_measures"] == 2
    assert rep["total_systems"] == 2

    (run_dir / "audit/sys_01.json").write_text(json.dumps({
        "sys_index": 1, "measures_checked": [1], "clean_measures": [1], "findings": [],
    }), encoding="utf-8")
    (run_dir / "audit/sys_02.json").write_text(json.dumps({
        "sys_index": 2, "measures_checked": [1], "clean_measures": [], "findings": [{
            "measure": 1, "staff": "1", "category": "pitch", "severity": "low",
            "xml_ids": ["nb1"], "print_reading": "G4", "mei_reading": "G4",
            "proposed_fix": "No-op metadata check", "confidence": "high", "zoomed_checked": True,
        }],
    }), encoding="utf-8")
    p2 = prepare_phase2(run_dir, fid_prefix="T", workers=2)
    assert p2["checked_measures_count"] == 2
    assert p2["checked_measure_indices"] == [1, 2]

    # Zoom by @2 ordinal works cleanly
    z_ord = zoom_measures(run_dir, "@2", out_prefix="review/crops/ord2", highlight_ids=["nb1"])
    assert Path(z_ord["vrv"]).is_file()

    # Unhighlighted geometry diff gives exact 0 changed pixels on metadata-only edit
    prop_path = run_dir / "audit/proposals.json"
    prop_path.write_text(json.dumps({
        "version": 1,
        "baseline_sha256": rep["baseline_sha256"],
        "proposals": [{
            "fid": "T001", "measures": ["#m1_b"], "summary": "Add editorial @type metadata",
            "highlight_ids": ["nb1"], "visual_expected": False,
            "edits": [{
                "before": '<measure xml:id="m1_b" n="1"><staff n="1"><layer n="1"><note xml:id="nb1" pname="g" oct="4" dur="1"/></layer></staff></measure>',
                "after": '<measure xml:id="m1_b" n="1" type="demo"><staff n="1"><layer n="1"><note xml:id="nb1" pname="g" oct="4" dur="1"/></layer></staff></measure>',
            }],
        }],
    }), encoding="utf-8")
    prev = render_previews(run_dir, prop_path, workers=2)
    assert prev["items"]["T001"]["changed_pixels"] == 0
    assert prev["items"]["T001"]["visual_diff_pct"] == 0.0


# --- 5. Pass-2 hardening regressions ---

def test_patches_ignore_xml_comments_and_refuse_shared_line_measures():
    from camat.collation.patches import sha256_bytes

    commented_mei = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<mei xmlns="http://www.music-encoding.org/ns/mei" meiversion="5.1">\n'
        "  <meiHead><fileDesc><titleStmt><title>C</title></titleStmt><pubStmt/></fileDesc></meiHead>\n"
        "  <music><body><mdiv><score><scoreDef><staffGrp><staffDef n=\"1\" lines=\"5\"/></staffGrp></scoreDef><section>\n"
        '    <!-- <measure xml:id="m1" n="1"><staff n="1"><layer n="1"><note xml:id="fake"/></layer></staff></measure> -->\n'
        '    <measure xml:id="m1" n="1">\n'
        '      <staff n="1"><layer n="1">\n'
        '        <note xml:id="n1" pname="c" oct="4" dur="1"/>\n'
        "      </layer></staff>\n"
        "    </measure>\n"
        '    <measure xml:id="m2" n="2"><staff n="1"><layer n="1"><note xml:id="n2" pname="d" oct="4" dur="1"/></layer></staff></measure>'
        '<measure xml:id="m3" n="3"><staff n="1"><layer n="1"><note xml:id="n3" pname="e" oct="4" dur="1"/></layer></staff></measure>\n'
        "  </section></score></mdiv></body></music>\n</mei>\n"
    )
    sha = sha256_bytes(commented_mei.encode("utf-8"))

    # Commented-out duplicate <measure xml:id="m1" n="1"> must NOT interfere with real m1
    ok_reg = load_proposals({
        "version": 1, "baseline_sha256": sha,
        "proposals": [{
            "fid": "C1", "measures": [1], "summary": "Edit real m1",
            "edits": [{"before": '<note xml:id="n1" pname="c" oct="4" dur="1"/>',
                       "after": '<note xml:id="n1" pname="g" oct="4" dur="1"/>'}],
        }],
    })
    out, _ = apply_proposals(commented_mei, ok_reg)
    assert 'xml:id="n1" pname="g"' in out

    # Two <measure> elements sharing one physical line cannot be measure-scoped edited
    shared_line = (
        '<measure xml:id="m2" n="2"><staff n="1"><layer n="1"><note xml:id="n2" pname="d" oct="4" dur="1"/></layer></staff></measure>'
        '<measure xml:id="m3" n="3"><staff n="1"><layer n="1"><note xml:id="n3" pname="e" oct="4" dur="1"/></layer></staff></measure>'
    )
    shared_reg = load_proposals({
        "version": 1, "baseline_sha256": sha,
        "proposals": [{
            "fid": "C2", "measures": [2], "summary": "Touch m2 on shared line",
            "edits": [{"before": shared_line,
                       "after": shared_line.replace('pname="d"', 'pname="f"')}],
        }],
    })
    with pytest.raises(PatchError, match="contains multiple <measure> elements"):
        apply_proposals(commented_mei, shared_reg)


def test_patches_detect_same_file_uri_duplicate_broken_refs_and_invalid_revision_resp(fixture_mei: Path, tmp_path: Path):
    from camat.collation.patches import sha256_bytes

    # Seed MEI with one pre-existing broken ref #pre_missing to verify Counter multiset diff catches a SECOND one
    seeded = fixture_mei.read_text(encoding="utf-8").replace(
        '<note xml:id="n1_4" pname="c" oct="5" dur="4"/>',
        '<note xml:id="n1_4" pname="c" oct="5" dur="4" corresp="#pre_missing"/>',
    )
    seeded_path = tmp_path / "demo.mei"
    seeded_path.write_text(seeded, encoding="utf-8")
    sha = sha256_bytes(seeded.encode("utf-8"))

    # 1. Duplicate newly-added broken ref matching pre-existing target must STILL fail
    dup_broken = load_proposals({
        "version": 1, "baseline_sha256": sha,
        "proposals": [{
            "fid": "R1", "measures": [1], "summary": "Add second broken ref to #pre_missing",
            "edits": [{"before": '<note xml:id="n1_2" pname="a" oct="4" dur="4"/>',
                       "after": '<note xml:id="n1_2" pname="a" oct="4" dur="4" corresp="#pre_missing"/>'}],
        }],
    })
    with pytest.raises(PatchError, match="Dangling local MEI reference.*#pre_missing"):
        apply_proposals(seeded, dup_broken, document_path=seeded_path)

    # 2. Same-file relative URI "demo.mei#missing_local" must be caught when document_path is provided
    same_file_broken = load_proposals({
        "version": 1, "baseline_sha256": sha,
        "proposals": [{
            "fid": "R2", "measures": [1], "summary": "Add same-file broken URI",
            "edits": [{"before": '<note xml:id="n1_2" pname="a" oct="4" dur="4"/>',
                       "after": '<note xml:id="n1_2" pname="a" oct="4" dur="4" corresp="demo.mei#missing_local"/>'}],
        }],
    })
    with pytest.raises(PatchError, match="Dangling local MEI reference.*#missing_local"):
        apply_proposals(seeded, same_file_broken, document_path=seeded_path)

    # 3. Invalid --resp "#nobody" in apply_marks must be rejected by post-revisionDesc check
    prop_file = tmp_path / "prop.json"
    prop_file.write_text(json.dumps({
        "version": 1, "baseline_sha256": sha,
        "proposals": [{
            "fid": "R3", "measures": [1], "summary": "Valid pitch change",
            "edits": [{"before": '<note xml:id="n1_2" pname="a" oct="4" dur="4"/>',
                       "after": '<note xml:id="n1_2" pname="b" oct="4" dur="4"/>'}],
        }],
    }), encoding="utf-8")
    from camat.collation.patches import proposal_digest

    r3_reg = load_proposals(prop_file)
    r3_sha = proposal_digest(r3_reg.proposals["R3"])
    with pytest.raises(PatchError, match="Dangling local MEI reference.*#nobody"):
        apply_marks(
            seeded_path,
            prop_file,
            f"- R3 (m.1, pitch) [sha:{r3_sha}]: apply\n",
            dry_run=True,
            revision_note="Edit note",
            resp="#nobody",
        )
    # Lock file must live in tempdir, never as a stray file next to the MEI
    assert not (tmp_path / ".demo.mei.camat-apply.lock").exists()


def test_prep_editorial_app_rdg_mdiv_and_surface_boundaries_and_idless_staff_zoom(tmp_path: Path):
    ed = tmp_path / "ed_app"
    ed.mkdir()
    Image.new("RGB", (800, 600), (240, 200, 200)).save(ed / "s1.jpg")
    Image.new("RGB", (800, 600), (200, 240, 200)).save(ed / "s2.jpg")
    mei_path = ed / "app_idless.mei"
    staff_defs_7 = "\n".join(
        f'      <staffDef n="{s}" lines="5"><clef shape="{"F" if s > 4 else "G"}" line="{"4" if s > 4 else "2"}"/><meterSig count="4" unit="4"/></staffDef>'
        for s in range(1, 8)
    )
    def _idless_staves_7(pfx: str, pname: str) -> str:
        return "\n".join(
            f'            <staff n="{s}"><layer n="1"><note xml:id="{pfx}{s}" pname="{pname}" oct="{"3" if s > 4 else "4"}" dur="1"/></layer></staff>'
            for s in range(1, 8)
        )
    mei_path.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<mei xmlns="http://www.music-encoding.org/ns/mei" meiversion="5.1">\n'
        "  <meiHead><fileDesc><titleStmt><title>App + ID-less staff</title></titleStmt><pubStmt/></fileDesc></meiHead>\n"
        "  <music><facsimile>\n"
        '    <surface xml:id="surf1"><graphic target="s1.jpg" width="800" height="600"/>'
        '<zone xml:id="z1" ulx="50" uly="50" lrx="350" lry="450"/></surface>\n'
        '    <surface xml:id="surf2"><graphic target="s2.jpg" width="800" height="600"/>'
        '<zone xml:id="z2" ulx="50" uly="50" lrx="350" lry="450"/></surface>\n'
        "  </facsimile><body>\n"
        '    <mdiv xml:id="md1"><score><scoreDef><staffGrp>\n'
        f"{staff_defs_7}\n"
        "    </staffGrp></scoreDef><section>\n"
        "      <app>\n"
        "        <lem>\n"
        '          <measure xml:id="m1_lem" n="1" facs="#z1">\n'
        f'{_idless_staves_7("nl", "c")}\n'
        "          </measure>\n"
        "        </lem>\n"
        "        <rdg>\n"
        '          <measure xml:id="m1_rdg" n="1" facs="#z1">\n'
        f'{_idless_staves_7("nr", "d")}\n'
        "          </measure>\n"
        "        </rdg>\n"
        "      </app>\n"
        '      <measure xml:id="m2_surf2" n="2" facs="#z2">\n'
        f'{_idless_staves_7("n2_", "e")}\n'
        "      </measure>\n"
        "    </section></score></mdiv>\n"
        '    <mdiv xml:id="md2"><score><scoreDef><staffGrp>\n'
        '      <staffDef n="1" lines="5"><clef shape="G" line="2"/><meterSig count="4" unit="4"/></staffDef>\n'
        "    </staffGrp></scoreDef><section>\n"
        '      <measure xml:id="m3_md2" n="1" facs="#z2">\n'
        '        <staff n="1"><layer n="1"><note xml:id="n31" pname="g" oct="4" dur="1"/></layer></staff>\n'
        "      </measure>\n"
        "    </section></score></mdiv>\n"
        "  </body></music>\n</mei>\n",
        encoding="utf-8",
    )
    run_dir = tmp_path / "run_app"
    rep = prepare_run(mei_path, run_dir, verovio_options={"condense": "none"}, workers=2)
    # Unselected <rdg> measure m1_rdg must be skipped; surface change (z1->z2) AND <mdiv> boundary split into 3 systems!
    assert rep["total_measures"] == 3
    assert rep["total_systems"] == 3
    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    flat_ms = [m for s in manifest["systems"] for m in s["measures"]]
    ids = [m["measure_id"] for m in flat_ms]
    assert ids == ["m1_lem", "m2_surf2", "m3_md2"]
    assert flat_ms[0]["rendered_staves"] == [1, 2, 3, 4, 5, 6, 7]

    # Staff-band vertical zoom works even when <staff> elements have NO xml:id
    full_z = zoom_measures(run_dir, "#m1_lem", out_prefix="review/crops/idless_full")
    band_z = zoom_measures(run_dir, "#m1_lem", staves=[1, 2], out_prefix="review/crops/idless_s12")
    assert band_z["vrv_size"][1] < full_z["vrv_size"][1]


def test_prep_rejects_unverifiable_remote_cache_and_persists_valid_external_cache(tmp_path: Path):
    mei_path = tmp_path / "remote.mei"
    mei_path.write_text(_synthetic_mei(remote_target=True), encoding="utf-8")

    # 1. External cache missing both target and iiif_base must be rejected
    bad_cache = tmp_path / "bad_cache"
    bad_cache.mkdir()
    _make_page_image(bad_cache / "p01.jpg")
    _make_page_image(bad_cache / "p02.jpg")
    (bad_cache / "pages_meta.json").write_text(json.dumps([
        {"surface_id": "surf_1", "file": "p01.jpg", "width": 1200, "height": 900},
        {"surface_id": "surf_2", "file": "p02.jpg", "width": 1200, "height": 900},
    ]), encoding="utf-8")
    with pytest.raises(RuntimeError, match="camat-collate fetch-pages"):
        prepare_run(mei_path, tmp_path / "run_bad", pages_dir=bad_cache)

    # 2. Valid external cache with matching exact target succeeds AND persists merged pages_meta.json into work_dir/pages
    good_cache = tmp_path / "good_cache"
    good_cache.mkdir()
    _make_page_image(good_cache / "p01.jpg")
    _make_page_image(good_cache / "p02.jpg")
    (good_cache / "pages_meta.json").write_text(json.dumps([
        {
            "surface_id": "surf_1", "file": "p01.jpg", "width": 1200, "height": 900,
            "target": "https://images.example.org/iiif/2/p0001/full/1200,/0/default.jpg",
        },
        {
            "surface_id": "surf_2", "file": "p02.jpg", "width": 1200, "height": 900,
            "target": "https://images.example.org/iiif/2/p0002/full/1200,/0/default.jpg",
        },
    ]), encoding="utf-8")
    run_ok = tmp_path / "run_ok"
    prepare_run(mei_path, run_ok, pages_dir=good_cache, workers=2)
    persisted = json.loads((run_ok / "pages/pages_meta.json").read_text(encoding="utf-8"))
    assert len(persisted) == 2
    assert all(Path(entry["file"]).is_file() for entry in persisted)


def test_preview_refuses_stale_manifest_and_review_tracks_multimeasure_and_unaudited(fixture_mei: Path, tmp_path: Path):
    run_dir = tmp_path / "stale_cov"
    rep = prepare_run(fixture_mei, run_dir, workers=2)

    # Only audit sys_01 (m.1 and m.2), leave sys_02 (m.3) unaudited; finding F001 affects BOTH m.1 and m.2
    (run_dir / "audit/sys_01.json").write_text(json.dumps({
        "sys_index": 1, "measures_checked": [1, 2], "clean_measures": [],
        "findings": [{
            "measure": 1, "measures_affected": [1, 2], "staff": "1", "category": "tie_slur",
            "severity": "medium", "xml_ids": ["n1_4", "n2_1"],
            "print_reading": "Slur across barline", "mei_reading": "No slur",
            "proposed_fix": "Add slur", "confidence": "high", "zoomed_checked": True,
        }],
    }), encoding="utf-8")
    p2 = prepare_phase2(run_dir, fid_prefix="F", workers=2)
    cand = p2["candidates"][0]
    (run_dir / "audit/phase2_verified.json").write_text(json.dumps({
        "counts": {"confirmed": 1},
        "items": [{
            **cand,
            "verification": {
                "fid": "F001", "verdict": "confirmed", "category": "tie_slur",
                "severity": "medium", "verified_xml_ids": ["n1_4", "n2_1"],
                "verified_print_reading": "Slur across barline", "verified_mei_reading": "No slur",
                "verified_proposed_fix": "Add slur", "verifier_note": "Confirmed.", "confidence": "high",
            },
        }],
    }), encoding="utf-8")

    out_rev = tmp_path / "rev_partial"
    build_collation_review(run_dir, out_rev)
    index_html = (out_rev / "index.html").read_text(encoding="utf-8")
    # Both m.1 and m.2 are affected -> 0 clean audited measures out of 2 audited bars!
    assert '<div class="num">2 / 3</div><div class="lbl">Measures visually collated</div>' in index_html
    assert '<div class="num">0</div><div class="lbl">Clean audited measures</div>' in index_html
    all_sys_html = (out_rev / "all_systems.html").read_text(encoding="utf-8")
    assert "Not yet audited" in all_sys_html
    assert "All clean" not in all_sys_html

    # Mutate live MEI after prep -> render_previews MUST refuse stale manifest baseline
    fixture_mei.write_text(
        fixture_mei.read_text(encoding="utf-8").replace("Synthetic Collation Test", "Mutated Title"),
        encoding="utf-8",
    )
    prop_path = run_dir / "audit/proposals.json"
    prop_path.write_text(json.dumps({
        "version": 1, "baseline_sha256": sha256_file(fixture_mei), "proposals": [],
    }), encoding="utf-8")
    with pytest.raises(PatchError, match="Stale collation run"):
        render_previews(run_dir, prop_path)


def test_parse_marks_rejects_parentheses_and_duplicate_fid():
    # Nested parentheses inside metadata are rejected (collation.js replaces them with [])
    with pytest.raises(PatchError, match="Unparseable mark line"):
        parse_marks("- F001 (m.1 (pickup), pitch) [sha:aaaaaaaaaaaa]: apply\n")
    # Duplicate finding IDs in marks are rejected
    with pytest.raises(PatchError, match="Duplicate mark"):
        parse_marks("- F001 (m.1, pitch): apply\n- F001 (m.1, pitch): keep_mei\n")


# --- 6. Pass-3 hardening regressions ---

def test_patches_block_same_line_sibling_escape_comment_append_and_moved_broken_ref(fixture_mei: Path, tmp_path: Path):
    from lxml import etree
    from camat.collation.patches import sha256_bytes

    # 1. Same-line sibling <scoreDef/> after </measure> cannot be altered or injected into by measure-scoped edit
    sibling_mei = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<mei xmlns="http://www.music-encoding.org/ns/mei" meiversion="5.1">\n'
        "  <meiHead><fileDesc><titleStmt><title>S</title></titleStmt><pubStmt/></fileDesc></meiHead>\n"
        "  <music><body><mdiv><score><scoreDef><staffGrp><staffDef n=\"1\" lines=\"5\"/></staffGrp></scoreDef><section>\n"
        '    <measure xml:id="m1" n="1"><staff n="1"><layer n="1"><note xml:id="n1" pname="c" oct="4" dur="1"/></layer></staff></measure><scoreDef meter.count="3" meter.unit="4"/>\n'
        '    <measure xml:id="m2" n="2">\n'
        '      <staff n="1"><layer n="1"><note xml:id="n2" pname="d" oct="4" dur="1"/></layer></staff>\n'
        "    </measure><!-- </measure> -->\n"
        "  </section></score></mdiv></body></music>\n</mei>\n"
    )
    sha = sha256_bytes(sibling_mei.encode("utf-8"))
    orig_m1_line = '<measure xml:id="m1" n="1"><staff n="1"><layer n="1"><note xml:id="n1" pname="c" oct="4" dur="1"/></layer></staff></measure><scoreDef meter.count="3" meter.unit="4"/>'

    mutate_sibling = load_proposals({
        "version": 1, "baseline_sha256": sha,
        "proposals": [{
            "fid": "E1", "measures": [1], "summary": "Sneak change into sibling scoreDef",
            "edits": [{"before": orig_m1_line, "after": orig_m1_line.replace('meter.count="3"', 'meter.count="2"')}],
        }],
    })
    with pytest.raises(PatchError, match="modifies XML after </measure>"):
        apply_proposals(sibling_mei, mutate_sibling)

    # 2. Append on a measure whose closing line is `</measure><!-- </measure> -->` inserts BEFORE real </measure>
    append_comment = load_proposals({
        "version": 1, "baseline_sha256": sha,
        "proposals": [{
            "fid": "E2", "measures": [2], "summary": "Append dir before real </measure>",
            "highlight_ids": ["d_real"],
            "append": {"measure_open": '<measure xml:id="m2" n="2">', "xml": '<dir xml:id="d_real" staff="1" tstamp="1">p</dir>'},
        }],
    })
    appended_text, _ = apply_proposals(sibling_mei, append_comment)
    parsed = etree.fromstring(appended_text.encode("utf-8"))
    assert parsed.xpath("id('d_real')"), "Appended element must exist in live XML DOM, not inside XML comment"

    # 3. Moving an existing broken pointer corresp="#pre_missing" from n1_4 to n1_2 must be rejected
    seeded = fixture_mei.read_text(encoding="utf-8").replace(
        '<note xml:id="n1_4" pname="c" oct="5" dur="4"/>',
        '<note xml:id="n1_4" pname="c" oct="5" dur="4" corresp="#pre_missing"/>',
    )
    move_broken = load_proposals({
        "version": 1, "baseline_sha256": sha256_bytes(seeded.encode("utf-8")),
        "proposals": [{
            "fid": "E3", "measures": [1], "summary": "Move broken ref from n1_4 to n1_2",
            "edits": [
                {"before": '<note xml:id="n1_4" pname="c" oct="5" dur="4" corresp="#pre_missing"/>',
                 "after": '<note xml:id="n1_4" pname="c" oct="5" dur="4"/>'},
                {"before": '<note xml:id="n1_2" pname="a" oct="4" dur="4"/>',
                 "after": '<note xml:id="n1_2" pname="a" oct="4" dur="4" corresp="#pre_missing"/>'},
            ],
        }],
    })
    with pytest.raises(PatchError, match="Dangling local MEI reference.*#pre_missing"):
        apply_proposals(seeded, move_broken)


def test_apply_metadata_ignores_commented_date_and_expands_self_closing_revision_desc(fixture_mei: Path, tmp_path: Path):
    from camat.collation.patches import proposal_digest

    mei_text = fixture_mei.read_text(encoding="utf-8").replace(
        '<pubStmt><date isodate="2026-12-01" type="last-updated">2026-12-01</date></pubStmt>',
        '<pubStmt><!-- <date isodate="2020-01-01" type="last-updated">2020-01-01</date> -->'
        '<date isodate="2026-12-01" type="last-updated">2026-12-01</date></pubStmt>',
    ).replace(
        '      <revisionDesc>\n'
        '         <change isodate="2026-12-01"><changeDesc><p>Initial.</p></changeDesc></change>\n'
        '      </revisionDesc>',
        '      <revisionDesc/>',
    )
    mei_copy = tmp_path / "commented_meta.mei"
    mei_copy.write_text(mei_text, encoding="utf-8")
    prop_file = tmp_path / "prop.json"
    prop_file.write_text(json.dumps({
        "version": 1, "baseline_sha256": sha256_file(mei_copy),
        "proposals": [{
            "fid": "M1", "measures": [1], "summary": "Adjust pitch",
            "edits": [{"before": '<note xml:id="n1_2" pname="a" oct="4" dur="4"/>',
                       "after": '<note xml:id="n1_2" pname="b" oct="4" dur="4"/>'}],
        }],
    }), encoding="utf-8")
    m1_sha = proposal_digest(load_proposals(prop_file).proposals["M1"])
    apply_marks(
        mei_copy, prop_file, f"- M1 (m.1, pitch) [sha:{m1_sha}]: apply\n",
        dry_run=False, revision_note="Expanded self-closing revisionDesc.",
        resp="#resp.editor", isodate="2026-12-15", update_last_updated=True,
    )
    updated = mei_copy.read_text(encoding="utf-8")
    assert '<!-- <date isodate="2020-01-01" type="last-updated">2020-01-01</date> -->' in updated
    assert '<date isodate="2026-12-15" type="last-updated">2026-12-15</date>' in updated
    assert "<revisionDesc>" in updated and "</revisionDesc>" in updated
    assert "Expanded self-closing revisionDesc." in updated


def test_preview_reflow_tracks_moved_measure_clef_highlight_and_unpreviewed_apply_gate(fixture_mei: Path, tmp_path: Path):
    from camat.collation.svg_crop import inject_highlight_css

    run_dir = tmp_path / "reflow_run"
    rep = prepare_run(fixture_mei, run_dir, workers=2)

    # 1. Clef highlight stays direct even when barlines=True, while measure target narrows to .barLine
    p2_svg = (run_dir / "pages_vrv/p02.svg").read_text(encoding="utf-8")
    hl_clef = inject_highlight_css(p2_svg, ["cl3"], color="#157a3c", barlines=True)
    assert '[id="cl3"], [id="cl3"] *' in hl_clef
    assert '[id="cl3"] > .barLine' not in hl_clef
    hl_meas = inject_highlight_css(p2_svg, ["m3"], color="#157a3c", barlines=True)
    assert '[id="m3"] > .barLine:last-of-type' in hl_meas

    # 2. Removing <pb n="2" facs="#surf_2"/> moves m3 from page 2 to page 1; preview MUST still locate & crop m3!
    prop_path = run_dir / "audit/proposals.json"
    prop_path.write_text(json.dumps({
        "version": 1, "baseline_sha256": rep["baseline_sha256"],
        "proposals": [{
            "fid": "RF1", "measures": ["#m3"], "summary": "Remove page break before m3 and change note",
            "highlight_ids": ["n3_1"],
            "edits": [
                {"before": '<pb n="2" facs="#surf_2"/>', "after": "", "scope": "document"},
                {"before": '<note xml:id="n3_1" pname="g" oct="4" dur="1"/>',
                 "after": '<note xml:id="n3_1" pname="a" oct="4" dur="1"/>'},
            ],
        }],
    }), encoding="utf-8")
    prev = render_previews(run_dir, prop_path, workers=2)
    assert prev["rendered"] == 1
    assert prev["items"]["RF1"]["changed_pixels"] > 0
    assert (run_dir / "audit" / prev["items"]["RF1"]["prop_path"]).resolve().is_file()

    # 3. Unpreviewed run-generated review MUST NOT offer 'apply' on encoding cards
    (run_dir / "audit/sys_01.json").write_text(json.dumps({
        "sys_index": 1, "measures_checked": [1, 2], "clean_measures": [2],
        "findings": [{
            "measure": 1, "staff": "1", "category": "pitch", "severity": "high",
            "xml_ids": ["n1_1"], "print_reading": "F#4", "mei_reading": "G4",
            "proposed_fix": "Change G4 to F#4.", "confidence": "high", "zoomed_checked": True,
        }],
    }), encoding="utf-8")
    prepare_phase2(run_dir, fid_prefix="U", workers=2)
    # Remove proposed_meta.json so U001 has no rendered proposal
    (run_dir / "audit/proposed_meta.json").unlink()
    out_unprev = tmp_path / "rev_unprev"
    build_collation_review(run_dir, out_unprev)
    html_unprev = (out_unprev / "index.html").read_text(encoding="utf-8")
    assert 'value="apply"' not in html_unprev
    assert 'value="keep_mei"' in html_unprev


def test_prep_layer_editorial_leading_zero_n_empty_sb_and_cross_system_all_systems(tmp_path: Path):
    from camat.collation.zoom import canonical_selector, resolve_manifest_measures

    ed = tmp_path / "ed_edge"
    ed.mkdir()
    _make_page_image(ed / "p1.jpg")
    _make_page_image(ed / "p2.jpg")
    mei_path = ed / "edge.mei"
    mei_path.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<mei xmlns="http://www.music-encoding.org/ns/mei" meiversion="5.1">\n'
        "  <meiHead><fileDesc><titleStmt><title>Edge</title></titleStmt><pubStmt/></fileDesc></meiHead>\n"
        "  <music><facsimile>\n"
        '    <surface xml:id="s1"><graphic target="p1.jpg" width="1200" height="900"/>'
        '<zone xml:id="z1" ulx="100" uly="100" lrx="500" lry="300"/></surface>\n'
        '    <surface xml:id="s2"><graphic target="p2.jpg" width="1200" height="900"/>'
        '<zone xml:id="z2" ulx="100" uly="100" lrx="500" lry="300"/></surface>\n'
        "  </facsimile><body><mdiv><score><scoreDef><staffGrp>"
        '<staffDef n="1" lines="5"><clef shape="G" line="2"/><meterSig count="4" unit="4"/></staffDef>'
        "</staffGrp></scoreDef><section>\n"
        '    <pb n="1" facs="#s1"/>\n'
        '    <sb/>\n'
        '    <measure xml:id="m01" n="01" facs="#z1"><staff n="1"><layer n="1">'
        '<app><lem><note xml:id="chosen_c4" pname="c" oct="4" dur="1"/></lem>'
        '<rdg><note xml:id="alt_d4" pname="d" oct="4" dur="1"/></rdg></app>'
        "</layer></staff></measure>\n"
        '    <pb n="2" facs="#s2"/>\n'
        '    <measure xml:id="m1" n="1" facs="#z2"><staff n="1"><layer n="1">'
        '<note xml:id="next_c4" pname="c" oct="4" dur="1"/></layer></staff></measure>\n'
        "  </section></score></mdiv></body></music>\n</mei>\n",
        encoding="utf-8",
    )
    run_dir = tmp_path / "edge_run"
    rep = prepare_run(mei_path, run_dir, workers=2)
    assert rep["total_systems"] == 2
    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    # Leading <pb/><sb/> must not leave sys_index gaps: systems are 1 and 2
    assert [s["sys_index"] for s in manifest["systems"]] == [1, 2]
    # Selected <app><lem><note> appears in digest AND generates cross_page_tie_candidate with next_c4!
    digest1 = (run_dir / "digests/sys_01.txt").read_text(encoding="utf-8")
    assert "C4/1#chosen_c4" in digest1
    assert "alt_d4" not in digest1 and "<app#" not in digest1
    assert "cross_page_tie_candidate" in rep["hint_counts"]

    # n="01" and n="1" keep distinct crop stems and canonical_selector round-trips "01" cleanly!
    m01, m1 = manifest["systems"][0]["measures"][0], manifest["systems"][1]["measures"][0]
    assert m01["crop_stem"] != m1["crop_stem"]
    n_counts = __import__("collections").Counter(str(m["measure_n"]) for m in (m01, m1))
    sel_01 = canonical_selector(m01, n_counts)
    assert sel_01 == "01"
    assert resolve_manifest_measures(manifest, [sel_01])[0]["measure_id"] == "m01"

    # Cross-system finding spanning sys 1 and sys 2 (both audited): NEITHER system is labeled 'All clean'
    (run_dir / "audit/sys_01.json").write_text(json.dumps({
        "sys_index": 1, "measures_checked": ["01"], "clean_measures": [],
        "findings": [{
            "measure": "01", "measures_affected": ["01", "1"], "staff": "1",
            "category": "slur_tie", "severity": "medium", "xml_ids": ["chosen_c4", "next_c4"],
            "print_reading": "Tie across page break", "mei_reading": "No tie",
            "proposed_fix": "Add tie", "confidence": "high", "zoomed_checked": True,
        }],
    }), encoding="utf-8")
    (run_dir / "audit/sys_02.json").write_text(json.dumps({
        "sys_index": 2, "measures_checked": ["1"], "clean_measures": [], "findings": [],
    }), encoding="utf-8")
    prepare_phase2(run_dir, fid_prefix="X", workers=2)
    out_rev = tmp_path / "edge_rev"
    build_collation_review(run_dir, out_rev)
    all_sys_html = (out_rev / "all_systems.html").read_text(encoding="utf-8")
    assert "All clean" not in all_sys_html
    assert all_sys_html.count("X001") == 2



