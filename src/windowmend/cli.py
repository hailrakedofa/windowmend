"""CLI entry point; stdout is the result, stderr is diagnostics."""
from __future__ import annotations
import argparse
import json
import sys
from importlib.resources import files
from .model import Graph, Scenario, load_json
from .engine import plan
from .audit import audit
from . import __version__


def _load(args):
    if args.command == "demo":
        home = files("windowmend").joinpath("demo")
        g = Graph.from_dict(json.loads(home.joinpath("graph.json").read_text(encoding="utf-8")))
        s = Scenario.from_dict(g, json.loads(home.joinpath("scenario.json").read_text(encoding="utf-8")))
    else:
        g = Graph.from_dict(load_json(args.graph))
        s = Scenario.from_dict(g, load_json(args.scenario))
    return plan(g, s)


def summary(report):
    totals = report["totals"]
    lines = [f'Windowmend | {report["status"].upper()}',
             f'{totals["corrected"]} corrected | {totals["affected"]} affected | '
             f'{totals["runnable"]} runnable | {totals["blocked"]} blocked']
    for asset, row in report["assets"].items():
        for group in ("corrected", "runnable", "blocked"):
            for a, b in row[group]:
                lines.append(f"  {asset:<20} {group:<10} [{a}, {b})")
    lines.append("Stages: " + (" -> ".join(", ".join(ss) for ss in report["stages"]) or "(none)"))
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="windowmend",
                                     description="Plan the impact of corrected time partitions, offline.")
    parser.add_argument("--version", action="version", version=f"windowmend {__version__}")
    subs = parser.add_subparsers(dest="command", required=True)
    for name, helptext in (("plan", "Plan an incident"),
                           ("explain", "Trace one partition to its correction and blocker"),
                           ("audit", "Check proposed replay batches for missing, extra or premature work"),
                           ("demo", "Run the included Harbor Counts incident")):
        cmd = subs.add_parser(name, help=helptext)
        if name != "demo":
            cmd.add_argument("graph")
            cmd.add_argument("scenario")
        if name == "explain":
            cmd.add_argument("asset")
            cmd.add_argument("partition")
        elif name == "audit":
            cmd.add_argument("proposal")
            cmd.add_argument("--check", action="store_true", help="Exit 4 if invalid, 3 if conformant but partial")
        else:
            cmd.add_argument("--json", action="store_true", help="Emit versioned JSON")
            cmd.add_argument("--check", action="store_true", help="Exit 3 if any affected partition is blocked")
    args = parser.parse_args(argv)
    try:
        result = _load(args)
        if args.command == "explain":
            print(json.dumps(result.explain(args.asset, args.partition), indent=2))
            return 0
        if args.command == "audit":
            report = audit(result, load_json(args.proposal))
            print(json.dumps(report, indent=2))
            if not args.check:
                return 0
            if report["status"] == "invalid":
                return 4
            return 3 if report["plan_status"] == "partial" else 0
        report = result.to_dict()
        print(json.dumps(report, indent=2) if args.json else summary(report))
        return 3 if args.check and report["status"] == "partial" else 0
    except (OSError, UnicodeError, ValueError, RecursionError) as e:
        print(f"windowmend: {e}", file=sys.stderr)
        return 2
