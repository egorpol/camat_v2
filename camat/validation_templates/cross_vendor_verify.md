# Cross-Vendor Verification & Recheck Protocol

Single-vendor visual collation pipelines can share correlated blind spots (for
example, both Phase 1 and Phase 2 hallucinating a non-existent inner chord note
or misreading a faint speck as a staccato dot). Combine **two defenses**:

1. **Always render the 3-pane `Facsimile => Current MEI => Proposed MEI` preview**
   via `camat-collate preview` + `camat-collate review` so the human editor sees
   the exact engraved effect of every proposed edit before touching the MEI.
2. **Run a second-vendor check on high-risk or disputed findings** (especially
   `pitch`, `accidental`, `figured_bass`, `severity="high"`, or any finding
   where Phase 2 marked `revised` or `confidence != "high"`).

## Recommended Multi-Model Split

| Stage | Recommended Role | Output Artifact |
| --- | --- | --- |
| Phase 1 (visual sweep) | Multimodal vision model (e.g. Gemini Pro via `antigravity_phase1_workflow.py`) | `audit/sys_XX.json` |
| Phase 2 (adversarial verify) | Independent prompt context (or alternate vision model such as Claude Opus / GPT-vision) | `audit/phase2_verified.json` |
| High-risk / disputed recheck | Second vendor inspecting 1:1 facsimile crop + `audit/xml_ctx/<FID>.xml` | `audit/rechecks.json` |
| Declarative patch authoring & review | Coding agent (e.g. Codex / Cursor) generating `audit/proposals.json`, reviewed by a second vendor | `audit/proposals.json` |
| Final adjudication | Human editor in `camat-review-page` v2 (`Facsimile => Current => Proposed`) | `marks.txt` |

## `audit/rechecks.json` Format

When a cross-vendor or manual recheck overturns a Phase-2 finding as a false
positive, record it in `audit/rechecks.json`:

```json
{
  "F035": {
    "verdict": "false_positive",
    "reason": "1:1 facsimile crop confirms unison F#4 with no lower D4 notehead.",
    "evidence": "review/crops/F035_recheck.png"
  }
}
```

`camat-collate review` automatically removes confirmed recheck false positives
from the active cards, summarizes them in a top info banner, and logs them in
the collapsed **Rejected candidates** table at the bottom of the review page.
