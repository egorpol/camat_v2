---
title: Collation
---

# Collation

`camat.collation` prepares score and facsimile crops, previews declarative
MEI patches, and applies reviewed decisions with hash checks. It has no LLM
runtime dependency. See the [collation workflow](../guides/collation-workflow.md)
for the run files, review steps, and installation requirements.

## Python API

::: camat.collation
    options:
      members:
        - AppendOp
        - COLLATION_VEROVIO_OPTIONS
        - EditOp
        - PatchError
        - Proposal
        - ProposalRegistry
        - SCHEMA_FILES
        - TEMPLATE_FILES
        - apply_marks
        - apply_proposals
        - build_collation_review
        - fetch_pages
        - init_validation_templates
        - load_proposals
        - parse_marks
        - partition_disjoint_proposals
        - prepare_phase2
        - prepare_run
        - proposal_digest
        - render_previews
        - zoom_measures

## Command line

[`camat-collate`](../cli.md#camat-collate) invokes `camat.collation.cli.main`.
It covers the steps from caching page images through generating review pages
and applying editorial decisions, and can sync templates into an edition repository.

::: camat.collation.cli
    options:
      members:
        - main
