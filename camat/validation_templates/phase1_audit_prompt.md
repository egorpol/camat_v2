Collate {work} System {sys_index_pad} (p.{page_label}{source_note}, sys {sys_on_page}, measures {m_start}–{m_end}).

GOAL: Perform a rigorous measure-by-measure visual collation of ALL {measure_count} measures ({measures_list}) across ALL active staves against the source facsimile. Report every genuine discrepancy between the source facsimile and the MEI encoding; confirm every reported finding on its zoomed individual measure crop so there are NO false positives.

STEP 1 — READ THESE 3 FILES IN PARALLEL:
1. Source facsimile system crop: {facs_sys}
2. Verovio MEI render of the exact same system: {vrv_sys}
3. Complete MEI structured digest (with exact xml:ids): {digest_path}

STEP 2 — INDIVIDUAL FULL-RES MEASURE CROPS (read in parallel batches for every bar with a hint, dense notation/accidentals/figures, or ANY visual suspicion; ALWAYS zoom before reporting a finding!):
{measure_crop_lines}
(For cross-page or cross-system tie hints, also inspect the adjacent measure crop in `measures/facs/` on the neighboring system.)

STAFF ORDER (top to bottom):
{staff_order}{condensed_note}

PROGRAMMATIC PRE-AUDIT HINTS FOR THIS SYSTEM (verify EVERY ONE visually against the facsimile):
{hints_block}

EDITION CONVENTIONS:
{conventions_block}

WHAT TO CHECK CAREFULLY ON EVERY MEASURE ({m_start}..{m_end}), STAFF BY STAFF:
1. Pitches, octaves, and chord tones: check every notehead, ledger line, clef, and inner chord tone.
2. Written accidentals (`#`, `b`, `nat`, cautionary): `[#]` in the digest is `@accid.ges` (sounding from key signature or earlier bar), NOT a printed sign. Check missing, extra, or wrong printed accidentals.
3. Rhythm, durations, dots, tuplets, grace notes, rests, mRests, mSpaces, and spaces.
4. Figured bass (`<harm>`/`<fb>`/`<f>`): check every digit, accidental, stroked/slashed raised figure, parentheses, vertical stacking order, and beat placement (`@tstamp`).
5. Ornaments, grace notes, and articulations: check `tr` vs `(tr)`, fermatas, staccato dots/strokes/wedges, and slashed vs unslashed grace notes.
6. Slurs and ties: missing/extra slurs or ties (especially across system and page breaks), `<tie>` vs `<slur>` confusion, and exact start/end notes.
7. Dynamics, tempo, directions, and hairpins: missing/extra/wrong text, parentheses, placement, and staff assignment.
8. Clefs, key signatures, meter, and barlines (`single` vs `dbl` vs `end` vs repeat).
9. Substantive beaming or voice-layer errors (merged/swapped voices, wrong beaming groups).

DO NOT REPORT:
- Purely cosmetic spacing, engraving layout, or stem-direction differences unless voices collide/invert or beaming changes.
- Genuine source misprints as encoding errors when the edition intentionally preserves the source reading (log notable source misprints as `category="print_note"`, `severity="low"`).
- Minor horizontal placement differences unless attached to the wrong staff or clearly wrong beat.
{negative_rules_block}

MANDATORY VERIFICATION RULE:
- Before adding ANY item to `findings`, inspect that measure's individual full-resolution facsimile crop AND Verovio crop to confirm line vs space, dots, accidentals, figures, and marks. Set `zoomed_checked: true` only after doing so.
- Use ONLY exact `xml:id` values copied verbatim from `{digest_path}`. Never invent IDs.
- Return strictly valid JSON conforming to `schemas/collation-phase1.schema.json`.
