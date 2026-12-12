"""Tests for camat-review-page v2 (default 3-pane collation review layout)."""
from __future__ import annotations

import json
from pathlib import Path
import re
import tomllib

from PIL import Image
import pytest

from camat import _review_page_v2 as v2
from camat import review_page as rp


REPO = Path(__file__).resolve().parents[1]
SCHEMA_V2 = REPO / "camat" / "schemas" / "review-v2.schema.json"


def _make_img(path: Path, size: tuple[int, int] = (200, 120), color: str = "white") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, color).save(path)
    return path


@pytest.fixture
def assets(tmp_path: Path) -> Path:
    root = tmp_path / "run"
    root.mkdir()
    _make_img(root / "crops/F001_facs.jpg", (240, 140), "#f8f4e8")
    _make_img(root / "crops/F001_vrv.png", (240, 140), "#ffffff")
    _make_img(root / "crops/F001_prop.png", (240, 140), "#f0fff4")
    _make_img(root / "crops/F002_facs.jpg", (240, 140), "#f8f4e8")
    _make_img(root / "crops/F002_vrv.png", (240, 140), "#ffffff")
    _make_img(root / "crops/F002_prop.png", (240, 140), "#f0fff4")
    _make_img(root / "crops/F003_facs.jpg", (240, 140), "#f8f4e8")
    _make_img(root / "crops/F003_vrv.png", (240, 140), "#ffffff")
    _make_img(root / "crops/full_m1.jpg", (400, 220), "#f8f4e8")
    _make_img(root / "crops/recheck_F099.png", (180, 100), "#ffeeee")
    _make_img(root / "systems/sys_01_facs.jpg", (600, 180), "#f8f4e8")
    _make_img(root / "systems/sys_01_vrv.png", (600, 180), "#ffffff")
    (root / "marks_partial.txt").write_text(
        "Collation review:\n"
        "- F001 (m.1, pitch) [sha:a1b2c3d4e5f6]: apply\n"
        "- F999 (m.99, pitch) [sha:a1b2c3d4e5f6]: apply\n",
        encoding="utf-8",
    )
    return root


def v2_spec(**overrides) -> dict:
    data = {
        "version": 2,
        "title": "Demo Concerto — Collation <Review>",
        "subtitle": "All 12 measures.",
        "storage_key": "demo-collation-v2",
        "conventions": [
            {"code": "CONV-A", "text": "Preserve source articulation."},
        ],
        "stats": [
            {"value": "12 / 12", "label": "Measures collated"},
            {"value": "2", "label": "Encoding findings"},
        ],
        "rechecks": [
            {
                "label": "F099 m.8 st.2",
                "reason": "Confirmed unison notehead on 1:1 scan.",
                "evidence": "crops/recheck_F099.png",
            }
        ],
        "rejected": [
            {
                "id": "F099",
                "location": "m.8 (p.2)",
                "staff": "st.2",
                "category": "pitch",
                "claim": "Lower D4",
                "reason": "Confirmed false positive.",
            }
        ],
        "marks_file": "marks_partial.txt",
        "systems": [
            {
                "id": "sys-01",
                "label": "System 01 — p.1, mm. 1–4",
                "source_image": "systems/sys_01_facs.jpg",
                "current_image": "systems/sys_01_vrv.png",
                "findings": ["F001 m.1", "F002 m.2"],
            }
        ],
        "findings": [
            {
                "id": "F001",
                "label": "F001 — m.1 (p.1), st.1",
                "measure": 1,
                "staff": "st.1",
                "category": "pitch",
                "severity": "high",
                "confidence": "high",
                "verdict": "confirmed",
                "source_reading": "Beat 2 prints D4 <sharp>.",
                "current_reading": "MEI encodes C4.",
                "proposed_fix": "Change pname to d.",
                "verifier_note": "Confirmed on zoomed crop.",
                "xml_ids": ["n1"],
                "source": {"src": "crops/F001_facs.jpg", "full_src": "crops/full_m1.jpg", "width": 240, "height": 140},
                "current": {"src": "crops/F001_vrv.png", "width": 240, "height": 140},
                "proposed": {"src": "crops/F001_prop.png", "width": 240, "height": 140},
                "xml_diff": "@@ -10,1 +10,1 @@\n-<note xml:id=\"n1\" pname=\"c\"/>\n+<note xml:id=\"n1\" pname=\"d\"/>",
                "proposal_hash": "a1b2c3d4e5f6",
                "visual_expected": True,
                "highlight_ids": ["n1"],
            },
            {
                "id": "F002",
                "label": "F002 — m.2 (p.1), st.2",
                "measure": 2,
                "staff": "st.2",
                "category": "ornament",
                "severity": "low",
                "confidence": "high",
                "verdict": "revised",
                "source_reading": "No arpeggio.",
                "current_reading": "Hidden single-note arpeg.",
                "proposed_fix": "Delete arpeg.",
                "xml_ids": ["a1"],
                "source": {"src": "crops/F002_facs.jpg"},
                "current": {"src": "crops/F002_vrv.png"},
                "proposed": {"src": "crops/F002_prop.png"},
                "xml_diff": "@@ -20,1 +20,0 @@\n-<arpeg xml:id=\"a1\"/>",
                "visual_expected": False,
                "deleted_ids": ["a1"],
                "highlight_ids": [],
            },
            {
                "id": "F003",
                "label": "F003 — m.4 (p.1), st.1",
                "measure": 4,
                "staff": "st.1",
                "category": "print_note",
                "severity": "low",
                "print_note": True,
                "source_reading": "Source omits dot on beat 3.",
                "current_reading": "MEI adds rhythmically required dot.",
                "proposed_fix": "No change.",
                "source": {"src": "crops/F003_facs.jpg"},
                "current": {"src": "crops/F003_vrv.png"},
            },
        ],
    }
    data.update(overrides)
    return data


