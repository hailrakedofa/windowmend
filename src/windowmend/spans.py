"""Immutable half-open integer spans; cost depends on runs, not slot count."""
from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
from typing import Iterable, Iterator


@dataclass(frozen=True, init=False)
class Spans:
    runs: tuple[tuple[int, int], ...]

    def __init__(self, pairs: Iterable[tuple[int, int]] = ()):
        merged: list[tuple[int, int]] = []
        for a, b in sorted(pairs):
            if type(a) is not int or type(b) is not int or b < a:
                raise ValueError("invalid integer span")
            if a == b:
                continue
            if merged and a <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(b, merged[-1][1]))
            else:
                merged.append((a, b))
        object.__setattr__(self, "runs", tuple(merged))

    def __iter__(self) -> Iterator[tuple[int, int]]:
        return iter(self.runs)

    def __bool__(self) -> bool:
        return bool(self.runs)

    @property
    def size(self) -> int:
        return sum(b - a for a, b in self)

    def __or__(self, other: Spans) -> Spans:
        return Spans((*self.runs, *other.runs))

    def __and__(self, other: Spans) -> Spans:
        i = j = 0
        out = []
        while i < len(self.runs) and j < len(other.runs):
            a, b = self.runs[i]
            c, d = other.runs[j]
            if max(a, c) < min(b, d):
                out.append((max(a, c), min(b, d)))
            if b <= d:
                i += 1
            if d <= b:
                j += 1
        return Spans(out)

    def __sub__(self, other: Spans) -> Spans:
        j = 0
        out = []
        for a, b in self:
            while j < len(other.runs) and other.runs[j][1] <= a:
                j += 1
            k = j
            while k < len(other.runs):
                c, d = other.runs[k]
                if c >= b:
                    break
                if a < c:
                    out.append((a, c))
                a = max(a, d)
                if a >= b:
                    break
                k += 1
            if a < b:
                out.append((a, b))
            j = k
        return Spans(out)

    def contains(self, index: int) -> bool:
        i = bisect_right(self.runs, (index, float("inf"))) - 1
        return i >= 0 and index < self.runs[i][1]
