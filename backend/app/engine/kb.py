"""In-memory snapshot of the medical knowledge the engine uses.

Loaded from PostgreSQL, refreshed every 60 s and immediately after a doctor
changes a review status (invalidate()). Review gating lives here:
  * claims about cancer (symptom links, guideline rules, case-report context,
    library text) are usable only when Verified — or Pending/Reviewed in DEMO_MODE,
    where they are marked `demo=True` so the UI shows a "not yet verified" badge;
  * red flags push the user toward care, so they are active unless a doctor Rejected them.
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field

import yaml

from ..config import DATABASE_DIR, get_settings
from ..db import fetch_all

_lock = threading.Lock()
_cache: "KB | None" = None
_loaded_at = 0.0
TTL = 60.0


@dataclass
class KB:
    concepts: dict[str, dict]
    groups: dict[str, str]
    cancers: dict[int, dict]
    slug_to_id: dict[str, int]
    links: dict[str, dict[int, list[dict]]]          # concept -> cancer_id -> [evidence rows]
    case_counts: dict[tuple[int, str], dict]         # (cancer_id, concept) -> {n, evidence}
    red_flags: list[dict]
    rules: list[dict]
    channel: dict | None
    habits: dict[int, list[dict]]
    demo: bool
    concept_status: dict[str, str] = field(default_factory=dict)

    # ---------- gating ----------
    def usable(self, status: str) -> bool:
        if status == "Verified":
            return True
        return self.demo and status in ("Pending", "Reviewed")

    def concept_cancers(self, code: str, usable_only: bool = False) -> dict[int, list[dict]]:
        out = {}
        for cid, evs in self.links.get(code, {}).items():
            evs2 = [e for e in evs if self.usable(e["review_status"])] if usable_only else evs
            if evs2:
                out[cid] = evs2
        return out


def _load() -> KB:
    s = get_settings()
    seeds = yaml.safe_load((DATABASE_DIR / "seeds" / "concepts.yaml").read_text(encoding="utf-8"))
    concepts = {r["code"]: r for r in fetch_all("SELECT * FROM symptom_concepts WHERE active ORDER BY code")}
    cancers = {}
    for r in fetch_all("""SELECT t.id, t.name_en, t.name_ar, m.slug, m.anatomy_required, m.specialty_ar, m.is_blood_cancer
                          FROM cancer_types t LEFT JOIN cancer_type_meta m ON m.cancer_type_id = t.id ORDER BY t.id"""):
        r["slug"] = r["slug"] or f"type-{r['id']}"
        cancers[r["id"]] = r
    slug_to_id = {c["slug"]: cid for cid, c in cancers.items()}

    src_to_concepts: dict[int, list[str]] = {}
    for code, c in concepts.items():
        for sid in c["source_symptom_ids"]:
            src_to_concepts.setdefault(sid, []).append(code)
    links: dict[str, dict[int, list[dict]]] = {}
    for e in fetch_all("""SELECT id, text_ar, text_en, cancer_type_id, source_name, source_url, review_status, origin_id,
                                 source_reliability FROM evidence_records
                          WHERE kind='symptom_link' AND review_status <> 'Rejected'"""):
        for code in src_to_concepts.get(e["origin_id"], []):
            links.setdefault(code, {}).setdefault(e["cancer_type_id"], []).append(e)

    case_counts: dict[tuple[int, str], dict] = {}
    agg = {(r["cancer_type_id"], (r["rule"] or {}).get("symptom_id")): r for r in fetch_all(
        "SELECT id, cancer_type_id, rule, review_status FROM evidence_records WHERE kind='case_report_aggregate'")}
    rows = fetch_all("""SELECT ca.cancer_type_id, cs.symptom_id, count(DISTINCT cs.case_id) AS n
                        FROM case_symptoms cs JOIN cases ca ON ca.id = cs.case_id GROUP BY 1, 2""")
    per_type_symptom = {(r["cancer_type_id"], r["symptom_id"]): r["n"] for r in rows}
    for code, c in concepts.items():
        for cid in cancers:
            n, statuses = 0, []
            for sid in c["db_symptom_ids"]:
                n = max(n, per_type_symptom.get((cid, sid), 0))     # max, not sum: ids overlap in meaning
                ev = agg.get((cid, sid))
                if ev:
                    statuses.append(ev["review_status"])
            if n:
                case_counts[(cid, code)] = {"n": n, "statuses": statuses}

    red_flags, rules, channel = [], [], None
    for e in fetch_all("""SELECT id, kind, rule, review_status, source_name, source_url, text_ar FROM evidence_records
                          WHERE kind IN ('red_flag','guideline_rule') AND review_status <> 'Rejected'"""):
        item = dict(e["rule"], evidence_id=e["id"], review_status=e["review_status"],
                    source_name=e["source_name"], source_url=e["source_url"])
        if e["kind"] == "red_flag":
            red_flags.append(item)
        elif item.get("channel"):
            channel = item
        else:
            rules.append(item)
    # emergency rules first so the most serious alert wins
    red_flags.sort(key=lambda r: 0 if r["level"] == "emergency" else 1)

    habits: dict[int, list[dict]] = {}
    for e in fetch_all("""SELECT id, cancer_type_id, text_ar, text_en, rule, review_status, source_name, source_url
                          FROM evidence_records WHERE kind='risk_factor_link' AND review_status <> 'Rejected' ORDER BY origin_id"""):
        habits.setdefault(e["cancer_type_id"], []).append(e)

    return KB(concepts=concepts, groups=seeds["groups"], cancers=cancers, slug_to_id=slug_to_id, links=links,
              case_counts=case_counts, red_flags=red_flags, rules=rules, channel=channel, habits=habits,
              demo=s.demo_mode, concept_status={k: v["review_status"] for k, v in concepts.items()})


def get_kb() -> KB:
    global _cache, _loaded_at
    with _lock:
        if _cache is None or time.monotonic() - _loaded_at > TTL:
            _cache = _load()
            _loaded_at = time.monotonic()
        return _cache


def invalidate() -> None:
    global _cache
    with _lock:
        _cache = None