def _write_spec(root: Path, data: dict) -> Path:
    path = root / "review_v2.json"
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return path


def test_v2_builds_three_pane_page_diffs_badges_prefill_and_all_systems(assets, tmp_path):
    out = tmp_path / "out_v2"
    report = rp.build_review_page(_write_spec(assets, v2_spec()), out)

    assert report["version"] == 2
    assert (report["cards"], report["encoding_findings"], report["print_notes"], report["rejected"]) == (3, 2, 1, 1)
    assert report["systems"] == 1
    assert {"index.html", "collation.css", "collation.js", "all_systems.html"} <= set(report["files"])
    assert (out / "all_systems.html").is_file()

    page = (out / "index.html").read_text(encoding="utf-8")
    # Default 3-pane layout for encoding findings, 2-pane for print note
    assert page.count('class="imgs three"') == 2
    assert page.count('class="imgs two"') == 1
    assert 'id="show-proposed" type="checkbox" checked' in page
    assert 'id="batch-apply"' in page and 'id="batch-undo"' in page
    # Escaped HTML in plain-text fields
    assert "Demo Concerto — Collation &lt;Review&gt;" in page
    assert "Beat 2 prints D4 &lt;sharp&gt;." in page
    # Visual metadata badge + auto-open XML diff on F002; deletion-only badge
    assert "XML metadata only" in page
    assert "Deletion only" in page
    assert '<details class="xmldiff" open data-default-open>' in page
    # Conventions, recheck banner, rejected table, all_systems link
    assert "<code>CONV-A</code>" in page
    assert "Rechecked &amp; confirmed false positive" in page
    assert "Rejected candidates (1)" in page
    assert 'href="all_systems.html"' in page

    runtime = json.loads(re.search(r'<script id="review-data" type="application/json">(.*?)</script>', page).group(1))
    assert runtime["storage_key"] == "demo-collation-v2"
    assert runtime["prefilled"] == {"F001": "apply"}
    assert [f["id"] for f in runtime["findings"]] == ["F001", "F002", "F003"]


def test_v2_is_default_when_version_omitted_and_findings_present(assets, tmp_path):
    data = v2_spec()
    del data["version"]
    out = tmp_path / "default_v2"
    report = rp.build_review_page(_write_spec(assets, data), out)
    assert report["version"] == 2
    assert (out / "collation.js").is_file()


