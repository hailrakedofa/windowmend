import itertools
import json
from pathlib import Path
import subprocess
import sys
import unittest
from windowmend import Graph, Scenario, audit, load_json, plan

ROOT = Path(__file__).resolve().parent.parent
DEMO = ROOT / "src" / "windowmend" / "demo"


class BatchAudit(unittest.TestCase):
    def setUp(self):
        g = Graph.from_dict(load_json(DEMO / "graph.json"))
        self.plan = plan(g, Scenario.from_dict(g, load_json(DEMO / "scenario.json")))

    def test_harbor_safe(self):
        r = audit(self.plan, load_json(ROOT / "examples/harbor-safe-batches.json"))
        self.assertEqual(r, {"version":1, "status":"conformant", "plan_status":"partial",
                             "batch_count":2, "issues":[]})

    def test_harbor_risky(self):
        r = audit(self.plan, load_json(ROOT / "examples/harbor-risky-batches.json"))
        self.assertEqual(r["status"], "invalid")
        self.assertEqual([i["kind"] for i in r["issues"]], ["blocked", "too_early", "repeated"])
        early = r["issues"][1]
        self.assertEqual(early["parent"], "cargo_day")
        self.assertEqual(early["required_before"], [["2024-03-01T00:00Z","2024-03-02T00:00Z"]])

    def test_omission_and_extra(self):
        r = audit(self.plan, {"version":1, "batches":[{"dock_events":[["2024-02-01","2024-02-02"]]}]})
        self.assertEqual([(i["kind"], i["count"]) for i in r["issues"]],
                         [("unrequested",24), ("omitted",1), ("omitted",1)])

    def test_bad_input(self):
        for proposal in ({"version":1,"batches":None},
                         {"version":1,"batches":[{"wrong":[]}]},
                         {"version":1,"batches":[{"weather":[["2024-02-28","2024-03-01"],
                                                               ["2024-02-29","2024-03-01"]]}]},
                         {"version":1,"batches":[3]}):
            with self.subTest(proposal=proposal), self.assertRaises(ValueError):
                audit(self.plan, proposal)

    def test_batched_partition_order_against_edge_oracle(self):
        extent = ["2024-06-01","2024-06-03"]
        g = Graph.from_dict({"version":1,"assets":[dict(name=n,grain="day",extent=extent,
            reads=([{"asset":p}] if p else [])) for n,p in (("events",None),("daily","events"),("rollup","daily"))]})
        result = plan(g, Scenario.from_dict(g, {"version":1,"corrected":{"events":[extent]}}))
        # Four concrete jobs; correct if and only if each date's predecessor is strictly earlier.
        jobs = [("daily",1),("daily",2),("rollup",1),("rollup",2)]
        for stages in itertools.product(range(3), repeat=4):
            batches = [{} for _ in range(3)]
            for (asset,day),slot in zip(jobs,stages):
                batches[slot].setdefault(asset,[]).append([f"2024-06-0{day}",f"2024-06-0{day+1}"])
            output = audit(result, {"version":1,"batches":batches})
            self.assertEqual(output["status"]=="conformant", stages[0]<stages[2] and stages[1]<stages[3],
                             stages)

    def test_cli_gate(self):
        for suffix, code in (("safe",3),("risky",4)):
            result = subprocess.run([sys.executable,"-m","windowmend","audit",str(DEMO/"graph.json"),
                str(DEMO/"scenario.json"),str(ROOT/f"examples/harbor-{suffix}-batches.json"),"--check"],
                capture_output=True,text=True)
            self.assertEqual(result.returncode,code)
            self.assertEqual(json.loads(result.stdout)["plan_status"],"partial")
