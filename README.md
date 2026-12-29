# Windowmend

**When two hours of source data change, which partitions should you rebuild?**

Windowmend turns a correction notice and a time-partition dependency contract into an offline replay plan. It tells a data engineer **what became stale**, **what can be rebuilt now**, **what is blocked**, and **why**. Before handing a job list to an orchestrator, use the batch auditor to catch omitted partitions and children scheduled before their inputs.

```text
dock_events [23:00, 01:00) ─┐
                            ├─ cargo_day ─ rolling_three ─ month_book
weather (one day behind) ───┘

2 corrected hours  →  8 affected partitions  →  2 runnable + 6 blocked
```

This is a planning library and CLI, **not** an orchestrator or a data warehouse. It reads small JSON descriptions, never reads event rows, never connects to a service, and never executes jobs. MIT; Python 3.10+; no runtime dependencies.

## Try the incident

For the single-file distribution, run `python windowmend-0.1.0.pyz demo` (on Windows: `py windowmend-0.1.0.pyz demo`). No package installation is needed. To build the same file from a checkout, use `python scripts/bundle.py dist/windowmend-0.1.0.pyz`. A zipapp accepts the same subcommands and arguments as the installed console entry point.

From an unpacked checkout, with Python and pip available:

```console
python -m pip install .
windowmend demo
```

The source also runs without installation (POSIX: `PYTHONPATH=src python -m windowmend demo`; PowerShell: `$env:PYTHONPATH="src"; python -m windowmend demo`). Installing the wheel built from this release does not require a network connection. Building an isolated wheel from source may require setuptools if it isn't available locally.

The synthetic Harbor Counts example corrects the last hour of February 29 and the first hour of March 1. Daily cargo counts read hourly dock events **and yesterday's weather**. Three-day statistics then feed a monthly ledger. The weather partition for February 28 is absent. The planner does not silently shrink the reporting window or assume that missing data is zero.

```console
windowmend plan examples/harbor-graph.json examples/harbor-incident.json --json
windowmend explain examples/harbor-graph.json examples/harbor-incident.json rolling_three 2024-03-01
windowmend audit examples/harbor-graph.json examples/harbor-incident.json examples/harbor-risky-batches.json --check
```

The last command intentionally returns **4**. In the proposed replay, one partition has a missing input, a rolling statistic runs in the same batch as a day it needs, and that day is then repeated. Compare `examples/harbor-safe-batches.json`: it covers exactly the runnable work in order but still returns **3** with `--check`, because the original incident remains partially blocked. A conformant batch list is not evidence that every affected partition was repaired.

## What you can model

| Capability | Example |
| --- | --- |
| Mixed UTC calendar grains | Hourly events, Monday-start weeks, variable-length months |
| Lagged and rolling inputs | Yesterday's category snapshot; trailing seven upstream slots |
| Multiple corrections & dependencies | A correction reaches a partition by either of two paths; a missing input on either one blocks the rebuild |
| Sparse and out-of-history inputs | Distinguish a declared gap from an input outside the catalog extent |
| Evidence | One deterministic correction-to-output path and a separate blocker path |
| Replay audit | Exact-once coverage, unexpected work, blocked inputs and partition-level ordering |
| Long ranges | Store sorted disjoint spans, not a Python object per hour |

**Trust boundary:** Definitions are supplied by you. The answer is exact for this contract, not proof of the lineage in your SQL or of the freshness of your warehouse. Undeclared gaps inside an asset's extent are assumed available. Corrected source slots are **already fixed**, not jobs to rerun. Affected partitions may produce identical values after replay; dependency impact is not a row-level diff.

## Use in code

```python
from windowmend import Graph, Scenario, plan, audit, load_json

graph = Graph.from_dict(load_json("examples/harbor-graph.json"))
incident = Scenario.from_dict(graph, load_json("examples/harbor-incident.json"))
replay = plan(graph, incident)
assert replay.to_dict()["totals"]["affected"] == 8
assert replay.explain("cargo_day", "2024-02-29")["state"] == "blocked"
check = audit(replay, load_json("examples/harbor-safe-batches.json"))
assert (check["status"], check["plan_status"]) == ("conformant", "partial")
```

Always construct graphs and scenarios with the `from_dict` factories. An incident decoded into a `Scenario` is bound to the normalized graph contract: reusing it with an independently reconstructed equivalent graph works, but a different grain, extent, asset set, or dependency raises `ValueError` before planning. When a catalog changes, decode the original incident with the new graph; never reuse the previous graph's slot indices.

See [the full input and output contract](docs/contract.md), [semantics and reference testing](docs/algorithm.md), [architecture and next milestones](docs/roadmap.md), and [contributing](CONTRIBUTING.md). The examples run from the repository root. Once installed, `windowmend demo` works anywhere.

## Why this tool exists

Apache Airflow [documents backfills by date range and run state](https://airflow.apache.org/docs/apache-airflow/3.0.0/core-concepts/backfill.html), including a dry-run view of candidate dates. Its [data interval documentation](https://airflow.apache.org/docs/apache-airflow/stable/dag-run.html) distinguishes the logical interval from execution time. Windowmend addresses a different, preceding decision: given corrections *and the time dependencies between datasets*, which particular intervals of each dataset does an operator intend to replay? This motivating use case does not imply affiliation or integration with Airflow.

## Development

```console
python scripts/verify.py
```

Standard-library tests cover the CLI, JSON contract, leap days, time before 1970, multiple parents, blocked witnesses, batch races, malformed inputs and large compressed ranges. An independent enumerator derives every required parent partition in small randomized DAGs and checks the complete affected/runnable/blocked sets. The test suite does not need credentials, a scheduler, external data or a network.
