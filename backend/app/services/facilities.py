from ..db import fetch_all

BREAST_CODES = {"breast_lump", "breast_change", "nipple_change", "axillary_lump"}


def facilities_for(result: dict, profile: dict) -> list[dict]:
    """Pick the relevant entries of the Egypt directory for this result (no invented places)."""
    rows = fetch_all("SELECT * FROM facilities WHERE review_status <> 'Rejected' ORDER BY id")
    codes = {s["code"] for s in result.get("symptoms", [])}
    female = profile["anatomy"].get("uterus") or profile["anatomy"].get("ovaries") or profile.get("sex") == "female"
    minor = profile["age"] < 18
    out = []
    for r in rows:
        keep = False
        if r["kind"] == "emergency":
            keep = result["path"] == "D" or result["attention"]["level"] == "urgent"
        elif "57357" in (r["name_en"] or ""):
            keep = minor
        elif "Baheya" in (r["name_en"] or "") or "Women" in (r["name_en"] or ""):
            keep = female and not minor and (bool(codes & BREAST_CODES) or result["path"] == "A")
        elif "National Cancer Institute" in (r["name_en"] or ""):
            keep = not minor and result["path"] in ("C", "D")
        if keep:
            out.append(_public(r))
    return out


def _public(r: dict) -> dict:
    return {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in r.items()}


def all_facilities() -> list[dict]:
    return [_public(r) for r in fetch_all("SELECT * FROM facilities WHERE review_status <> 'Rejected' ORDER BY kind, id")]
