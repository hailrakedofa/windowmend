"""Audit an operator's proposed replay batches without running anything."""
from __future__ import annotations
from .engine import Plan, consumers, required, _time_runs
from .model import ranges, version
from .spans import Spans


def audit(result: Plan, proposal: dict) -> dict:
    """Validate exact coverage and parent-before-child order, partition by partition.

    Each batch runs concurrently; only *previous* batches satisfy dependencies.
    The attribution names overlap/skip/race failures, never suggesting shell code.
    """
    version(proposal, ("batches",))
    batches = proposal["batches"]
    if not isinstance(batches, list) or len(batches) > 4096:
        raise ValueError("batches must be an array of at most 4096 objects")
    graph = result.graph
    seen = {n: Spans() for n in graph.order}
    issues = []
    partial = any(p.blocked for p in result.assets.values())

    def issue(kind, batch, name, spans):
        if spans:
            issues.append({"kind": kind, "batch": batch, "asset": name,
                           "count": spans.size, "ranges": _time_runs(graph.assets[name], spans)})

    for batch, jobs in enumerate(batches, start=1):
        if not isinstance(jobs, dict):
            raise ValueError(f"batch {batch} must be an object")
        current = {}
        for name in sorted(jobs):
            if name not in graph.assets:
                raise ValueError(f"unknown batch asset {name}")
            asset = graph.assets[name]
            raw = jobs[name]
            proposed = ranges(raw, asset.grain)
            if sum(ranges([row], asset.grain).size for row in raw) != proposed.size:
                raise ValueError(f"batch {batch} {name}: overlapping ranges in one batch")
            current[name] = proposed
            expected = result.assets[name]
            issue("repeated", batch, name, proposed & seen[name])
            issue("blocked", batch, name, proposed & expected.blocked)
            issue("unrequested", batch, name, proposed - (expected.runnable | expected.blocked))
            candidates = proposed & expected.runnable
            for edge in asset.reads:
                upstream = graph.assets[edge.asset]
                needed = required(upstream, asset, edge, candidates)
                waiting = (needed & result.assets[edge.asset].runnable) - seen[edge.asset]
                if waiting:
                    early = candidates & consumers(upstream, asset, edge, waiting)
                    issues.append({"kind": "too_early", "batch": batch, "asset": name,
                                   "count": early.size, "ranges": _time_runs(asset, early),
                                   "parent": edge.asset, "required_before": _time_runs(upstream, waiting)})
        for name, proposed in current.items():
            seen[name] = seen[name] | proposed
    for name in graph.order:
        issue("omitted", None, name, result.assets[name].runnable - seen[name])
    return {"version": 1, "status": "invalid" if issues else "conformant",
            "plan_status": "partial" if partial else "ready", "batch_count": len(batches),
            "issues": issues}
