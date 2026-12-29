# How the planner works

Internally a partition is a half-open interval between successive boundaries on a named UTC grid. Hours and days have fixed durations. Weeks anchor to Monday 1969-12-29; months use a linear year/month index with actual Gregorian boundaries, so February never gets padded to 30 days.

For a child partition C, let the interval of parent slots overlapping its time interval be [u,v). Its dependency is [u−lag−lookback,v−lag). Conversely, a changed contiguous interval [a,b) of parent slots affects a child exactly when the child's overlap interval intersects [a+lag,b+lag+lookback). Convert those two index boundaries back to time, project that interval onto the child grid, and clip to the child's extent. This is an adjoint relation: membership on one side is equivalent to intersection on the other, not a rounding heuristic.

Walk assets in deterministic topological order. The union of all parent projections is the dirty set. Pull that dirty set backward to the required inputs. The unavailable inputs are outside the supplied extent, known missing and clean, or affected and blocked. Project these forward, intersect with the dirty set, and subtract from dirty to find runnable slots. A missing but runnable dirty derivative becomes available after its stage. Missing data elsewhere does not start a separate backfill.

Staging considers the runnable parts only. For each asset, the stage equals one plus the largest stage of a runnable parent that any of its runnable jobs consumes. Group by stage. This is sufficient but not a minimal makespan: independent partitions might interleave across assets, which is why the auditor checks relative parent partition order rather than requiring that exact stage list.

Intervals are immutable normalized sets. Intersections and subtraction are merge sweeps; union and projection normalize by sorting. Costs depend on fragmentation and graph topology, not simply on hours in the time range. No warehouse queries or row digests are needed. Sorting and evidence planning make no real-time or memory SLA.

## Independent tests

The reference solver does **not** import the calendar or dependency mapper. It generates actual datetime keys, enumerates every input per output, walks each of 48 reproducibly sampled graphs and compares all four output classes for each asset. Additional checks verify that every path step names a true predecessor and that terminal blockers really are missing or outside scope.

Separate tests compare interval set operations with Python sets over 3,000 trials, exhaust all 81 ways of putting four jobs into three batches, exercise a 512-stage graph, and check a compressed 200-year interval. These are regression evidence for the declared model, not validation against a production scheduler.
