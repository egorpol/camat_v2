"""Deterministic MEI facsimile-vs-score collation harness (0 LLM dependencies).

Provides the building blocks behind ``camat-collate``:
- :func:`fetch_pages` & :func:`prepare_run`: page caching, Verovio rendering, crops, digests, hints
- :func:`zoom_measures` & :func:`prepare_phase2`: staff-band crops & Phase-2 XML context
- :func:`load_proposals`, :func:`apply_proposals`, :func:`partition_disjoint_proposals`: declarative line-preserving XML patches
- :func:`render_previews`: isolated disjoint-measure green-highlighted Proposed MEI previews
- :func:`build_collation_review`: v2 3-pane HTML review page generation (via :mod:`camat.review_page`)
- :func:`parse_marks` & :func:`apply_marks`: transactional SHA-256-guarded apply
- :func:`init_validation_templates`: sync thin multi-model validation prompt templates & JSON schemas
"""
from __future__ import annotations

from .apply import apply_marks, parse_marks
from .patches import (
    AppendOp,
    EditOp,
    PatchError,
    Proposal,
    ProposalRegistry,
    apply_proposals,
    load_proposals,
    partition_disjoint_proposals,
    proposal_digest,
)
from .prep import COLLATION_VEROVIO_OPTIONS, fetch_pages, prepare_run
from .preview import render_previews
from .review import build_collation_review
from .templates import SCHEMA_FILES, TEMPLATE_FILES, init_validation_templates
from .zoom import prepare_phase2, zoom_measures

__all__ = [
    "AppendOp",
    "COLLATION_VEROVIO_OPTIONS",
    "EditOp",
    "PatchError",
    "Proposal",
    "ProposalRegistry",
    "SCHEMA_FILES",
    "TEMPLATE_FILES",
    "apply_marks",
    "apply_proposals",
    "build_collation_review",
    "fetch_pages",
    "init_validation_templates",
    "load_proposals",
    "parse_marks",
    "partition_disjoint_proposals",
    "prepare_phase2",
    "prepare_run",
    "proposal_digest",
    "render_previews",
    "zoom_measures",
]
