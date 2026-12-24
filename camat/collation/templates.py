"""Sync model-agnostic multi-model validation templates & schemas into a target folder."""
from __future__ import annotations

from importlib.resources import files
import json
from pathlib import Path

from .. import __version__
from .patches import sha256_bytes

TEMPLATE_FILES = (
    "README.md",
    "phase1_audit_prompt.md",
    "phase2_verify_prompt.md",
    "proposals_prompt.md",
    "antigravity_phase1_workflow.py",
    "antigravity_phase2_workflow.py",
    "cross_vendor_verify.md",
)

SCHEMA_FILES = (
    "collation-phase1.schema.json",
    "collation-phase2.schema.json",
    "collation-patches.schema.json",
    "review-v2.schema.json",
)

STAMP_FILE = ".camat-templates.json"


def init_validation_templates(dest_dir: str | Path, *, overwrite: bool = False) -> dict:
    """Copy CAMAT's thin validation prompt templates, workflow stubs, and JSON schemas into ``dest_dir``.

    Writes ``.camat-templates.json`` recording the CAMAT version and SHA-256
    digest of each synced file so edition repositories can audit template
    currency cleanly.
    """
    dest = Path(dest_dir).resolve()
    dest.mkdir(parents=True, exist_ok=True)
    schemas_dest = dest / "schemas"
    schemas_dest.mkdir(parents=True, exist_ok=True)

    pkg_templates = files("camat") / "validation_templates"
    pkg_schemas = files("camat") / "schemas"

    plan: list[tuple[Path, str, bytes]] = []
    for name in TEMPLATE_FILES:
        data = (pkg_templates / name).read_bytes()
        plan.append((dest / name, name, data))
    for name in SCHEMA_FILES:
        data = (pkg_schemas / name).read_bytes()
        plan.append((schemas_dest / name, f"schemas/{name}", data))

    if not overwrite:
        collisions = [rel for path, rel, _ in plan if path.exists()]
        if collisions:
            raise FileExistsError(
                f"Destination already contains template file(s): {', '.join(collisions)} "
                "(pass overwrite=True / --overwrite to replace)"
            )

    manifest_hashes: dict[str, str] = {}
    for path, rel, data in plan:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        manifest_hashes[rel] = sha256_bytes(data)

    stamp = {
        "camat_version": __version__,
        "files": manifest_hashes,
    }
    (dest / STAMP_FILE).write_text(json.dumps(stamp, indent=2) + "\n", encoding="utf-8")
    return {
        "dest": str(dest),
        "camat_version": __version__,
        "files": sorted(manifest_hashes),
    }
