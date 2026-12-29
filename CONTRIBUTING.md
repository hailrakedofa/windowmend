# Contributing

Run `python scripts/verify.py` from a checkout; CPython 3.10+ should suffice with no optional test framework. For a change to semantics, add a small, synthetic failing graph and an expected partition set with evidence. Do not include real production data or secrets in a report. Document any new JSON field, CLI status or exit code. Preserve v1 behavior; incompatible changes need a new contract version.

Propose a grid or mapping independently of any live service. Include boundary cases for leap years, endpoints, unavailable upstream data, and a straightforward enumerating oracle. Separate display changes from engine changes so downstream integrations can review them independently.
