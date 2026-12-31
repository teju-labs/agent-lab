"""Offline contract check for a manually reviewed E03 candidate."""

from itertools import product
from types import MappingProxyType


def check(candidate):
    records = ({}, {"id": None}, {"id": 1}, {"id": "1"}, {"id": 0}, {"id": ""})
    pages = [p for n in range(3) for p in product(records, repeat=n)]
    ids = [{r["id"] for r in p if r.get("id") is not None} for p in pages]
    count = 0
    for indices in product(range(len(pages)), repeat=3):
        a, b, c = (ids[i] for i in indices)
        expected = (a & b) | (a & c) | (b & c)
        original = [list(pages[i]) for i in indices]
        mutable = [[dict(r) for r in page] for page in original]
        frozen = (map(MappingProxyType, page) for page in original)
        for data in (mutable, frozen):
            result = candidate(data)
            if type(result) is not set or result != expected or mutable != original:
                raise AssertionError((indices, expected, result, mutable))
            count += 1
    return count
