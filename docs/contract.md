# Contract v1

All dates are UTC. An input timestamp is either `YYYY-MM-DD` (midnight) or `YYYY-MM-DDTHH:00Z`. Input dates must be between 1800 and 2199, inclusive. The output always uses the latter form. An automatically derived outside-extent blocker witness may be earlier than the input-date limit (e.g. a 120-month lookback from January 1800 reaches January 1790). This is diagnostic evidence only, not an accepted input timestamp or a runnable slot. A range is **[inclusive start, exclusive end)**; the two boundaries must align with its asset's grain. Overlapping or adjacent ranges in an incident are unioned. Empty/reversed ranges are rejected. To mean no intervals use `[]`.

## Catalog

```json
{"version":1,"assets":[
  {"name":"events","grain":"hour","extent":["2024-01-01","2025-01-01"]},
  {"name":"day","grain":"day","extent":["2024-01-01","2025-01-01"],"reads":[{"asset":"events"}]},
  {"name":"trailing","grain":"day","extent":["2024-01-01","2025-01-01"],
   "reads":[{"asset":"day","lookback":6,"lag":1}]}
]}
```

Every asset has exactly one finite extent. `reads` absent or empty identifies a source. Names are lowercase ASCII identifiers beginning with a letter (max 63 characters). Grains: hour, day, Monday-start week, Gregorian month. The graph must be acyclic. Duplicate assets or repeated edges to a parent are rejected. Parent declarations can appear after children. Unknown fields and, when loading JSON with `load_json`, duplicate keys are errors.

Each edge has optional integer `lookback` and `lag` in **parent slots** (0..120 inclusive; no booleans). For a given child interval take all parent slots overlapping it. Shift the first and last slots earlier by `lag`, then include `lookback` additional slots before the new first slot. Thus lookback 6 + lag 1 on daily partitions means the *seven days ending yesterday*. On a monthly parent, a lag of 1 means a calendar month, not 30 days. The records describe dependencies, not event timestamps, watermarks, or readiness times.

## Incident

```json
{"version":1,
 "corrected":{"events":[["2024-06-01T03:00Z","2024-06-01T04:00Z"]]},
 "missing":{"day":[["2024-05-31","2024-06-01"]]}}
```

`corrected` is mandatory. Its ranges must lie within source extents. `missing` is optional; any asset may have known missing slots. Corrections and gaps on the same source cannot overlap. Inputs outside a parent's declared extent are always unavailable. Empty corrections yield no work even if the incident names gaps.

A changed source is not rebuilt. A derived partition is **affected** if any required input was corrected or is itself affected. It is **blocked** if any needed parent is outside its extent, missing and not being rebuilt, or blocked. Otherwise it is **runnable** (in the plan, not necessarily immediately). An affected but missing derived parent is usable downstream *only once* its own runnable rebuild finishes. We do not schedule arbitrary missing partitions unrelated to the incident.

### In-memory scenario identity

Use the public validation factories `Graph.from_dict` and `Scenario.from_dict`, not the dataclasses' implementation constructors. A validated scenario stores the exact semantic identity of the graph against which its UTC boundaries were converted to slot indices. The identity includes every asset's name, grain, normalized extent, and every edge's parent, lag, and lookback. Independently parsed equivalent contracts are interchangeable: declaration order of assets or reads, explicit zero defaults and equivalent midnight timestamp spellings do not matter. Any difference in these semantic fields, even in assets not involved in the incident, is rejected by `plan` with `ValueError` before interval propagation. This applies even to empty corrections. Re-decode the original incident against a changed graph. The incident JSON itself remains version 1; the in-memory binding does not infer which graph an external incident file was intended for.

## Results, proof and audit

`plan --json`: version, status (`ready` or `partial`), exact partition counts in totals, per-asset ranges (empty unaffected assets omitted) and a list of stages. Stages list asset names; run **only their runnable intervals**. Source corrections and blocked partitions never appear as jobs. Within a stage work may run concurrently. Whole-asset staging is conservative; an alternate partition-level order can pass audit.

`explain GRAPH SCENARIO ASSET KEY`: state + one deterministic impact path (source to child); blocked outputs also return one blocker path (child to unavailable ancestor). Several causes can exist; these are witnesses, not an exhaustive causal tree. Unaffected is a statement about impact, **not** availability. Explain on a key outside the target extent is an error.

`audit GRAPH SCENARIO PROPOSAL`: proposal is `{"version":1,"batches":[{"day":[["2024-06-01","2024-06-02"]]}]}`. Each object is one concurrent batch; batch order is sequential. Jobs are assumed to succeed after running for the purposes of this static audit. Proposals never execute. The audit checks that all runnable slots occur once, no surplus work appears, and every required runnable parent is in a **strictly earlier** batch. A gap common to several batches can yield several distinct findings. An occurrence in an invalid earlier batch counts as *scheduled* when verifying relative order; a single finding makes the overall proposal invalid. Multiple ranges for one asset in one batch must be disjoint, otherwise the proposal is malformed.

| Report code | Meaning |
| --- | --- |
| omitted | Some runnable slots are never scheduled |
| unrequested | Work outside the runnable or blocked affected set, including seed inputs and out-of-scope slots |
| blocked | A proposed job lacks at least one needed input |
| repeated | The same partition appears in an earlier batch |
| too_early | A job precedes or shares its batch with a required runnable parent |

CLI exit codes: 0 means a report was generated. With `--check`, 0 means ready (and conformant for audit); 3 means partial despite otherwise acceptable planning; 4 means audit failed, taking precedence over partial. Exit 2 signifies invalid input, I/O failure, or usage error. Machine interfaces emit JSON on stdout, errors on stderr. Exit codes do not verify any execution.

## Limits

4 MiB per JSON input, 512 assets, 64 parents per asset, 4,096 replay batches, and 250,000 retained spans by default (configurable with `plan(..., max_runs=...)`). The span guard stops rather than returning a truncated plan. Highly fragmented inputs are costlier; the guard is not a hard process memory limit. No arbitrary cron, temporal join predicates, local time/DST, conditional branches, slowly changing keys, self-dependencies, non-temporal partitions, timestamps finer than an hour, live warehouse discovery or execution.
