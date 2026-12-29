import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from windowmend import Graph, Scenario, plan, load_json
from windowmend.calendar import aligned, boundary, index, overlap, parse, stamp
from windowmend.spans import Spans

ROOT = Path(__file__).resolve().parent.parent
DEMO = ROOT / "src" / "windowmend" / "demo"
GRAPH = load_json(DEMO / "graph.json")
SCENARIO = load_json(DEMO / "scenario.json")

def case(graph=GRAPH, scenario=SCENARIO):
    g=Graph.from_dict(graph)
    return plan(g, Scenario.from_dict(g,scenario))

class Contract(unittest.TestCase):
    def test_demo_exact(self):
        p=case()
        self.assertEqual(p.to_dict()["totals"],dict(corrected=2,affected=8,runnable=2,blocked=6))
        self.assertEqual(p.to_dict()["stages"],[["cargo_day"],["rolling_three"]])
        self.assertEqual(p.explain("cargo_day","2024-02-29")["blocker_path"][-1],
                         {"asset":"weather","partition":"2024-02-28T00:00Z","reason":"declared_missing"})
        self.assertEqual(p.explain("month_book","2024-02-01")["blocker_path"][-1]["reason"],"outside_extent")

    def test_explain_paths(self):
        result=case().explain("rolling_three","2024-03-01")
        self.assertEqual([p["asset"] for p in result["impact_path"]],["dock_events","cargo_day","rolling_three"])
        self.assertEqual([p["asset"] for p in result["blocker_path"]],["rolling_three","cargo_day","weather"])
        self.assertEqual(case().explain("weather","2024-02-28")["state"],"unaffected")

    def test_corrected_slot_ready(self):
        r=case().explain("dock_events","2024-02-29T23:00Z")
        self.assertEqual(r["state"],"corrected")
        self.assertEqual(r["impact_path"],[{"asset":"dock_events","partition":"2024-02-29T23:00Z"}])

    def test_no_new_gaps(self):
        s=copy.deepcopy(SCENARIO)
        s["missing"]={}
        r=case(scenario=s).to_dict()
        self.assertEqual(r["totals"],dict(corrected=2,affected=8,runnable=7,blocked=1))
        self.assertEqual(r["stages"],[["cargo_day"],["rolling_three"],["month_book"]])

    def test_dirty_missing_derivative_can_be_rebuilt(self):
        s=copy.deepcopy(SCENARIO)
        s["missing"]={"cargo_day":[["2024-03-01","2024-03-02"]]}
        self.assertEqual(case(scenario=s).to_dict(), case(scenario={**s,"missing":{}}).to_dict())

    def test_unaffected_missing_is_not_autofilled(self):
        self.assertEqual(case(scenario={"version":1,"corrected":{},"missing":SCENARIO["missing"]}).to_dict()["assets"],{})

    def test_deterministic_order(self):
        g=copy.deepcopy(GRAPH); g["assets"].reverse()
        for a in g["assets"]: a.get("reads",[]).reverse()
        self.assertEqual(json.dumps(case(g).to_dict()),json.dumps(case().to_dict()))

    def test_scenario_cannot_cross_calendar_grids(self):
        daily={"version":1,"assets":[
            {"name":"source","grain":"day","extent":["2024-01-01","2024-01-04"]},
            {"name":"report","grain":"day","extent":["2024-01-01","2024-01-04"],
             "reads":[{"asset":"source"}]}]}
        hourly=copy.deepcopy(daily); hourly["assets"][0]["grain"]="hour"
        g1=Graph.from_dict(daily); g2=Graph.from_dict(hourly)
        raw={"version":1,"corrected":{"source":[["2024-01-02","2024-01-03"]]}}
        s1=Scenario.from_dict(g1,raw); s2=Scenario.from_dict(g2,raw)
        self.assertEqual(plan(g1,s1).to_dict()["totals"],
                         dict(corrected=1,affected=1,runnable=1,blocked=0))
        self.assertEqual(plan(g2,s2).to_dict()["totals"],
                         dict(corrected=24,affected=1,runnable=1,blocked=0))
        for g,s in ((g1,s2),(g2,s1)):
            with self.subTest(graph=g), self.assertRaisesRegex(ValueError,"contract"):
                plan(g,s)

    def test_scenario_rejects_other_semantic_contract_changes(self):
        graph=Graph.from_dict(GRAPH)
        s=Scenario.from_dict(graph,SCENARIO)
        empty=Scenario.from_dict(graph,{"version":1,"corrected":{}})
        mutations=[
            lambda g:g["assets"][0].update(extent=["2024-02-02","2024-04-01"]),
            lambda g:g["assets"][2]["reads"][1].update(lag=0),
            lambda g:g["assets"][3]["reads"][0].update(lookback=0),
            lambda g:g["assets"][2]["reads"].pop(),
            lambda g:g["assets"].append({"name":"extra","grain":"day","extent":["2024-02-01","2024-04-01"]}),
            lambda g:g["assets"].pop(),
            lambda g:g["assets"][4].update(name="renamed_book"),
        ]
        for alter in mutations:
            changed=copy.deepcopy(GRAPH); alter(changed)
            other=Graph.from_dict(changed)
            for incident in (s,empty):
                with self.subTest(changed=changed), self.assertRaisesRegex(ValueError,"contract"):
                    plan(other,incident)

    def test_scenario_can_use_equivalent_reconstructed_contract(self):
        graph=Graph.from_dict(GRAPH); s=Scenario.from_dict(graph,SCENARIO)
        alternative=copy.deepcopy(GRAPH)
        alternative["assets"].reverse()
        for a in alternative["assets"]:
            for i,t in enumerate(a["extent"]):
                a["extent"][i]=t+"T00:00Z"
            a.setdefault("reads",[]).reverse()
            for edge in a["reads"]:
                edge.setdefault("lookback",0)
                edge.setdefault("lag",0)
        other=Graph.from_dict(alternative)
        self.assertIsNot(graph,other)
        expected=plan(graph,s)
        for equivalent in (other,graph,other):
            actual=plan(equivalent,s)
            self.assertEqual(actual.to_dict(),expected.to_dict())
            self.assertEqual(actual.explain("rolling_three","2024-03-01"),
                             expected.explain("rolling_three","2024-03-01"))

    def test_input_errors(self):
        cases=[]
        def mutation(edit):
            obj=copy.deepcopy(GRAPH); edit(obj); cases.append(obj)
        mutation(lambda x:x.update(version=True))
        mutation(lambda x:x.update(comment="typo"))
        mutation(lambda x:x["assets"].append(x["assets"][0]))
        mutation(lambda x:x["assets"][0].update(grain="local-day"))
        mutation(lambda x:x["assets"][0].update(name="raw/data"))
        mutation(lambda x:x["assets"][2]["reads"][0].update(asset="unknown"))
        mutation(lambda x:x["assets"][0].update(reads=[{"asset":"cargo_day"}]))
        mutation(lambda x:x["assets"][2]["reads"].append(x["assets"][2]["reads"][0]))
        mutation(lambda x:x["assets"][2]["reads"][0].update(lag=-1))
        mutation(lambda x:x["assets"][2]["reads"][0].update(lookback=True))
        mutation(lambda x:x["assets"][2]["reads"][0].update(lookback=121))
        mutation(lambda x:x["assets"][4].update(extent=["2024-02-02","2024-04-01"]))
        mutation(lambda x:x.update(assets=[]))
        for obj in cases:
            with self.subTest(graph=obj), self.assertRaises(ValueError): Graph.from_dict(obj)

    def test_scenario_errors(self):
        for s in (
            {"version":1,"corrected":[]},
            {"version":1,"corrected":{"cargo_day":[["2024-02-10","2024-02-11"]]}},
            {"version":1,"corrected":{"irrelevant":[]}},
            {"version":1,"corrected":{"dock_events":[["2024-01-01","2024-02-01"]]}},
            {"version":1,"corrected":{"dock_events":[["2024-02-01","2024-02-01"]]}},
            {"version":1,"corrected":SCENARIO["corrected"],"missing":SCENARIO["corrected"]},
        ):
            with self.subTest(s=s), self.assertRaises(ValueError): case(scenario=s)

    def test_span_budget(self):
        g=Graph.from_dict(GRAPH); s=Scenario.from_dict(g,SCENARIO)
        with self.assertRaisesRegex(ValueError,"limit"): plan(g,s,max_runs=1)

    def test_json_reader(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"graph.json"
            for invalid in ('{"version":1,"version":1}','{"x":NaN}', ' '*(4*1024*1024+1)):
                p.write_text(invalid)
                with self.assertRaises(ValueError): load_json(p)

    def test_utc_grids(self):
        for grain in ("hour","day","week","month"):
            for st in ("1801-03-01","1900-02-28T23:00Z","1969-12-31T23:00Z","1970-01-01","2000-02-29","2198-12-31"):
                t=parse(st); i=index(grain,t)
                with self.subTest(grain=grain,st=st):
                    self.assertLessEqual(boundary(grain,i),t)
                    self.assertGreater(boundary(grain,i+1),t)
                    self.assertEqual(overlap(grain,t,t+1),(i,i+1))
                    self.assertEqual(parse(stamp(t)),t)
        self.assertEqual(stamp(boundary("week",0)),"1969-12-29T00:00Z")

    def test_calendar_rejects(self):
        for s in ("2023-02-29","2024-02-09T24:00Z","2024-03-01T03:01Z","1780-01-01","2024-01-01T00:00+03:00",None,1):
            with self.subTest(s=s),self.assertRaises(ValueError): parse(s)
        with self.assertRaises(ValueError): aligned("week","2024-02-01")
        with self.assertRaises(ValueError): case().explain("cargo_day","2024-02-01")
        with self.assertRaises(ValueError): case().explain("wrong","2024-02-11")

    def test_outside_extent_witness_can_precede_input_date_bound(self):
        graph={"version":1,"assets":[
            {"name":"source","grain":"month","extent":["1800-01-01","1800-03-01"]},
            {"name":"report","grain":"month","extent":["1800-01-01","1800-03-01"],
             "reads":[{"asset":"source","lookback":120}]}]}
        s={"version":1,"corrected":{"source":[["1800-01-01","1800-02-01"]]}}
        result=case(graph,s)
        self.assertEqual(result.to_dict()["totals"],dict(corrected=1,affected=2,runnable=0,blocked=2))
        self.assertEqual(result.explain("report","1800-01-01")["blocker_path"][-1],
                         {"asset":"source","partition":"1790-01-01T00:00Z","reason":"outside_extent"})
        with self.assertRaisesRegex(ValueError,"input timestamps"):
            result.explain("source","1790-01-01")

    def test_long_chain(self):
        assets=[{"name":f"a{i}","extent":["2024-01-01","2024-01-03"],"grain":"day",
                 "reads":[{"asset":f"a{i-1}"}] if i else []} for i in range(512)]
        r=case({"version":1,"assets":assets},{"version":1,"corrected":{"a0":[["2024-01-02","2024-01-03"]]}})
        self.assertEqual(len(r.explain("a511","2024-01-02")["impact_path"]),512)
        self.assertEqual(len(r.to_dict()["stages"]),511)

class CLI(unittest.TestCase):
    def run_cli(self,*args):
        return subprocess.run([sys.executable,"-m","windowmend",*map(str,args)],capture_output=True,text=True)

    def test_demo_and_plan_identical(self):
        a=self.run_cli("demo","--json"); b=self.run_cli("plan",DEMO/"graph.json",DEMO/"scenario.json","--json")
        self.assertEqual(a.returncode,0); self.assertEqual(a.stdout,b.stdout)
        self.assertEqual(json.loads(a.stdout),case().to_dict())
        self.assertEqual(a.stderr,"")

    def test_check(self):
        r=self.run_cli("demo","--check")
        self.assertEqual(r.returncode,3); self.assertIn("8 affected",r.stdout)

    def test_explain(self):
        r=self.run_cli("explain",DEMO/"graph.json",DEMO/"scenario.json","cargo_day","2024-02-29")
        self.assertEqual(r.returncode,0); self.assertEqual(json.loads(r.stdout)["state"],"blocked")

    def test_cli_error(self):
        r=self.run_cli("plan",DEMO/"not-here.json",DEMO/"scenario.json","--json")
        self.assertEqual(r.returncode,2); self.assertEqual(r.stdout,""); self.assertIn("windowmend:",r.stderr)

    def test_empty_ready(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/"s.json"; p.write_text('{"version":1,"corrected":{}}')
            r=self.run_cli("plan",DEMO/"graph.json",p,"--check")
            self.assertEqual(r.returncode,0); self.assertIn("READY",r.stdout)
