"""Checks of the web-edition template and its builder on camat's own small example.

The example runs the PDF facsimile chain of :mod:`camat.pdf_facsimile` on
generated page images (no Poppler) and builds a site from its output; the IIIF
variant points the same surfaces at an image server.
"""
from __future__ import annotations

import ast
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import tomllib

from PIL import Image
import pytest

from camat import pdf_facsimile as pf
from camat import web_edition as we


REPO = Path(__file__).resolve().parents[1]
TEMPLATE = REPO / "camat" / "web_edition_template"
SCHEMA = REPO / "camat" / "schemas" / "site.schema.json"
SYSTEMS = {1: [[1, 2], [3]], 2: [[4, 5]]}


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def score(path: Path, bars: int = 5) -> Path:
    measures = []
    for n in range(1, bars + 1):
        notes = "".join(f'<note xml:id="n{n}-{i}" pname="{p}" oct="4" dur="4" />' for i, p in enumerate("cdef"))
        measures.append(f'          <measure xml:id="m{n}" n="{n}"><staff n="1"><layer n="1">{notes}</layer></staff></measure>')
    annot = ('          <annot xml:id="note-1" type="editorial" plist="#n2-1">'
             '<p>Bar 2: see <ref target="https://example.org/source">the source</ref>.</p></annot>')
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<mei xmlns="http://www.music-encoding.org/ns/mei" meiversion="5.1">\n'
        '  <meiHead><fileDesc><titleStmt><title>Example</title></titleStmt>'
        '<editionStmt><edition n="0.1">Example edition</edition></editionStmt>'
        '<pubStmt /></fileDesc></meiHead>\n'
        '  <music><body><mdiv n="1"><score>\n'
        '        <scoreDef meter.count="4" meter.unit="4"><staffGrp>'
        '<staffDef n="1" lines="5" clef.shape="G" clef.line="2" /></staffGrp></scoreDef>\n'
        '        <section>\n' + "\n".join(measures) + "\n" + annot + "\n"
        '        </section>\n      </score></mdiv></body></music>\n</mei>\n', encoding="utf-8")
    return path


def chain(root: Path) -> tuple[Path, Path]:
    """Page images, manual boxes and a linked MEI: the output of camat's PDF facsimile chain."""
    folder = root / "facsimiles" / "print"
    folder.mkdir(parents=True)
    pages = []
    for number, systems in SYSTEMS.items():
        image = folder / f"page-{number:04d}.png"
        Image.new("RGB", (320, 480), (250, 250, 250)).save(image)
        pages.append({"page_id": f"print-p{number:04d}", "pdf_page_number": number + 1, "image": image.name,
                      "width": 320, "height": 480, "sha256": sha(image), "printed_page": str(number + 2),
                      "role": "music", "mdiv": 1, "systems": systems})
        boxes = [{"ulx": 10 + i * 100, "uly": 20 + s * 150, "lrx": 105 + i * 100, "lry": 120 + s * 150}
                 for s, bars in enumerate(systems) for i, _ in enumerate(bars)]
        write_json(folder / "boxes" / f"print-p{number:04d}.json", {"measures": boxes})
    manifest = folder / "pages.json"
    write_json(manifest, {"schema_version": 1, "source_id": "print", "pdf": "print.pdf", "pdf_sha256": "f" * 64,
                          "page_count": 3, "dpi": 300, "renderer": "test renderer",
                          "coordinate_system": "image pixels; origin top-left; x right, y down", "pages": pages})
    pf.detect_measure_boxes(str(manifest))
    alignment = pf.build_measure_alignment(str(manifest))
    linked = root / "mei" / "example.mei"
    pf.integrate_pdf_facsimile(str(score(root / "input" / "example.mei")), str(manifest), str(alignment), str(linked))
    pf.write_page_breaks(str(linked), str(manifest), str(linked))
    return linked, manifest


