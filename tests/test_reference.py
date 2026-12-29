"""Two differently structured oracles; no optimized dependency mapping is reused."""
import calendar
from datetime import datetime, timedelta
import random
import unittest

from windowmend import Graph, Scenario, plan
from windowmend.spans import Spans

E=datetime(1970,1,1); H=timedelta(hours=1); D=24*H


def t(dt):
    return dt.strftime("%Y-%m-%dT%H:00Z")


def floor(dt,g):
    start=dt.replace(hour=0)
    if g=="hour": return dt
    if g=="day": return start
    if g=="week": return start-timedelta(days=start.weekday())
    return start.replace(day=1)


def step(dt,g,d):
    if g=="month":
        if d==1: return dt+timedelta(days=calendar.monthrange(dt.year,dt.month)[1])
        return (dt-timedelta(days=1)).replace(day=1)
    return dt+{"hour":H,"day":D,"week":7*D}[g]*d


def generate(start,stop,g):
    while start<stop:
        yield start
        start=step(start,g,1)


def reads(d,dg,ug,back,lag):
    """Naive forward enumeration of every parent slot read by one child."""
    first=floor(d,ug); end=step(d,dg,1)
    parents=set(generate(first,end,ug))
    for _ in range(back):
        first=step(first,ug,-1); parents.add(first)
    for _ in range(lag): parents={step(x,ug,-1) for x in parents}
    return parents


def flatten(pairs,g):
    return {k for a,b in pairs for k in generate(datetime.strptime(a,"%Y-%m-%dT%H:00Z"),
                                                  datetime.strptime(b,"%Y-%m-%dT%H:00Z"),g)}


class Differential(unittest.TestCase):
    def test_spans_against_python_sets(self):
        rng=random.Random(21934)
        for _ in range(3000):
            a=Spans(sorted(rng.choices(range(-25,26),k=2)) for i in range(rng.randrange(8)))
            b=Spans(sorted(rng.choices(range(-25,26),k=2)) for i in range(rng.randrange(8)))
            vals=lambda S:{n for i,j in S for n in range(i,j)}
            x,y=vals(a),vals(b)
            self.assertEqual(vals(a|b),x|y); self.assertEqual(vals(a&b),x&y); self.assertEqual(vals(a-b),x-y)
            self.assertEqual(a.size,len(x)); self.assertEqual(a.contains(-6),-6 in x)
    def test_partition_dag_against_enumerating_solver(self):
        rng=random.Random(4506871)
        choices=["day","day","week","hour","month"]
        for trial in range(48):
            center=datetime(2024,2,26) if trial%2 else datetime(1969,12,28)
            names=[f"node_{i}" for i in range(6)]
            spec=[]; slots={}; grains={}; needs={}; changes={}; gaps={}; dirty={}; blocked={}
            for i,n in enumerate(names):
                g=rng.choice(choices); grains[n]=g
                start=floor(center-D*rng.randrange(6),g)
                end=step(floor(center+D*rng.randrange(5,14),g),g,1)
                seq=list(generate(start,end,g)); slots[n]=set(seq)
                parents=sorted(rng.sample(names[:i],rng.randrange(1,min(3,i)+1))) if i>=2 else []
                edges=[dict(asset=p,lookback=rng.randrange(3),lag=rng.randrange(3)) for p in parents]
                spec.append(dict(name=n,grain=g,extent=[t(start),t(end)],reads=edges))
                changes[n]=set() if i>=2 else set(rng.sample(seq,min(len(seq),3)))
                can_miss=sorted(set(seq)-changes[n])
                gaps[n]=set(rng.sample(can_miss,min(len(can_miss),2)))
                needs[n]={s:{(e["asset"],x) for e in edges for x in reads(s,g,grains[e["asset"]],e["lookback"],e["lag"])} for s in seq}
                dirty[n]=set(changes[n])|{s for s,req in needs[n].items() if any(x in dirty[p] for p,x in req)}
                blocked[n]={s for s in dirty[n] if any(x not in slots[p] or x in blocked[p] or (x in gaps[p] and x not in dirty[p]) for p,x in needs[n][s])}
            def serial(vals): return {n:[[t(v),t(step(v,grains[n],1))] for v in sorted(vs)] for n,vs in vals.items() if vs}
            graph=Graph.from_dict({"version":1,"assets":spec})
            scenario=Scenario.from_dict(graph,{"version":1,"corrected":serial(changes),"missing":serial(gaps)})
            result=plan(graph,scenario); report=result.to_dict()
            for i,n in enumerate(names):
                entry=report["assets"].get(n,{})
                for k,expected in (("corrected",changes[n]),("affected",dirty[n] if i>=2 else set()),
                                   ("runnable",dirty[n]-blocked[n] if i>=2 else set()),("blocked",blocked[n])):
                    with self.subTest(trial=trial,asset=n,field=k):
                        self.assertEqual(flatten(entry.get(k,[]),grains[n]),expected)
                for s in sorted(dirty[n])[:3]:
                    why=result.explain(n,t(s)); path=why["impact_path"]
                    self.assertIn(datetime.fromisoformat(path[0]["partition"][:-1]),changes[path[0]["asset"]])
                    for x,y in zip(path,path[1:]):
                        self.assertIn((x["asset"],datetime.fromisoformat(x["partition"][:-1])),
                                      needs[y["asset"]][datetime.fromisoformat(y["partition"][:-1])])
                    if s in blocked[n]:
                        witness=why["blocker_path"][-1]; k=datetime.fromisoformat(witness["partition"][:-1])
                        owner=witness["asset"]
                        self.assertTrue(k not in slots[owner] or k in gaps[owner]-dirty[owner])

    def test_century_in_a_handful_of_runs(self):
        model={"version":1,"assets":[{"name":"events","grain":"hour","extent":["1900-01-01","2100-01-01"]},
              {"name":"ledger","grain":"month","extent":["1900-01-01","2100-01-01"],"reads":[{"asset":"events"}]}]}
        g=Graph.from_dict(model)
        p=plan(g,Scenario.from_dict(g,{"version":1,"corrected":{"events":[["1900-01-01","2100-01-01"]]}}),max_runs=3)
        self.assertEqual(p.to_dict()["totals"]["runnable"],2400)
        self.assertEqual(len(p.assets["ledger"].runnable.runs),1)
        self.assertEqual(p.to_dict()["totals"]["corrected"],(datetime(2100,1,1)-datetime(1900,1,1)).days*24)
