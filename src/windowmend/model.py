"""Versioned, fail-closed JSON input; immutable dependency graph."""
from __future__ import annotations
from dataclasses import dataclass, field
import heapq, json, re
from pathlib import Path
from types import MappingProxyType
from collections.abc import Mapping
from .calendar import GRAINS, aligned
from .spans import Spans

NAME=re.compile(r"[a-z][a-z0-9_]{0,62}\Z",re.ASCII)
MAX_BYTES=4*1024*1024


def load_json(path: str | Path) -> object:
    def pairs(xs):
        d={}
        for k,v in xs:
            if k in d: raise ValueError(f"duplicate JSON field {k!r}")
            d[k]=v
        return d
    with open(path,"rb") as f: raw=f.read(MAX_BYTES+1)
    if len(raw)>MAX_BYTES: raise ValueError("JSON input exceeds 4 MiB")
    return json.loads(raw.decode("utf-8"),object_pairs_hook=pairs,
                      parse_constant=lambda s: _reject(f"non-finite JSON value {s}"))


def _reject(message): raise ValueError(message)


def fields(o, required, optional=()):
    if not isinstance(o,dict): raise ValueError("expected JSON object")
    missing=set(required)-o.keys(); extra=o.keys()-set(required)-set(optional)
    if missing or extra: raise ValueError(f"missing fields {sorted(missing)}, unknown fields {sorted(extra)}")


def name(s):
    if not isinstance(s,str) or not NAME.fullmatch(s): raise ValueError(f"invalid asset name {s!r}")
    return s


def version(o, required, optional=()):
    fields(o,("version",*required),optional)
    if type(o["version"]) is not int or o["version"]!=1: raise ValueError("expected version 1")


def ranges(raw,grain):
    if not isinstance(raw,list): raise ValueError("ranges must be an array")
    out=[]
    for pair in raw:
        if not isinstance(pair,list) or len(pair)!=2: raise ValueError("range must be [start, exclusive end]")
        a,b=(aligned(grain,k) for k in pair)
        if a>=b: raise ValueError("range must be non-empty and ordered")
        out.append((a,b))
    return Spans(out)


@dataclass(frozen=True)
class Edge:
    asset: str
    lookback: int=0
    lag: int=0


@dataclass(frozen=True)
class Asset:
    name: str
    grain: str
    extent: Spans
    reads: tuple[Edge,...]

# An exact normalized value, not object identity or a potentially colliding hash.
_ContractKey = tuple[tuple[str, str, tuple[tuple[int,int],...],
                           tuple[tuple[str,int,int],...]],...]

@dataclass(frozen=True)
class Graph:
    assets: Mapping[str,Asset]
    order: tuple[str,...]

    def _contract_key(self) -> _ContractKey:
        return tuple((n,a.grain,a.extent.runs,
                      tuple((e.asset,e.lookback,e.lag) for e in a.reads))
                     for n,a in sorted(self.assets.items()))

    @classmethod
    def from_dict(cls,obj):
        version(obj,("assets",))
        rows=obj["assets"]
        if not isinstance(rows,list) or not 1<=len(rows)<=512: raise ValueError("expected 1..512 assets")
        assets={}
        for row in rows:
            fields(row,("name","grain","extent"),("reads",))
            n=name(row["name"]); g=row["grain"]
            if g not in GRAINS: raise ValueError(f"invalid grain for {n}")
            if n in assets: raise ValueError(f"duplicate asset {n}")
            e=ranges([row["extent"]],g); edges=[]
            raw=row.get("reads",[])
            if not isinstance(raw,list) or len(raw)>64: raise ValueError("reads must contain at most 64 dependencies")
            for item in raw:
                fields(item,("asset",),("lookback","lag"))
                src=name(item["asset"]); lb=item.get("lookback",0); lag=item.get("lag",0)
                if any(type(k) is not int or not 0<=k<=120 for k in (lb,lag)):
                    raise ValueError("lookback and lag must be integers 0..120")
                if any(x.asset==src for x in edges): raise ValueError(f"duplicate edge {src} -> {n}")
                edges.append(Edge(src,lb,lag))
            assets[n]=Asset(n,g,e,tuple(sorted(edges,key=lambda x:x.asset)))
        followers={n:[] for n in assets}; counts={}
        for n,a in assets.items():
            counts[n]=len(a.reads)
            for edge in a.reads:
                if edge.asset not in assets: raise ValueError(f"unknown parent {edge.asset} in {n}")
                followers[edge.asset].append(n)
        q=[n for n in assets if counts[n]==0]; heapq.heapify(q); order=[]
        while q:
            n=heapq.heappop(q); order.append(n)
            for t in followers[n]:
                counts[t]-=1
                if counts[t]==0: heapq.heappush(q,t)
        if len(order)!=len(assets): raise ValueError("dependency cycle")
        return cls(MappingProxyType(assets),tuple(order))


@dataclass(frozen=True)
class Scenario:
    corrected: Mapping[str,Spans]
    missing: Mapping[str,Spans]
    _contract: _ContractKey = field(repr=False)

    @classmethod
    def from_dict(cls,graph,obj):
        version(obj,("corrected",),("missing",))
        def mapping(field):
            data=obj.get(field,{})
            if not isinstance(data,dict): raise ValueError(f"{field} must be an object")
            result={n:Spans() for n in graph.order}
            for n,raw in data.items():
                if n not in graph.assets: raise ValueError(f"unknown asset {n}")
                a=graph.assets[n]; s=ranges(raw,a.grain)
                if field=="corrected" and s and a.reads: raise ValueError(f"only source assets may be corrected: {n}")
                if s-a.extent: raise ValueError(f"{n} {field} outside extent")
                result[n]=s
            return MappingProxyType(result)
        c=mapping("corrected"); m=mapping("missing")
        for n in graph.order:
            if c[n]&m[n]: raise ValueError(f"{n}: corrected and missing overlap")
        # Store a snapshot: slot indices have meaning only within this complete
        # decoded catalog, including edge semantics and declared extents.
        return cls(c,m,graph._contract_key())
