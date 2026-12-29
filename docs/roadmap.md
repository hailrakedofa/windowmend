# Architecture and roadmap

## Shipped in 0.1

- `calendar`: pure UTC boundary/index/overlap functions. This is the only layer that interprets dates.
- `spans`: immutable disjoint integer-range sets with union, intersection and difference.
- `model`: versioned strict JSON contracts, validation, deterministic asset ordering and exact in-memory scenario-to-contract binding.
- `engine`: impact/availability propagation, conservative stages and causal witness tracing.
- `audit`: proposal review independent of any orchestrator.
- `cli`: a thin adapter over the same in-memory API, with human output and stable JSON.

## Milestones, not promises

1. **M2 — Contract drift.** Decode the original incident independently against an old and a new dependency graph, then compare their plans. Distinguish semantic changes from declaration order. Acceptance: frozen examples, reproducible before/after burden reports, no change to v1 outputs.
2. **M3 — Catalog adapters.** Start with an explicitly versioned offline partition export from one real orchestrator. Preserve source intervals and unsupported edges; never infer a fixed duration for calendars or silently guess a dependency. Acceptance: published compatibility fixtures and an independent oracle.
3. **M4 — Scoped keys and runtime artifacts.** Add a second bounded partition dimension and optional machine-readable handoff formats. Existing time-only contracts continue to mean exactly the same thing.
4. **M5 — Observed outcomes.** Read local run receipts to distinguish a proposed schedule from completed work. Keep execution, credentials and remote mutation out of scope.

## Design principles

Lossless time boundaries before convenience. Deterministic output before parallelism. Explicit missing information before a false green. No hidden runtime callbacks or network effects in a planning call. A new grid or mapping needs a small independent enumerator and round-trip evidence before it is supported.
