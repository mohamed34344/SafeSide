"""Evaluator for the small condition language used by red flags and guideline rules
(documented at the top of database/seeds/rules.yaml)."""
from __future__ import annotations

from dataclasses import dataclass, field

PERSISTENT_DAYS = 21


@dataclass
class Facts:
    age: int
    anatomy: dict[str, bool]
    concepts: dict[str, dict]            # code -> {duration_days, unexplained, attrs:{...}, ...}
    facts: set[str] = field(default_factory=set)


def concepts_in(node) -> set[str]:
    """All concept codes a condition mentions (used to link symptoms to a matched rule)."""
    out: set[str] = set()
    if isinstance(node, dict):
        if "c" in node:
            out.add(node["c"])
        for v in node.values():
            if isinstance(v, (dict, list)):
                out |= concepts_in(v)
    elif isinstance(node, list):
        for v in node:
            out |= concepts_in(v)
    return out


def evaluate(node: dict, f: Facts, used: set[str] | None = None) -> bool:
    """True if the condition holds. `used` collects the concept codes that made it true."""
    if "and" in node:
        tmp: set[str] = set()
        ok = all(evaluate(n, f, tmp) for n in node["and"])
        if ok and used is not None:
            used |= tmp
        return ok
    if "or" in node:
        hit = False
        for n in node["or"]:
            tmp = set()
            if evaluate(n, f, tmp):
                hit = True
                if used is not None:
                    used |= tmp
        return hit
    if "not" in node:
        return not evaluate(node["not"], f, None)
    if "at_least" in node:
        tmp_all: set[str] = set()
        count = 0
        for n in node["of"]:
            tmp = set()
            if evaluate(n, f, tmp):
                count += 1
                tmp_all |= tmp
        ok = count >= node["at_least"]
        if ok and used is not None:
            used |= tmp_all
        return ok
    if "age_gte" in node:
        return f.age >= node["age_gte"]
    if "age_lt" in node:
        return f.age < node["age_lt"]
    if "anatomy" in node:
        return bool(f.anatomy.get(node["anatomy"]))
    if "fact" in node:
        return node["fact"] in f.facts
    if "c" in node:
        c = f.concepts.get(node["c"])
        if not c:
            return False
        if not node.get("any_cause") and not c.get("unexplained", True):
            return False
        if node.get("persistent") and (c.get("duration_days") or 0) < PERSISTENT_DAYS:
            return False
        for key, allowed in (node.get("attr") or {}).items():
            val = c.get("attrs", {}).get(key)
            vals = val if isinstance(val, list) else [val]
            if not any(v in allowed for v in vals if v is not None):
                return False
        if used is not None:
            used.add(node["c"])
        return True
    raise ValueError(f"unknown condition node: {node}")
