---
title: Statistics
---

# Statistics

Use this part of [workflow 3](analysis.md) to summarize a score or compare a
selected passage or voice with the complete score. Work directly with CAMAT's
note and event tables; a binary matrix is not needed for these summaries.

## Start with a musical question

- Which pitches, pitch classes, or durations occur most often?
- Which melodic intervals or successive-pitch transitions occur?
- Where within the measure do notes begin?

Use common-notation MEI as the source. The tutorial parses its own file, so
it can be your first CAMAT analysis notebook. If you already have parsed
results, use `df_pitch` for note distributions and retain `df_events` and
measure context for analyses that depend on events or position in the measure.
See [Parse music into CAMAT representations](parsing-representations.md) for
those tables.

## Tutorial and available summaries

Tutorial notebook:
[`df_statistics.ipynb`](../../notebooks/df_statistics.ipynb)
(CMN only). It parses one MEI file for itself and shows:

- pitch and pitch-class distributions;
- metric or logical duration distributions (see also
  [`duration_semantics_examples.ipynb`](../../notebooks/duration_semantics_examples.ipynb));
- a monophony check before sequential analyses;
- successive-pitch transition heatmaps and melodic intervals;
- onset positions within measures (uses `df_events` / parse `results`).

Optional comparison stays simple: one full score plus one filtered selection.

## Summarize pitch and duration

With `df_pitch` from a parsed score:

```python
from camat import build_duration_counts, build_pitch_counts

pitch_counts, pitch_axis = build_pitch_counts(df_pitch, axis_option="pitch")
duration_counts, duration_axis = build_duration_counts(
    df_pitch,
    duration_column="Duration",
)
```

The explicit duration column matters: encoded segment duration, logical tied
duration, and measured performance duration answer different questions.

## Measure diversity and compare distributions

Use `shannon_entropy` to measure the spread of counts across categories.
Base 2 gives bits. Normalized entropy divides by the entropy of a uniform
distribution on the chosen alphabet. Supply `support_size=12` to use the
same reference for pitch-class tables with different numbers of observed
classes. Perplexity expresses the result as an effective number of categories.

```python
from camat import (
    build_pitch_class_distributions,
    build_successive_pitch_transitions,
    jensen_shannon_divergence,
    markov_transition_entropy,
    shannon_entropy,
)

soprano_pc, *_ = build_pitch_class_distributions(soprano)
bass_pc, *_ = build_pitch_class_distributions(bass)
diversity = shannon_entropy(soprano_pc, support_size=12)
comparison = jensen_shannon_divergence(soprano_pc, bass_pc)

transitions = build_successive_pitch_transitions(soprano)
rate = markov_transition_entropy(transitions["pc_counts"])
```

Jensen–Shannon divergence aligns the pitch-class labels and assigns zero
weight to classes absent from one table. Its normalized divergence ranges from
0 for identical distributions to 1 for disjoint distributions. Jensen–Shannon
distance is the square root of the divergence. Compare distributions that use
the same spelling convention and category definition.

Markov transition entropy measures uncertainty about the next pitch given the
previous pitch. The default empirical weighting uses outgoing row totals.
Use the full `pitch_counts` or `pc_counts` to retain those frequencies.
A row-normalized matrix gives all active rows equal weight. For weighting from
the transition model itself, use `stationary_weights="stationary"` on a
square matrix with a unique stationary distribution and no transitions into
states without outgoing transitions. The transition builder also returns
matrices for plotting and applies `max_pitches` to the pitch display only, after
normalization.

## Interpret the result

State which score, voices, or measures you included and which duration column
you used. Note counts and duration-based summaries describe different aspects
of the music. Sequential interval or transition analyses need a meaningful
note sequence; use the tutorial's monophony check before interpreting them as
a melodic line.

Retain the original MEI and note identifiers when filtering a table, so you
can inspect the passages behind a distribution in the score.

## Continue according to your question

- [Duration semantics](../../notebooks/duration_semantics_examples.ipynb)
  explains encoded segment, logical, and performed duration.
- [Analysis utilities](../api/analysis_utils.md) documents the statistical
  helpers and plotting functions.
- [Pattern search](pattern-search.md) addresses the separate question of where
  a musical pattern occurs.
- The [analysis learning track](../notebooks.md#workflow-3-analyse-music-statistics-and-pattern-search)
  groups the tutorials by the question they answer.