def test_v2_missing_proposed_renders_placeholder(assets, tmp_path):
    data = v2_spec(findings=[
        {
            "id": "F010",
            "label": "F010 — m.1",
            "source": {"src": "crops/F001_facs.jpg"},
            "current": {"src": "crops/F001_vrv.png"},
        }
    ])
    out = tmp_path / "no_prop"
    rp.build_review_page(_write_spec(assets, data), out)
    page = (out / "index.html").read_text(encoding="utf-8")
    assert "Proposed crop unavailable" in page


def test_v2_cli_builds_and_refuses_existing_out(assets, tmp_path, capsys):
    spec_path = _write_spec(assets, v2_spec())
    out = tmp_path / "cli_v2"
    assert rp.main([str(spec_path), str(out)]) == 0
    stdout = capsys.readouterr().out
    assert "3 findings (2 encoding, 1 print notes, 1 rejected)" in stdout
    assert rp.main([str(spec_path), str(out)]) == 1
    assert "exists; each review goes into a new folder" in capsys.readouterr().err


def test_v2_schema_matches_builder_and_rejects_bad_specs(assets, tmp_path):
    jsonschema = pytest.importorskip("jsonschema")
    schema = json.loads(SCHEMA_V2.read_text(encoding="utf-8"))
    jsonschema.Draft7Validator.check_schema(schema)
    validator = jsonschema.Draft7Validator(schema)

    assert set(schema["properties"]) == v2._V2_KEYS
    assert set(schema["definitions"]["finding"]["properties"]) == v2._V2_FINDING_KEYS
    assert set(schema["definitions"]["image_ref"]["properties"]) == v2._V2_IMAGE_KEYS

    valid = v2_spec()
    assert not list(validator.iter_errors(valid))

    bad_cases = [
        {"unknown_key": 1},
        {"storage_key": "Bad Key"},
        {"findings": "not-a-list"},
        {"labels": {"bogus": "x"}},
        {"findings": [{"id": "F1", "label": "x", "severity": "extreme",
                       "source": {"src": "crops/F001_facs.jpg"},
                       "current": {"src": "crops/F001_vrv.png"}}]},
    ]
    for mut in bad_cases:
        bad = v2_spec(**mut)
        assert list(validator.iter_errors(bad)), f"schema unexpectedly accepted {mut}"
        with pytest.raises(rp.ReviewSpecError):
            rp.build_review_page(_write_spec(assets, bad), tmp_path / f"bad_{len(mut)}")

    # Versionless v2 spec is valid in BOTH Draft-07 schema and builder
    versionless = v2_spec()
    del versionless["version"]
    assert not list(validator.iter_errors(versionless))
    assert rp.build_review_page(_write_spec(assets, versionless), tmp_path / "versionless")["version"] == 2


def test_v2_allows_zero_active_findings_clean_review(assets, tmp_path):
    jsonschema = pytest.importorskip("jsonschema")
    schema = json.loads(SCHEMA_V2.read_text(encoding="utf-8"))
    validator = jsonschema.Draft7Validator(schema)
    clean = v2_spec(findings=[], marks_file=None)
    del clean["marks_file"]
    assert not list(validator.iter_errors(clean))
    out = tmp_path / "clean_v2"
    rep = rp.build_review_page(_write_spec(assets, clean), out)
    assert rep["cards"] == 0 and rep["rejected"] == 1
    page = (out / "index.html").read_text(encoding="utf-8")
    assert "No active findings" in page
    assert "Rejected candidates (1)" in page


def test_v2_rejects_active_content_attachments_in_sources_and_rechecks(assets, tmp_path):
    (assets / "evil.html").write_text("<script>alert(1)</script>", encoding="utf-8")
    (assets / "evil.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'/>", encoding="utf-8")
    bad = v2_spec(
        rechecks=[{"label": "F99", "reason": "fp", "evidence": "evil.html"}],
        findings=[{
            "id": "F1", "label": "F1",
            "source": {"src": "evil.svg", "full_src": "evil.html"},
            "current": {"src": "crops/F001_vrv.png"},
        }],
    )
    with pytest.raises(rp.ReviewSpecError) as exc:
        rp.build_review_page(_write_spec(assets, bad), tmp_path / "active_reject")
    joined = "\n".join(exc.value.problems)
    assert "rechecks[0].evidence" in joined
    assert "findings[0].source.src" in joined
    assert "findings[0].source.full_src" in joined