def iiif_mei(root: Path, host: str = "iiif.example.org") -> Path:
    """The example MEI with each graphic an IIIF Image API request, as camat's IIIF integration writes it."""
    text = (root / "mei/example.mei").read_text(encoding="utf-8")
    text, count = re.subn(r'target="[^"]*/page-(\d{4})\.png"',
                          lambda m: f'target="https://{host}/iiif/print-{m[1]}/full/320,/0/default.jpg"', text)
    assert count == 2
    path = root / "iiif/example.mei"
    path.parent.mkdir(exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def iiif_config(root: Path, **changes) -> Path:
    iiif_mei(root)
    changes = {"works": [{"id": "I", "label": "I", "title": "Piece I", "mei": "iiif/example.mei"}],
               "facsimile": {"type": "iiif"}, **changes}
    return site_config(root, **changes)


def site_config(root: Path, **changes) -> Path:
    config = {
        "title": "Example <Edition> & Co",
        "description": "camat's small example",
        "subtitle": "After a print",
        "storage_prefix": "example-edition",
        "links": [{"text": "Source files", "url": "https://example.org/repo"}],
        "footer": "Encoding: CC BY 4.0.",
        "labels": {"work": "Piece"},
        "works": [{"id": "I", "label": "I", "title": "Piece I", "mei": "mei/example.mei"}],
        "facsimile": {"type": "pdf", "pages": "facsimiles/print/pages.json",
                      "pdf": {"url": "https://example.org/print.pdf", "text": "example.org"},
                      "images": {"copy": True, "confirm": "Show it only where the print is in the public domain."}},
    }
    config.update(changes)
    path = root / "site.json"
    write_json(path, config)
    return path


@pytest.fixture
def example(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    git_root = we._git_root

    def example_git_root(path: Path) -> Path | None:
        root = git_root(path)
        # Honor repository markers created inside the example, independent of
        # where pytest's temporary directories live.
        if path.is_relative_to(tmp_path) and root in tmp_path.parents:
            return None
        return root

    monkeypatch.setattr(we, "_git_root", example_git_root)
    chain(tmp_path)
    return tmp_path


def runtime_config(index: str) -> dict:
    match = re.search(r'<script type="application/json" id="site-config">(.*?)</script>', index, re.S)
    return json.loads(match[1])


def test_site_from_the_pdf_facsimile_chain(example):
    out = example / "public"
    report = we.build_site(site_config(example), out)
    assert report["files"] == [
        ".camat-site", ".nojekyll", "facsimile-pdf.js", "facsimile/page-0001.png", "facsimile/page-0002.png",
        "facsimile/pages.json", "index.html", "mei/example.mei", "viewer.css", "viewer.js", "works.json"]
    assert sorted(str(p.relative_to(out)) for p in out.rglob("*") if p.is_file()) == report["files"]
    assert report["works"] == [{"id": "I", "measures": 5, "measures_with_zone": 5, "measures_without_id": 0,
                                "notes": 1, "facsimile_pages": 2}]
    assert (out / "mei/example.mei").read_bytes() == (example / "mei/example.mei").read_bytes()
    assert sha(out / "facsimile/page-0001.png") == sha(example / "facsimiles/print/page-0001.png")
    for name in ("viewer.js", "viewer.css", "facsimile-pdf.js"):
        assert (out / name).read_bytes() == (TEMPLATE / name).read_bytes()

    index = (out / "index.html").read_text(encoding="utf-8")
    assert "<title>Example &lt;Edition&gt; &amp; Co</title>" in index
    assert '<a href="https://example.org/print.pdf">example.org</a>' in index
    assert '<p class="warning">Show it only where the print is in the public domain.</p>' in index
    assert 'id="pdf-input"' in index and 'id="scan-show"' in index and "pdf.js</a> 6.3.289" in index
    assert "<code>#I/1</code>" in index and '<main class="panes">' in index
    assert not re.search(r"\$[a-z_]", index)
    config = runtime_config(index)
    assert config["prefix"] == "example-edition" and config["labels"]["work"] == "Piece"
    assert config["labels"]["bar"] == "Bar" and config["verovio"]["breaks"] == "encoded"
    assert config["facsimile"] == {"type": "pdf", "pages": "facsimile/pages.json", "pdf": True,
                                   "images": {"url": "facsimile/", "confirm": True}}
    assert read_json(out / "works.json") == {"works": [
        {"id": "I", "label": "I", "title": "Piece I", "mei": "mei/example.mei"}]}
    pages = read_json(out / "facsimile/pages.json")
    assert pages["page_count"] == 3 and pages["pdf_sha256"] == "f" * 64
    assert set(pages["pages"][0]) == {"page_id", "image", "width", "height", "sha256", "pdf_page_number", "printed_page"}


def test_the_example_mei_has_what_the_viewer_reads(example):
    text = (example / "mei/example.mei").read_text(encoding="utf-8")
    # One zone per bar, page breaks pointing at surfaces, graphic sizes for the zone viewBox.
    assert text.count('<zone ') == 5 and text.count('<pb ') == 2
    assert re.search(r'<pb [^>]*facs="#surface-print-p0001"', text)
    assert re.search(r'<graphic [^>]*target="[^"]*page-0001.png"[^>]*width="320"[^>]*height="480"', text)
    assert re.search(r'<measure [^>]*n="4"[^>]*facs="#zone-print-p0002-001"', text)


def test_rebuild_replaces_an_earlier_build(example):
    out = example / "public"
    we.build_site(site_config(example), out)
    (out / "stale.txt").write_text("from an earlier build")
    report = we.build_site(site_config(example, facsimile=None), out)
    assert not (out / "stale.txt").exists() and not (out / "facsimile").exists()
    assert "facsimile-pdf.js" not in report["files"]
    assert not [p for p in example.iterdir() if p.name.startswith(".public")]


def _break(config: dict, example: Path) -> None:
    config["storage_prefix"] = "My Edition"


MUTATIONS = {
    "storage_prefix": (_break, "storage_prefix: expected lower-case"),
    "version": (lambda c, e: c.update(version=2), "version: expected 1, the only site config version"),
    "footer item": (lambda c, e: c.update(footer=["Encoding: ", 4]), "footer[1]: expected text or"),
    "footer link": (lambda c, e: c.update(footer=[{"text": "x", "url": "javascript:alert(1)"}]), "footer[0].url: expected an http(s) URL"),
    "unknown key": (lambda c, e: c.update(titel="x"), "titel: unknown key"),
    "duplicate id": (lambda c, e: c["works"].append(dict(c["works"][0], mei="input/example.mei")), "'I' is used twice"),
    "work id": (lambda c, e: c["works"][0].update(id="I/1"), "works[0].id: expected letters"),
    "missing MEI": (lambda c, e: c["works"][0].update(mei="mei/missing.mei"), "missing.mei does not exist"),
    "script link": (lambda c, e: c["links"][0].update(url="javascript:alert(1)"), "links[0].url: expected an http(s) URL"),
    "label": (lambda c, e: c["labels"].update(bars=3), "labels.bars: expected text"),
    "unknown label": (lambda c, e: c["labels"].update(movement="x"), "labels.movement: unknown key"),
    "ref_base": (lambda c, e: c.update(ref_base="https://example.org/mei"), "ref_base: expected a URL ending"),
    "type": (lambda c, e: c["facsimile"].update(type="tiff"), "facsimile.type: expected one of pdf, iiif"),
    "work_menu": (lambda c, e: c.update(work_menu="menu"), "work_menu: expected one of tabs, select, got 'menu'"),
    "url and copy": (lambda c, e: c["facsimile"]["images"].update(url="https://example.org/"), "give either url"),
    "http images": (lambda c, e: c["facsimile"]["images"].update(copy=False, url="http://example.org/"), "expected an https URL"),
    "pdf text without url": (lambda c, e: c["facsimile"].update(pdf={"text": "the library"}), "facsimile.pdf: expected true, or an object with url"),
    "no source": (lambda c, e: (c["facsimile"].update(pdf=False), c["facsimile"].pop("images")), "give pdf, images or both"),
    "image hash": (lambda c, e: Image.new("RGB", (320, 480), "white").save(e / "facsimiles/print/page-0002.png"),
                   "page-0002.png differs from its sha256"),
    "image not in pages.json": (lambda c, e: _rename_page(e), "shows 'page-0001.png', which is not in pages.json"),
    "page size": (lambda c, e: _resize_page(e), "is 320×480, its page image 640×960"),
    "dangling zone": (lambda c, e: _dangling(e), "@facs points at no zone or surface: zone-gone"),
}


def _rename_page(example: Path) -> None:
    path = example / "facsimiles/print/pages.json"
    data = read_json(path)
    data["pages"][0]["image"] = "renamed.png"
    write_json(path, data)


def _resize_page(example: Path) -> None:
    path = example / "facsimiles/print/pages.json"
    data = read_json(path)
    data["pages"][0].update(width=640, height=960)
    write_json(path, data)


def _dangling(example: Path) -> None:
    path = example / "mei/example.mei"
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace('facs="#zone-print-p0001-001"', 'facs="#zone-gone"', 1), encoding="utf-8")


@pytest.mark.parametrize("name", MUTATIONS)
def test_every_problem_is_reported_and_nothing_is_written(example, name):
    out = example / "public"
    we.build_site(site_config(example), out)
    before = sorted(p.relative_to(out) for p in out.rglob("*"))
    config = read_json(site_config(example))
    mutate, message = MUTATIONS[name]
    mutate(config, example)
    path = example / "site.json"
    write_json(path, config)
    with pytest.raises(we.SiteConfigError) as error:
        we.build_site(path, out)
    assert any(message in problem for problem in error.value.problems), error.value.problems
    assert sorted(p.relative_to(out) for p in out.rglob("*")) == before


def test_all_problems_come_in_one_report(example):
    config = read_json(site_config(example))
    config["storage_prefix"] = "Bad"
    config["works"][0]["mei"] = "nowhere.mei"
    with pytest.raises(we.SiteConfigError) as error:
        we.build_site(config, example / "public", base_dir=example)
    assert len(error.value.problems) == 2 and str(error.value).startswith("2 problems in the site config:")


def test_output_folder_rules(example):
    config = site_config(example)
    repo = example / "repo"
    (repo / ".git").mkdir(parents=True)
    with pytest.raises(we.SiteConfigError, match="inside the git repository"):
        we.build_site(config, repo / "docs")
    assert we.build_site(config, repo / "_site")["files"]
    with pytest.raises(we.SiteConfigError, match="contains the input"):
        we.build_site(config, example)
    with pytest.raises(we.SiteConfigError, match="contains the input"):
        we.build_site(config, example / "mei")
    foreign = example / "notes"
    foreign.mkdir()
    (foreign / "keep.txt").write_text("not a build")
    with pytest.raises(we.SiteConfigError, match="was not built by camat-build-site"):
        we.build_site(config, foreign)
    assert (foreign / "keep.txt").read_text() == "not a build"
    (example / "file").write_text("x")
    with pytest.raises(we.SiteConfigError, match="is not a folder"):
        we.build_site(config, example / "file")
    empty = example / "empty"
    empty.mkdir()
    assert we.build_site(config, empty)["files"]


def test_hosted_images_pdf_only_and_score_only_sites(example):
    hosted = {"type": "pdf", "pages": "facsimiles/print/pages.json",
              "images": {"url": "https://example.org/print", "button": "Show the page images"}}
    report = we.build_site(site_config(example, facsimile=hosted), example / "hosted")
    assert not [f for f in report["files"] if f.endswith(".png")]
    index = (example / "hosted/index.html").read_text(encoding="utf-8")
    assert runtime_config(index)["facsimile"]["images"] == {"url": "https://example.org/print/", "confirm": False}
    assert "Show the page images" in index and 'class="warning">' not in index and 'id="pdf-input"' not in index
    assert "pdf.js" not in index

    pdf_only = {"type": "pdf", "pages": "facsimiles/print/pages.json", "pdf": True}
    we.build_site(site_config(example, facsimile=pdf_only), example / "pdf-only")
    index = (example / "pdf-only/index.html").read_text(encoding="utf-8")
    assert 'id="scan-show"' not in index and "<p>Open your own copy of the PDF. It is read" in index

    report = we.build_site(site_config(example, facsimile=None, links=[], subtitle=""), example / "score-only")
    index = (example / "score-only/index.html").read_text(encoding="utf-8")
    assert '<main class="panes single">' in index and 'id="facs"' not in index
    assert runtime_config(index)["facsimile"] is None
    assert report["works"][0]["facsimile_pages"] == 2


def test_iiif_site(example):
    out = example / "public"
    report = we.build_site(iiif_config(example), out)
    assert report["files"] == [".camat-site", ".nojekyll", "facsimile-iiif.js", "index.html", "mei/example.mei",
                               "viewer.css", "viewer.js", "works.json"]
    assert report["works"][0]["facsimile_pages"] == 2 and report["works"][0]["measures_with_zone"] == 5
    assert (out / "facsimile-iiif.js").read_bytes() == (TEMPLATE / "facsimile-iiif.js").read_bytes()
    index = (out / "index.html").read_text(encoding="utf-8")
    assert runtime_config(index)["facsimile"] == {"type": "iiif", "confirm": False}
    assert 'id="scan-show" class="button">Show the facsimile</button>' in index
    assert "The page images load from iiif.example.org." in index
    assert 'class="warning">' not in index and "pdf.js" not in index and 'id="pdf-input"' not in index

    gated = {"type": "iiif", "confirm": "Images © the library.", "button": "Show the scans"}
    we.build_site(iiif_config(example, facsimile=gated), out)
    index = (out / "index.html").read_text(encoding="utf-8")
    assert runtime_config(index)["facsimile"] == {"type": "iiif", "confirm": True}
    assert '<p class="warning">Images © the library.</p>' in index and ">Show the scans</button>" in index


def _iiif_target(example: Path, old: str, new: str) -> None:
    path = example / "iiif/example.mei"
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


IIIF_MUTATIONS = {
    "local image": (lambda e: _iiif_target(e, "https://iiif.example.org/iiif/print-0001/full/320,/0/default.jpg",
                                           "../facsimiles/print/page-0001.png"),
                    "shows '../facsimiles/print/page-0001.png', not an https IIIF Image API request"),
    "http": (lambda e: _iiif_target(e, "https://iiif.example.org/iiif/print-0002", "http://iiif.example.org/iiif/print-0002"),
             "not an https IIIF Image API request"),
    "info.json": (lambda e: _iiif_target(e, "print-0001/full/320,/0/default.jpg", "print-0001/info.json"),
                  "not an https IIIF Image API request"),
    "no size": (lambda e: _iiif_target(e, 'width="320" height="480"', 'height="480"'),
                "needs the graphic's width and height in pixels"),
    "no page images": (lambda e: _iiif_target(e, 'facs="#surface-print-p0001"', "") or
                       _iiif_target(e, 'facs="#surface-print-p0002"', ""),
                       "no page break (<pb facs>) points at a surface with a IIIF image"),
}


@pytest.mark.parametrize("name", IIIF_MUTATIONS)
def test_iiif_problems(example, name):
    config = iiif_config(example)
    mutate, message = IIIF_MUTATIONS[name]
    mutate(example)
    with pytest.raises(we.SiteConfigError) as error:
        we.build_site(config, example / "public")
    assert any(message in problem for problem in error.value.problems), error.value.problems
    assert not (example / "public").exists()


def test_iiif_config_keys(example):
    config = read_json(iiif_config(example))
    config["facsimile"].update(pages="facsimiles/print/pages.json", confirm=1)
    with pytest.raises(we.SiteConfigError) as error:
        we.build_site(config, example / "public", base_dir=example)
    assert [p.split(" (")[0] for p in error.value.problems] == ["facsimile.pages: unknown key", "facsimile.confirm: expected text, got int"]


def test_work_menu(example):
    works = []
    for number in range(1, we.WORK_TABS_MAX + 2):
        shutil.copyfile(example / "mei/example.mei", example / f"mei/work-{number}.mei")
        works.append({"id": f"w{number}", "label": str(number), "title": f"Work {number}", "mei": f"mei/work-{number}.mei"})
    cases = [(works[:we.WORK_TABS_MAX], {}, "tabs"), (works, {}, "select"),
             (works, {"work_menu": "tabs"}, "tabs"), (works[:2], {"work_menu": "select"}, "select")]
    for chosen, extra, menu in cases:
        we.build_site(site_config(example, works=chosen, facsimile=None, **extra), example / "public")
        index = (example / "public/index.html").read_text(encoding="utf-8")
        if menu == "tabs":
            assert '<div class="tabs" id="works" role="tablist" aria-label="Piece" hidden></div>' in index
        else:
            assert '<label class="work-select" hidden>Piece <select id="works"></select></label>' in index
        assert len(read_json(example / "public/works.json")["works"]) == len(chosen)


def test_dict_config_uses_base_dir(example):
    config = read_json(site_config(example))
    with pytest.raises(we.SiteConfigError, match="does not exist"):
        we.build_site(config, example / "public", base_dir=example / "elsewhere")
    assert we.build_site(config, example / "public", base_dir=example)["works"][0]["measures"] == 5


def test_cli(example, capsys):
    assert we.main([str(site_config(example)), str(example / "public")]) == 0
    output = capsys.readouterr().out
    assert "1 work, 5 bars (5 with a zone), 11 files" in output and "python -m http.server -d" in output
    assert we.main([str(site_config(example, storage_prefix="")), str(example / "public")]) == 1
    error = capsys.readouterr().err
    assert error.startswith("camat-build-site: 1 problem in the site config:") and "storage_prefix" in error
    assert we.main([str(example / "missing.json"), str(example / "public")]) == 1
    assert "cannot read the site config" in capsys.readouterr().err


def test_footer_links_version_and_schema_key(example):
    footer = ["Encoding: ", {"text": "CC BY 4.0", "url": "https://creativecommons.org/licenses/by/4.0/"}, " & more."]
    config = site_config(example, footer=footer, version=1, **{"$schema": "site.schema.json"})
    we.build_site(config, example / "public")
    index = (example / "public/index.html").read_text(encoding="utf-8")
    assert ('<p>Encoding: <a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a> &amp; more.</p>'
            in index)


def _schema_keys(node: dict) -> set[str]:
    return set(node["properties"])


def _anchored(pattern: re.Pattern) -> str:
    return "^" + pattern.pattern.removesuffix(r"\Z") + "$"


def test_schema_has_the_builders_keys_and_patterns():
    schema = read_json(SCHEMA)
    top, defs = schema["properties"], schema["definitions"]
    assert _schema_keys(schema) == we._KEYS
    assert set(schema["required"]) == {"title", "storage_prefix", "works"}
    assert _schema_keys(top["works"]["items"]) == we._WORK_KEYS
    assert {key: value["default"] for key, value in top["labels"]["properties"].items()} == we.LABELS
    assert _schema_keys(defs["pdf_facsimile"]) == we._PDF_KEYS
    assert _schema_keys(defs["pdf_facsimile"]["properties"]["pdf"]["anyOf"][1]) == we._PDF_LINK_KEYS
    assert _schema_keys(defs["pdf_facsimile"]["properties"]["images"]) == we._IMAGES_KEYS
    assert _schema_keys(defs["iiif_facsimile"]) == we._IIIF_KEYS
    types = [defs[ref["$ref"].rsplit("/", 1)[1]]["properties"]["type"]["const"]
             for ref in top["facsimile"]["oneOf"] if "$ref" in ref]
    assert tuple(types) == we.FACSIMILE_TYPES
    assert tuple(top["work_menu"]["enum"]) == we.WORK_MENUS
    assert top["storage_prefix"]["pattern"] == _anchored(we._PREFIX)
    assert top["works"]["items"]["properties"]["id"]["pattern"] == _anchored(we._WORK_ID)
    assert top["lang"]["pattern"] == _anchored(we._LANG)


# Mutations of the config alone that the schema catches too; the others need the files.
SCHEMA_CATCHES = ["storage_prefix", "version", "footer item", "unknown key", "work id", "label", "unknown label",
                  "ref_base", "type", "work_menu", "url and copy", "http images", "no source", "pdf text without url"]


def _guide_configs() -> list[dict]:
    """The guide's JSON examples; a "facsimile" fragment goes into a minimal config."""
    text = (REPO / "docs/guides/web-edition.md").read_text(encoding="utf-8")
    configs = []
    for block in re.findall(r"```json\n(.*?)```", text, re.S):
        if block.lstrip().startswith('"'):
            block = '{"title": "T", "storage_prefix": "t", "works": [{"id": "a", "mei": "a.mei"}], ' + block + "}"
        configs.append(json.loads(block))
    return configs


def test_schema_accepts_what_the_builder_accepts_and_refuses_its_mistakes(example):
    jsonschema = pytest.importorskip("jsonschema")
    validator = jsonschema.Draft7Validator(read_json(SCHEMA))
    jsonschema.Draft7Validator.check_schema(validator.schema)
    good = [read_json(site_config(example)), read_json(iiif_config(example)),
            read_json(site_config(example, facsimile=None, ref_base=None, version=1,
                                  footer=["a", {"text": "b", "url": "https://example.org/"}])),
            read_json(site_config(example, facsimile={"type": "pdf", "pages": "p.json", "pdf": True})),
            read_json(site_config(example, facsimile={"type": "pdf", "pages": "p.json",
                                                      "images": {"url": "https://example.org/", "copy": False}})),
            *_guide_configs()]
    assert len(good) >= 8
    for config in good:
        assert not list(validator.iter_errors(config)), config
    for name in SCHEMA_CATCHES:
        config = read_json(site_config(example))
        MUTATIONS[name][0](config, example)
        assert list(validator.iter_errors(config)), name


def test_template_files_are_package_data_and_the_cli_is_declared():
    project = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))
    globs = project["tool"]["setuptools"]["package-data"]["camat"]
    shipped = sorted(p.name for p in TEMPLATE.iterdir() if p.is_file())
    assert shipped == sorted(we.TEMPLATE_FILES)
    for name in shipped:
        assert any(Path("web_edition_template", name).match(glob) for glob in globs), name
    assert any(Path("schemas", SCHEMA.name).match(glob) for glob in globs)
    assert project["project"]["scripts"]["camat-build-site"] == "camat.web_edition:main"


