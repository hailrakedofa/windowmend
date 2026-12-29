"""Compare source, zipapp and optional installed console behavior from a fresh cwd."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent.parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--zipapp", type=Path, required=True)
    parser.add_argument("--installed", type=Path, help="Installed console entry point")
    parser.add_argument("--another-python", type=Path, help="Run source and zipapp on this Python, too")
    opts = parser.parse_args()
    graph = str(ROOT / "examples/harbor-graph.json")
    incident = str(ROOT / "examples/harbor-incident.json")
    safe = str(ROOT / "examples/harbor-safe-batches.json")
    risky = str(ROOT / "examples/harbor-risky-batches.json")
    common = {k: v for k, v in os.environ.items() if k in
              {"PATH", "SystemRoot", "WINDIR", "TMP", "TEMP", "LANG", "LC_ALL", "HOME"}}
    common["PYTHONDONTWRITEBYTECODE"] = "1"
    with tempfile.TemporaryDirectory(prefix="windowmend-parity-") as stage:
        here = Path(stage)
        empty = here / "no-changes.json"
        empty.write_text('{"version":1,"corrected":{}}', encoding="utf-8")
        bad = here / "wrong.json"
        bad.write_text('{"version":1,"version":1}', encoding="utf-8")
        cases = [
            (["--version"], 0), (["--help"], 0),
            (["demo"], 0), (["demo", "--json"], 0), (["demo", "--check"], 3),
            (["plan", graph, incident, "--json"], 0), (["plan", graph, str(empty), "--check"], 0),
            (["explain", graph, incident, "month_book", "2024-02-01"], 0),
            (["explain", graph, incident, "dock_events", "2024-02-29T23:00Z"], 0),
            (["explain", graph, incident, "weather", "2024-02-29"], 0),
            (["explain", graph, incident, "cargo_day", "2024-01-10"], 2),
            (["audit", graph, incident, safe, "--check"], 3), (["audit", graph, incident, risky, "--check"], 4),
            (["audit", graph, incident, safe], 0), (["audit", graph, incident, risky], 0),
            (["plan", graph, str(bad)], 2), (["explain", graph, incident, "unknown", "2024-02-29"], 2),
        ]
        engines = []
        for i, py in enumerate([sys.executable] + ([str(opts.another_python)] if opts.another_python else [])):
            engines.append((f"source-{i+1}", [py, "-m", "windowmend"], {**common, "PYTHONPATH": str(ROOT/"src")}))
            engines.append((f"zipapp-{i+1}", [py, str(opts.zipapp.resolve())], common))
        if opts.installed:
            engines.append(("installed", [str(opts.installed.resolve())], common))
        output = []
        for ordinal, (args, expected) in enumerate(cases, start=1):
            first = None
            for label, prefix, env in engines:
                r = subprocess.run([*prefix, *args], env=env, cwd=here, capture_output=True, timeout=15)
                assert r.returncode == expected, (ordinal, label, r.returncode, r.stderr)
                result = r.returncode, r.stdout, r.stderr
                if first is None:
                    first = result
                else:
                    assert first == result, (ordinal, label, result)
            output.append({"case": ordinal, "exit": first[0],
                           "stdout_sha256": hashlib.sha256(first[1]).hexdigest(),
                           "stderr_sha256": hashlib.sha256(first[2]).hexdigest()})
    print(json.dumps({"lanes": [n for n, _, _ in engines], "cases": output,
                      "process_runs": len(engines)*len(output)}, indent=2))


if __name__ == "__main__":
    main()