def test_v2_prefill_verifies_proposal_hash_and_renders_unaudited_systems(assets, tmp_path):
    (assets / "marks_hashed.txt").write_text(
        "Collation review:\n"
        "- F001 (m.1, pitch) [sha:aaaaaaaaaaaa]: apply\n"
        "- F002 (m.2, ornament) [sha:deadbeefcafe]: apply\n"
        "- F003 (m.3, pitch): apply\n"
        "- F004 (m.4, pitch) [sha:deadbeefcafe]: keep_mei\n"
        "- F005 (m.5, pitch) [sha:eeeeeeeeeeee]: apply\n",
        encoding="utf-8",
    )
    spec = v2_spec(
        marks_file="marks_hashed.txt",
        systems=[
            {
                "id": "sys-01",
                "label": "System 01 — audited clean",
                "source_image": "systems/sys_01_facs.jpg",
                "current_image": "systems/sys_01_vrv.png",
                "findings": [],
                "audited": True,
            },
            {
                "id": "sys-02",
                "label": "System 02 — not yet audited",
                "source_image": "systems/sys_01_facs.jpg",
                "current_image": "systems/sys_01_vrv.png",
                "findings": [],
                "audited": False,
            },
        ],
        findings=[
            {
                "id": "F001", "label": "F001", "proposal_hash": "aaaaaaaaaaaa",
                "source": {"src": "crops/F001_facs.jpg"}, "current": {"src": "crops/F001_vrv.png"},
            },
            {
                "id": "F002", "label": "F002", "proposal_hash": "bbbbbbbbbbbb",
                "source": {"src": "crops/F002_facs.jpg"}, "current": {"src": "crops/F002_vrv.png"},
            },
            {
                "id": "F003", "label": "F003", "proposal_hash": "cccccccccccc",
                "source": {"src": "crops/F003_facs.jpg"}, "current": {"src": "crops/F003_vrv.png"},
            },
            {
                "id": "F004", "label": "F004", "proposal_hash": "dddddddddddd",
                "source": {"src": "crops/F003_facs.jpg"}, "current": {"src": "crops/F003_vrv.png"},
            },
            {
                "id": "F005", "label": "F005 (no proposal hash)",
                "source": {"src": "crops/F003_facs.jpg"}, "current": {"src": "crops/F003_vrv.png"},
            },
        ],
    )
    out = tmp_path / "prefill_hash"
    rp.build_review_page(_write_spec(assets, spec), out)
    page = (out / "index.html").read_text(encoding="utf-8")
    runtime = json.loads(re.search(r'<script id="review-data" type="application/json">(.*?)</script>', page).group(1))
    # Only matching-hash apply (F001) and non-mutating keep_mei (F004) are carried forward;
    # mismatched (F002), unbound-mark (F003), and unhashed-card (F005) apply marks are refused.
    assert runtime["prefilled"] == {"F001": "apply", "F004": "keep_mei"}

    all_sys = (out / "all_systems.html").read_text(encoding="utf-8")
    assert "All clean" in all_sys
    assert "Not yet audited" in all_sys


def test_package_ships_v2_templates_schemas_and_camat_collate_script():
    project = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))
    assert project["project"]["scripts"]["camat-collate"] == "camat.collation.cli:main"
    pkg_data = project["tool"]["setuptools"]["package-data"]["camat"]
    for name in v2.V2_TEMPLATE_FILES:
        assert f"review_page_template/*{Path(name).suffix}" in pkg_data
        assert (REPO / "camat" / "review_page_template" / name).is_file()
    for schema_name in (
        "review-v2.schema.json",
        "collation-phase1.schema.json",
        "collation-phase2.schema.json",
        "collation-patches.schema.json",
    ):
        assert (REPO / "camat" / "schemas" / schema_name).is_file()