def _code_cells(name: str) -> dict[str, str]:
    notebook = read_json(REPO / "notebooks" / name)
    return {cell.get("id", str(i)): "".join(cell["source"])
            for i, cell in enumerate(notebook["cells"]) if cell["cell_type"] == "code"}


def test_notebook_is_clean_and_its_presets_match_the_tutorials():
    from camat import pdf_facsimile_guided as guided
    from camat.facsimile_viewer import resolve_repo_path

    notebook = read_json(REPO / "notebooks" / "mei_web_edition.ipynb")
    assert all(cell.get("execution_count") is None and not cell.get("outputs")
               for cell in notebook["cells"] if cell["cell_type"] == "code")
    assert "widgets" not in notebook.get("metadata", {})
    cells = _code_cells("mei_web_edition.ipynb")
    assert 'RESULT = "pdf"' in cells["settings"] and "PREVIEW_PORT = 0" in cells["settings"]
    assert "STOP_PREVIEW = False" in cells["stop"]
    assert '"127.0.0.1"' in cells["preview"]
    assert not any("/home/" in code or "/Users/" in code for code in cells.values())

    assign = next(node for node in ast.parse(cells["check"]).body
                  if isinstance(node, ast.Assign) and node.targets[0].id == "RESULTS")
    presets = ast.literal_eval(assign.value)
    assert set(presets) == {"pdf", "iiif", "guided"}
    for preset in presets.values():
        tutorial = "\n".join(_code_cells(preset["notebook"]).values())
        assert preset["folder"] in tutorial, preset["notebook"]
        assert (REPO / preset["example"]).is_file()
    assert "_pdf_facs_breaks" in "\n".join(_code_cells(presets["pdf"]["notebook"]).values())
    assert "_facs_zones" in "\n".join(_code_cells(presets["iiif"]["notebook"]).values())
    folder = resolve_repo_path(presets["guided"]["folder"])
    assert guided._result_path(presets["guided"]["example"], folder) == folder / presets["guided"]["mei"]
    assert guided._folders(folder)["pages_json"] == folder / presets["guided"]["pages"]


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js required")
@pytest.mark.parametrize("name", ["viewer.js", "facsimile-pdf.js", "facsimile-iiif.js"])
def test_viewer_modules_parse(name, tmp_path):
    # node --check reads .mjs as an ES module, as the browser does.
    module = tmp_path / (Path(name).stem + ".mjs")
    shutil.copyfile(TEMPLATE / name, module)
    result = subprocess.run(["node", "--check", str(module)], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js required")
def test_facsimile_adapters_draw_at_device_pixel_size(tmp_path):
    # draw(surface, width, height, …) must size the bitmap to that box, not derive
    # height from width; IIIF must request by the width passed in.
    for name in ("facsimile-pdf.js", "facsimile-iiif.js"):
        shutil.copyfile(TEMPLATE / name, tmp_path / (Path(name).stem + ".mjs"))
    script = tmp_path / "draw_size.mjs"
    script.write_text(
        r"""
const els = {
  "facs-warning": { hidden: true, textContent: "" },
  "scan-show": { addEventListener() {} },
};
const $ = (id) => els[id];
const canvases = [];
globalThis.document = {
  createElement(tag) {
    if (tag !== "canvas") throw new Error(`unexpected element: ${tag}`);
    const c = { width: 0, height: 0, getContext: () => ({ imageSmoothingQuality: "", drawImage() {} }) };
    canvases.push(c);
    return c;
  },
  createDocumentFragment: () => ({ append() {} }),
};
globalThis.createImageBitmap = async () => ({ width: 200, height: 400 });
const imageSrcs = [];
globalThis.Image = class {
  constructor() { this.naturalWidth = 2000; this.naturalHeight = 4000; }
  set src(url) { this._src = url; imageSrcs.push(url); }
  get src() { return this._src; }
  decode() { return Promise.resolve(); }
};
const imageBytes = new ArrayBuffer(8);
const HASH = [...new Uint8Array(await crypto.subtle.digest("SHA-256", imageBytes))]
  .map((b) => b.toString(16).padStart(2, "0")).join("");
globalThis.fetch = async (url) => {
  if (String(url).endsWith("pages.json")) {
    return {
      ok: true,
      json: async () => ({
        page_count: 1, pdf_sha256: HASH,
        pages: [{ image: "page-0001.png", sha256: HASH, pdf_page_number: 1, printed_page: 1 }],
      }),
    };
  }
  return { ok: true, arrayBuffer: async () => imageBytes };
};

const width = 100, height = 37; // 37 ≠ round(100 × surfaceHeight / surfaceWidth)
const surface = {
  id: "s1", file: "page-0001.png", width: 2000, height: 4000, n: "1",
  target: "https://example.org/iiif/page/full/2000,/0/default.jpg",
};
const core = {
  config: null, labels: {}, $, storageKey: (n) => n,
  showError() {}, show() {}, render() {},
};

const { create: createPdf } = await import("./facsimile-pdf.mjs");
core.config = { type: "pdf", pages: "pages.json", images: { url: "https://example.org/", confirm: false } };
const pdf = createPdf(core);
await pdf.restore();
const pdfCanvas = await pdf.draw(surface, width, height, () => false);
if (!pdfCanvas || pdfCanvas.width !== width || pdfCanvas.height !== height) {
  throw new Error(`pdf draw size ${pdfCanvas?.width}x${pdfCanvas?.height}, expected ${width}x${height}`);
}

const { create: createIiif } = await import("./facsimile-iiif.mjs");
core.config = { type: "iiif", confirm: false };
const iiif = createIiif(core);
iiif.restore();
const iiifCanvas = await iiif.draw(surface, width, height);
if (!iiifCanvas || iiifCanvas.width !== width || iiifCanvas.height !== height) {
  throw new Error(`iiif draw size ${iiifCanvas?.width}x${iiifCanvas?.height}, expected ${width}x${height}`);
}
const requested = imageSrcs.find((u) => u.includes("/full/"));
if (!requested || !requested.includes("/full/500,/")) {
  throw new Error(`iiif URL width not from device width: ${requested}`);
}
""",
        encoding="utf-8",
    )
    result = subprocess.run(["node", str(script)], capture_output=True, text=True, cwd=tmp_path)
    assert result.returncode == 0, result.stderr or result.stdout


def test_verovio_defaults_and_review_inheritance():
    from camat import review_page as rp

    assert we.VEROVIO_OPTIONS["spacingStaff"] == 14
    assert we.VEROVIO_OPTIONS["spacingBraceGroup"] == 16
    assert we.VEROVIO_OPTIONS["dynamDist"] == 1.5
    assert "pageWidth" not in we.VEROVIO_OPTIONS
    assert we.VEROVIO_OPTIONS["condense"] == "none"
    assert rp.VEROVIO_OPTIONS["spacingStaff"] == 14
    assert rp.VEROVIO_OPTIONS["spacingBraceGroup"] == 16
    assert rp.VEROVIO_OPTIONS["dynamDist"] == 1.5
    assert rp.VEROVIO_OPTIONS["breaks"] == "auto" and rp.VEROVIO_OPTIONS["scale"] == 50


def test_viewer_css_polish_and_guide_note_position():
    css = (TEMPLATE / "viewer.css").read_text(encoding="utf-8")
    assert '.score svg.definition-scale { font-family: "Times New Roman", "Liberation Serif", "Nimbus Roman", Times, serif; }' in css
    assert "white-space: nowrap;" in css and "text-overflow: ellipsis;" in css
    assert "@media (max-width: 600px)" in css
    assert "scrollbar-gutter: stable;" in css and "overflow-anchor: none;" in css
    assert "max-width: 1600px;" in css and "minmax(0, 1.15fr) minmax(0, 1fr)" in css

    guide = (REPO / "docs/guides/web-edition.md").read_text(encoding="utf-8")
    assert "editorial notes (`<annot>`) appear below the score" in guide
    assert "appear beside the score" not in guide


def test_verovio_pin_and_checker_offline_and_mocked_online(tmp_path, monkeypatch):
    import importlib.util
    import sys

    spec = importlib.util.spec_from_file_location("check_verovio_pin", REPO / "scripts/check_verovio_pin.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, mod)
    spec.loader.exec_module(mod)

    status, problems = mod.check_offline()
    assert problems == []
    assert status.viewer_version and status.guide_version == status.viewer_version
    assert mod.validate_sri_format(status.viewer_sri)

    # Planted failure 1: corrupted SRI fails offline check.
    bad_viewer = tmp_path / "viewer.js"
    bad_guide = tmp_path / "web-edition.md"
    shutil.copyfile(TEMPLATE / "viewer.js", bad_viewer)
    shutil.copyfile(REPO / "docs/guides/web-edition.md", bad_guide)
    bad_viewer.write_text(
        bad_viewer.read_text(encoding="utf-8").replace(status.viewer_sri, "sha384-not-valid"),
        encoding="utf-8",
    )
    _, bad_problems = mod.check_offline(bad_viewer, bad_guide)
    assert any("VEROVIO_SRI" in p for p in bad_problems)

    # Planted failure 2: doc/template version mismatch fails offline check.
    shutil.copyfile(TEMPLATE / "viewer.js", bad_viewer)
    bad_guide.write_text(
        bad_guide.read_text(encoding="utf-8").replace(
            f"Verovio {status.viewer_version} loads from jsDelivr",
            "Verovio 0.0.0 loads from jsDelivr",
        ),
        encoding="utf-8",
    )
    _, mismatch_problems = mod.check_offline(bad_viewer, bad_guide)
    assert any("version mismatch" in p for p in mismatch_problems)

    # Planted failure 3: missing guide marker fails update_pin before writing viewer.js.
    viewer_before = bad_viewer.read_text(encoding="utf-8")
    bad_guide.write_text("No jsDelivr pin line here.\n", encoding="utf-8")
    fake_bundle = b"/* verovio wasm stub */" * 100
    expected_sri = mod.compute_sri(fake_bundle)

    def mock_fetch(url: str) -> bytes:
        if url == mod.NPM_LATEST_URL:
            return json.dumps({"version": "6.5.0"}).encode("utf-8")
        if "verovio@6.5.0" in url:
            return fake_bundle
        raise AssertionError(f"unexpected url: {url}")

    with pytest.raises(ValueError, match="web-edition.md"):
        mod.update_pin(None, viewer_path=bad_viewer, guide_path=bad_guide, fetcher=mock_fetch)
    assert bad_viewer.read_text(encoding="utf-8") == viewer_before

    # Mocked online verify + update roundtrip (including planted online SRI mismatch).
    shutil.copyfile(REPO / "docs/guides/web-edition.md", bad_guide)
    _, online_bad = mod.check_online(bad_viewer, bad_guide, fetcher=lambda _url: fake_bundle)
    assert any("SRI mismatch" in p for p in online_bad)

    release, changed = mod.update_pin(None, viewer_path=bad_viewer, guide_path=bad_guide, fetcher=mock_fetch)
    assert release.version == "6.5.0" and release.sri == expected_sri
    assert set(changed) == {bad_viewer, bad_guide}
    updated_status, updated_problems = mod.check_online(
        bad_viewer, bad_guide, strict_latest=True, fetcher=mock_fetch
    )
    assert updated_problems == []
    assert updated_status.viewer_version == "6.5.0" and updated_status.guide_version == "6.5.0"


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js required")
def test_prepare_render_mei_condenses_only_mspace_and_renders_in_verovio(tmp_path):
    import xml.etree.ElementTree as ET

    verovio = pytest.importorskip("verovio")
    shutil.copyfile(TEMPLATE / "viewer.js", tmp_path / "viewer.mjs")

    def xml_to_tree(xml_text: str) -> dict:
        def convert(el: ET.Element) -> dict:
            ns = el.tag[1:].split("}", 1)[0] if el.tag.startswith("{") else ""
            local = el.tag.split("}", 1)[-1]
            attrs = {}
            for k, v in el.attrib.items():
                if k.startswith("{http://www.w3.org/XML/1998/namespace}"):
                    attrs["xml:" + k.split("}", 1)[1]] = v
                else:
                    attrs[k.split("}", 1)[-1]] = v
            return {
                "ns": ns,
                "local": local,
                "attrs": attrs,
                "text": el.text or "",
                "children": [convert(c) for c in el],
            }

        return convert(ET.fromstring(xml_text))

    def make_mei(section_xml: str, scoredef_attr: str = "") -> str:
        return (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<mei xmlns="http://www.music-encoding.org/ns/mei" meiversion="5.1">\n'
            "  <meiHead><fileDesc><titleStmt><title>T</title></titleStmt><pubStmt/></fileDesc></meiHead>\n"
            "  <music><body><mdiv n=\"1\"><score>\n"
            f'    <scoreDef meter.count="4" meter.unit="4"{scoredef_attr}><staffGrp>\n'
            '      <staffDef n="1" lines="5" clef.shape="G" clef.line="2"/>\n'
            '      <staffDef n="2" lines="5" clef.shape="G" clef.line="2"/>\n'
            '      <staffDef n="3" lines="5" clef.shape="F" clef.line="4"/>\n'
            "    </staffGrp></scoreDef>\n"
            f"    <section>{section_xml}</section>\n"
            "  </score></mdiv></body></music>\n"
            "</mei>\n"
        )

    normal_mei = make_mei(
        '<pb n="1"/><measure xml:id="m1" n="1">'
        '<staff n="1"><layer n="1"><note pname="c" oct="4" dur="1"/></layer></staff>'
        '<staff n="2"><layer n="1"><mRest/></layer></staff>'
        '<staff n="3"><layer n="1"><rest dur="2"/><rest dur="2"/></layer></staff>'
        "</measure>"
    )
    mixed_mei = make_mei(
        '<pb n="1"/>'
        '<measure xml:id="m1" n="1">'
        '<staff n="1"><layer n="1"><note pname="c" oct="4" dur="1"/></layer></staff>'
        '<staff n="2"><layer n="1"><mRest/></layer></staff>'
        '<staff n="3"><layer n="1"><mSpace/></layer></staff>'
        "</measure><sb/>"
        '<measure xml:id="m2" n="2">'
        '<staff n="1"><layer n="1"><note pname="d" oct="4" dur="1"/></layer></staff>'
        '<staff n="2"><layer n="1"><rest dur="2"/><rest dur="2"/></layer></staff>'
        '<staff n="3"><layer n="1"><mSpace/></layer></staff>'
        "</measure>"
    )
    ending_mei = make_mei(
        '<pb n="1"/>'
        '<measure xml:id="m1" n="1">'
        '<staff n="1"><layer n="1"><note pname="c" oct="4" dur="1"/></layer></staff>'
        '<staff n="2"><layer n="1"><mRest/></layer></staff>'
        '<staff n="3"><layer n="1"><mSpace/></layer></staff>'
        "</measure>"
        '<ending n="1"><measure xml:id="m2" n="2">'
        '<staff n="1"><layer n="1"><note pname="d" oct="4" dur="1"/></layer></staff>'
        '<staff n="2"><layer n="1"><mRest/></layer></staff>'
        '<staff n="3"><layer n="1"><note pname="g" oct="3" dur="1"/></layer></staff>'
        "</measure></ending>"
    )
    nested_section_mei = make_mei(
        '<pb n="1"/>'
        '<measure xml:id="m1" n="1">'
        '<staff n="1"><layer n="1"><note pname="c" oct="4" dur="1"/></layer></staff>'
        '<staff n="2"><layer n="1"><mRest/></layer></staff>'
        '<staff n="3"><layer n="1"><mSpace/></layer></staff>'
        "</measure>"
        '<section><measure xml:id="m2" n="2">'
        '<staff n="1"><layer n="1"><note pname="d" oct="4" dur="1"/></layer></staff>'
        '<staff n="2"><layer n="1"><mRest/></layer></staff>'
        '<staff n="3"><layer n="1"><note pname="g" oct="3" dur="1"/></layer></staff>'
        "</measure></section>"
    )
    wrapped_rests_mei = make_mei(
        '<pb n="1"/>'
        '<measure xml:id="m1" n="1">'
        '<staff n="1"><layer n="1"><note pname="c" oct="4" dur="1"/></layer></staff>'
        '<staff n="2"><layer n="1"><tuplet num="3" numbase="2"><rest dur="2"/><rest dur="2"/><rest dur="2"/></tuplet></layer></staff>'
        '<staff n="3"><layer n="1"><mSpace/></layer></staff>'
        "</measure><sb/>"
        '<measure xml:id="m2" n="2">'
        '<staff n="1"><layer n="1"><note pname="d" oct="4" dur="1"/></layer></staff>'
        '<staff n="2"><layer n="1"><beam><rest dur="8"/><rest dur="8"/></beam><rest dur="4"/><rest dur="2"/></layer></staff>'
        '<staff n="3"><layer n="1"><mSpace/></layer></staff>'
        "</measure>"
    )
    all_mspace_sys_mei = make_mei(
        '<pb n="1"/>'
        '<measure xml:id="m1" n="1">'
        '<staff n="1"><layer n="1"><note pname="c" oct="4" dur="1"/></layer></staff>'
        '<staff n="2"><layer n="1"><mSpace/></layer></staff>'
        '<staff n="3"><layer n="1"><mSpace/></layer></staff>'
        "</measure><sb/>"
        '<measure xml:id="m2" n="2">'
        '<staff n="1"><layer n="1"><mSpace/></layer></staff>'
        '<staff n="2"><layer n="1"><mSpace/></layer></staff>'
        '<staff n="3"><layer n="1"><mSpace/></layer></staff>'
        "</measure>"
    )
    opt_false_mei = make_mei(
        '<pb n="1"/>'
        '<measure xml:id="m1" n="1">'
        '<staff n="1"><layer n="1"><note pname="c" oct="4" dur="1"/></layer></staff>'
        '<staff n="2"><layer n="1"><mRest/></layer></staff>'
        '<staff n="3"><layer n="1"><mSpace/></layer></staff>'
        "</measure>",
        scoredef_attr=' optimize="false"',
    )

    cases = {
        "normal": {"xml": normal_mei, "tree": xml_to_tree(normal_mei), "opts": we.VEROVIO_OPTIONS},
        "mixed": {"xml": mixed_mei, "tree": xml_to_tree(mixed_mei), "opts": we.VEROVIO_OPTIONS},
        "ending": {"xml": ending_mei, "tree": xml_to_tree(ending_mei), "opts": we.VEROVIO_OPTIONS},
        "nested_section": {"xml": nested_section_mei, "tree": xml_to_tree(nested_section_mei), "opts": we.VEROVIO_OPTIONS},
        "wrapped_rests": {"xml": wrapped_rests_mei, "tree": xml_to_tree(wrapped_rests_mei), "opts": we.VEROVIO_OPTIONS},
        "all_mspace_sys": {"xml": all_mspace_sys_mei, "tree": xml_to_tree(all_mspace_sys_mei), "opts": we.VEROVIO_OPTIONS},
        "opt_false": {"xml": opt_false_mei, "tree": xml_to_tree(opt_false_mei), "opts": we.VEROVIO_OPTIONS},
        "explicit_condense": {"xml": mixed_mei, "tree": xml_to_tree(mixed_mei), "opts": {**we.VEROVIO_OPTIONS, "condense": "auto"}},
        "auto_breaks": {"xml": mixed_mei, "tree": xml_to_tree(mixed_mei), "opts": {**we.VEROVIO_OPTIONS, "breaks": "auto"}},
    }
    (tmp_path / "cases.json").write_text(json.dumps(cases), encoding="utf-8")

    runner = tmp_path / "run_prepare.mjs"
    runner.write_text(
        r"""
import fs from "node:fs";
import { prepareRenderMei } from "./viewer.mjs";

class Elem {
  constructor(ns, local, attrs = {}, text = "") {
    this.namespaceURI = ns;
    this.localName = local;
    this.attrs = { ...attrs };
    this.text = text;
    this.children = [];
    this.parentElement = null;
  }
  getAttribute(name) { return Object.prototype.hasOwnProperty.call(this.attrs, name) ? this.attrs[name] : null; }
  setAttribute(name, value) { this.attrs[name] = String(value); }
  append(...nodes) {
    for (const node of nodes) { node.parentElement = this; this.children.push(node); }
  }
  getElementsByTagName(name) {
    const out = [];
    const visit = (el) => {
      for (const ch of el.children) {
        if (ch.localName === name) out.push(ch);
        visit(ch);
      }
    };
    visit(this);
    return out;
  }
  cloneNode(deep) {
    const copy = new Elem(this.namespaceURI, this.localName, this.attrs, this.text);
    if (deep) for (const ch of this.children) copy.append(ch.cloneNode(true));
    return copy;
  }
}

class Doc {
  constructor(root) { this.documentElement = root; }
  getElementsByTagName(name) {
    const out = this.documentElement.localName === name ? [this.documentElement] : [];
    return out.concat(this.documentElement.getElementsByTagName(name));
  }
  createElementNS(ns, local) { return new Elem(ns, local); }
  cloneNode(deep) { return new Doc(this.documentElement.cloneNode(deep)); }
}

function build(node) {
  const el = new Elem(node.ns, node.local, node.attrs, node.text);
  for (const ch of node.children) el.append(build(ch));
  return el;
}

function serialize(el, isRoot = false) {
  const attrs = [];
  if (isRoot && el.namespaceURI) attrs.push(`xmlns="${el.namespaceURI}"`);
  for (const [k, v] of Object.entries(el.attrs)) {
    const esc = String(v).replace(/&/g, "&amp;").replace(/"/g, "&quot;").replace(/</g, "&lt;");
    attrs.push(`${k}="${esc}"`);
  }
  const open = attrs.length ? `<${el.localName} ${attrs.join(" ")}` : `<${el.localName}`;
  if (!el.children.length && !el.text) return `${open}/>`;
  return `${open}>${el.text}${el.children.map((c) => serialize(c, false)).join("")}</${el.localName}>`;
}

globalThis.XMLSerializer = class {
  serializeToString(doc) { return '<?xml version="1.0" encoding="UTF-8"?>\n' + serialize(doc.documentElement, true); }
};

const cases = JSON.parse(fs.readFileSync("cases.json", "utf8"));
const results = {};
for (const [name, c] of Object.entries(cases)) {
  const doc = new Doc(build(c.tree));
  const before = new XMLSerializer().serializeToString(doc);
  const res = prepareRenderMei(doc, c.xml, c.opts);
  const after = new XMLSerializer().serializeToString(doc);
  results[name] = {
    condense: res.condense,
    renderText: res.renderText,
    sameInput: res.renderText === c.xml,
    archivalUnmutated: before === after,
  };
}
fs.writeFileSync("results.json", JSON.stringify(results));
""",
        encoding="utf-8",
    )
    proc = subprocess.run(["node", str(runner)], capture_output=True, text=True, cwd=tmp_path)
    assert proc.returncode == 0, proc.stderr or proc.stdout
    results = read_json(tmp_path / "results.json")

    for name, res in results.items():
        assert res["archivalUnmutated"], f"{name}: prepareRenderMei mutated archival doc"

    assert results["normal"]["condense"] is False and results["normal"]["sameInput"] is True
    assert results["ending"]["condense"] is False and results["ending"]["sameInput"] is True
    assert results["nested_section"]["condense"] is False and results["nested_section"]["sameInput"] is True
    assert results["explicit_condense"]["condense"] is False and results["explicit_condense"]["sameInput"] is True
    assert results["auto_breaks"]["condense"] is False and results["auto_breaks"]["sameInput"] is True

    verovio.enableLog(verovio.LOG_OFF)
    svg_ns = {"s": "http://www.w3.org/2000/svg"}

    def rendered_staves(mei_text: str) -> list[int]:
        tk = verovio.toolkit()
        tk.setOptions({**we.VEROVIO_OPTIONS, "condense": "auto", "condenseFirstPage": True})
        assert tk.loadData(mei_text)
        svg = ET.fromstring(tk.renderToSVG(1))
        return [
            len(sys_el.findall("./s:g[@class='measure']", svg_ns)[0].findall("./s:g[@class='staff']", svg_ns))
            for sys_el in svg.findall(".//s:g[@class='system']", svg_ns)
        ]

    # Mixed flat 3-staff score: staff 3 (<mSpace/>) hides, staff 2 (<mRest/> & <rest/>) stays pinned.
    assert results["mixed"]["condense"] is True
    assert rendered_staves(results["mixed"]["renderText"]) == [2, 2]

    # Rests wrapped inside <tuplet> or <beam> must also be pinned and remain visible.
    assert results["wrapped_rests"]["condense"] is True
    assert rendered_staves(results["wrapped_rests"]["renderText"]) == [2, 2]

    # All-mSpace second system must stay at 1 visible staff rather than collapsing to 0.
    assert results["all_mspace_sys"]["condense"] is True
    assert rendered_staves(results["all_mspace_sys"]["renderText"]) == [1, 1]

    # Explicit scoreDef optimize="false" is overridden only in the cloned render DOM.
    assert results["opt_false"]["condense"] is True
    assert rendered_staves(results["opt_false"]["renderText"]) == [2]


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js required")
def test_viewer_status_tooltip_and_raf_resize_wiring():
    js = (TEMPLATE / "viewer.js").read_text(encoding="utf-8")
    assert "out.title = id ? `${text} · ${id}` : text;" in js
    assert "$('status').title = $('status').textContent;" in js
    assert "cancelAnimationFrame(resizeFrame);" in js
    assert "resizeFrame = requestAnimationFrame(() => renderFacsimile());" in js

