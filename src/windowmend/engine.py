"""Exact impact and availability propagation over a declared finite partition DAG."""
from __future__ import annotations
from dataclasses import dataclass
from types import MappingProxyType
from collections.abc import Mapping
from .calendar import aligned, boundary, overlap, stamp
from .model import Asset, Edge, Graph, Scenario
from .spans import Spans


def required(up: Asset, down: Asset, edge: Edge, outputs: Spans) -> Spans:
    """Pull an output set back to all its required inputs (not clipped to extents)."""
    runs=[]
    for a,b in outputs:
        lo,hi=overlap(up.grain,boundary(down.grain,a),boundary(down.grain,b))
        runs.append((lo-edge.lag-edge.lookback,hi-edge.lag))
    return Spans(runs)


def consumers(up: Asset, down: Asset, edge: Edge, inputs: Spans) -> Spans:
    """Push inputs forward to their precise consumers inside the declared extent."""
    runs=[]
    for a,b in inputs:
        left=boundary(up.grain,a+edge.lag)
        right=boundary(up.grain,b+edge.lag+edge.lookback)
        runs.append(overlap(down.grain,left,right))
    return Spans(runs)&down.extent


@dataclass(frozen=True)
class AssetPlan:
    dirty: Spans
    runnable: Spans
    blocked: Spans
    stage: int


def _time_runs(a: Asset, runs: Spans):
    return [[stamp(boundary(a.grain,x)),stamp(boundary(a.grain,y))] for x,y in runs]


@dataclass(frozen=True)
class Plan:
    graph: Graph
    scenario: Scenario
    assets: Mapping[str,AssetPlan]

    def to_dict(self) -> dict:
        result={"version":1,"status":"ready","totals":{k:0 for k in ("corrected","affected","runnable","blocked")},
                "assets":{},"stages":[]}
        for n in self.graph.order:
            a=self.graph.assets[n]; p=self.assets[n]
            groups={"corrected": self.scenario.corrected[n],
                    "affected": p.dirty if a.reads else Spans(),
                    "runnable":p.runnable,"blocked":p.blocked}
            if not any(groups.values()): continue
            result["assets"][n]={"grain":a.grain,**{k:_time_runs(a,v) for k,v in groups.items()}}
            for k,s in groups.items(): result["totals"][k]+=s.size
            if p.runnable:
                while len(result["stages"])<p.stage: result["stages"].append([])
                result["stages"][p.stage-1].append(n)
        if result["totals"]["blocked"]: result["status"]="partial"
        return result

    def _slot(self,n,i):
        return {"asset":n,"partition":stamp(boundary(self.graph.assets[n].grain,i))}

    def explain(self, n: str, key: str) -> dict:
        """Return one deterministic impact path and, if blocked, one missing-input path."""
        if n not in self.graph.assets: raise ValueError(f"unknown asset {n}")
        a=self.graph.assets[n]; i=aligned(a.grain,key)
        if not a.extent.contains(i): raise ValueError("partition outside declared extent")
        p=self.assets[n]
        state=("corrected" if self.scenario.corrected[n].contains(i) else
               "blocked" if p.blocked.contains(i) else
               "runnable" if p.runnable.contains(i) else "unaffected")
        result={**self._slot(n,i),"state":state,"impact_path":[],"blocker_path":[]}
        if not p.dirty.contains(i): return result
        cur,idx=n,i; path=[]
        while True:
            path.append(self._slot(cur,idx))
            if not self.graph.assets[cur].reads: break
            child=self.graph.assets[cur]
            for e in child.reads:
                parent=self.graph.assets[e.asset]
                hits=required(parent,child,e,Spans([(idx,idx+1)]))&self.assets[e.asset].dirty
                if hits:
                    cur,idx=e.asset,hits.runs[0][0]
                    break
            else: raise AssertionError("dirty partition lacks corrected ancestor")
        result["impact_path"]=list(reversed(path))
        if state!="blocked": return result
        cur,idx=n,i; path=[self._slot(cur,idx)]
        while True:
            child=self.graph.assets[cur]
            for e in child.reads:
                parent=self.graph.assets[e.asset]; pp=self.assets[e.asset]
                needed=required(parent,child,e,Spans([(idx,idx+1)]))
                outside=needed-parent.extent
                holes=needed&(self.scenario.missing[e.asset]-pp.dirty)
                if outside or holes:
                    missing=outside or holes; where=missing.runs[0][0]
                    path.append({**self._slot(e.asset,where),"reason":"outside_extent" if outside else "declared_missing"})
                    result["blocker_path"]=path
                    return result
                chain=needed&pp.blocked
                if chain:
                    cur,idx=e.asset,chain.runs[0][0]; path.append(self._slot(cur,idx))
                    break
            else: raise AssertionError("blocked partition lacks unavailable input")


def plan(graph: Graph, scenario: Scenario, *, max_runs: int=250000) -> Plan:
    """Build a deterministic plan without allocating a record per partition.

    max_runs bounds the total number of retained dirty/runnable/blocked spans.
    It is not a RAM/CPU sandbox. Fail with ValueError instead of truncating.
    A scenario must have been decoded against this catalog or a semantically
    equivalent one. Re-decode the original incident after any contract change.
    """
    if scenario._contract != graph._contract_key():
        raise ValueError("scenario contract does not match graph; rebuild Scenario.from_dict with this Graph")
    if type(max_runs) is not int or max_runs<1: raise ValueError("max_runs must be positive")
    state={}; used=0
    for n in graph.order:
        a=graph.assets[n]; dirty=scenario.corrected[n]; blocked=Spans(); stage=0
        for e in a.reads:
            up=graph.assets[e.asset]; pp=state[e.asset]
            dirty=dirty|consumers(up,a,e,pp.dirty)
        if a.reads and dirty:
            for e in a.reads:
                up=graph.assets[e.asset]; pp=state[e.asset]
                need=required(up,a,e,dirty)
                unavailable=(need-up.extent)|(need&((scenario.missing[e.asset]-pp.dirty)|pp.blocked))
                blocked=blocked|(dirty&consumers(up,a,e,unavailable))
            runnable=dirty-blocked
            if runnable:
                parent_stages=[state[e.asset].stage for e in a.reads
                               if required(graph.assets[e.asset],a,e,runnable)&state[e.asset].runnable]
                stage=1+max(parent_stages,default=0)
        else: runnable=Spans()
        used+=sum(len(s.runs) for s in (dirty,blocked,runnable))
        if used>max_runs: raise ValueError("retained span limit exceeded; narrow the scenario")
        state[n]=AssetPlan(dirty,runnable,blocked,stage)
    return Plan(graph,scenario,MappingProxyType(state))
