"""Red-flag alerts, symptom classification and the final result.

Internal path codes (A–D) are kept for statistics and tests; the user never sees
the word "path": the UI shows plain-language groups and an attention level.

  D  emergency red flag present
  C  at least one symptom has a usable cancer association (guideline rule, or the
     official-source channel with persistence) -> "worth checking for <type>"
  B  needs medical evaluation, no specific cancer association
  A  no warning signs now -> self-care + safety-netting (never a guarantee)
"""
from __future__ import annotations

from ..db import fetch_all
from .conditions import concepts_in, evaluate
from .kb import KB
from .questions import Derived, derive, is_persistent, to_facts

ACTION_RANK = {"refer": 0, "urgent_test": 1, "consider_refer": 2, "consider_urgent_test": 3, "consider_test": 4}
STRENGTH_AR = {
    "refer": "ارتباط قوي وفق إرشادات سريرية معتمدة دوليًا (يُنصح بالإحالة لطبيب متخصص)",
    "urgent_test": "يستدعي فحصًا قريبًا وفق إرشادات سريرية معتمدة دوليًا",
    "consider_refer": "قد يستدعي التحقق وفق إرشادات سريرية معتمدة دوليًا",
    "consider_urgent_test": "قد يستدعي فحصًا قريبًا وفق إرشادات سريرية معتمدة دوليًا",
    "consider_test": "قد يطلب الطبيب فحصًا للاطمئنان",
    "official": "عرض مدرج ضمن أعراض هذا النوع لدى جهات صحية رسمية، ومستمر دون سبب معروف",
}
ATTENTION = {
    "emergency": ("فوري", "توجّه إلى الطوارئ الآن أو اتصل بالإسعاف 123."),
    "urgent": ("عاجل — خلال 24 إلى 48 ساعة", "احجز موعدًا عاجلًا مع طبيب أو توجه لعيادة طوارئ خلال يوم أو يومين."),
    "soon": ("في أقرب وقت — خلال أيام", "احجز موعدًا مع الطبيب المتخصص في أقرب وقت، ويفضل خلال أيام وألا يتجاوز أسبوعين."),
    "two_weeks": ("خلال أسبوعين", "احجز موعدًا مع الطبيب المتخصص خلال الأسبوعين القادمين."),
    "weeks": ("خلال أسابيع قليلة", "احجز موعدًا مع الطبيب المختص خلال الأسابيع القادمة لمعرفة السبب."),
    "self_care": ("متابعة ذاتية", "لا توجد حاليًا علامات تستدعي تقييمًا عاجلًا. راقب الأعراض، وراجع الطبيب إذا استمرت أكثر من 3 أسابيع أو ساءت أو ظهرت أعراض جديدة."),
}
FORBIDDEN_WORDS = ("مصاب", "سليم", "مريض بالسرطان", "لديك سرطان", "أنت مصاب", "تشخيصك")


# ---------------------------------------------------------------------------
def red_flags(state: dict, kb: KB, d: Derived | None = None) -> list[dict]:
    d = d or derive(state, kb)
    f = to_facts(state, d)
    hits, covered = [], set()
    for rf in kb.red_flags:                            # emergency first
        used: set[str] = set()
        if evaluate(rf["when"], f, used):
            key = frozenset(used or concepts_in(rf["when"]))
            if any(key <= c for c in covered):        # a more serious alert already covers these symptoms
                continue
            covered.add(key)
            hits.append({"id": rf["id"], "level": rf["level"], "symptom_ar": rf["symptom_ar"],
                         "message_ar": rf["message_ar"], "concepts": sorted(used),
                         "source_name": rf["source_name"], "source_url": rf["source_url"],
                         "review_status": rf["review_status"]})
    return hits


def new_alerts(state: dict, kb: KB) -> list[dict]:
    """Alerts not shown before — returned right after the answer that triggered them,
    BEFORE the next question (the assessment then continues)."""
    shown = set(state.setdefault("alerts_shown", []))
    out = [h for h in red_flags(state, kb) if h["id"] not in shown]
    state["alerts_shown"] = sorted(shown | {h["id"] for h in out})
    return out


# ---------------------------------------------------------------------------
def _matched_rules(state: dict, kb: KB, d: Derived) -> list[dict]:
    f = to_facts(state, d)
    out = []
    for r in kb.rules:
        used: set[str] = set()
        if evaluate(r["when"], f, used):
            out.append({**r, "used": used, "usable": kb.usable(r["review_status"]),
                        "demo": r["review_status"] != "Verified"})
    return out


def _official_channel(code: str, c: dict, kb: KB, d: Derived) -> dict[int, list[dict]]:
    """cancer_id -> evidence rows, for symptoms that satisfy the official-source channel."""
    if not kb.channel or not kb.usable(kb.channel["review_status"]):
        return {}
    if not c["unexplained"] or not is_persistent(c):
        return {}
    links = kb.concept_cancers(code, usable_only=True)
    out = {}
    if kb.concepts[code]["specificity"] == "specific":
        extra = c.get("trend") == "worse" or (c.get("severity") or 0) >= 2 or \
            c.get("frequency") in ("weekly", "daily") or c.get("prior") == "yes_undiagnosed"
        if extra:
            out = links
    else:   # nonspecific: needs a second persistent, unexplained symptom linked to the same type
        for cid, evs in links.items():
            partners = [o for o, oc in d.concepts.items() if o != code and oc["unexplained"] and is_persistent(oc)
                        and cid in kb.concept_cancers(o, usable_only=True)]
            if partners:
                out[cid] = evs
    return out


def build_result(state: dict, kb: KB) -> dict:
    d = derive(state, kb)
    p = state["profile"]
    a = state.get("answers", {})
    flags = red_flags(state, kb, d)
    rules = _matched_rules(state, kb, d)
    usable_rules = [r for r in rules if r["usable"]]

    cancers: dict[int, dict] = {}
    symptom_cancers: dict[str, set[int]] = {}

    def add_reason(cid: int, codes: set[str], reason: dict, tests: str | None, specialty: str | None, action: str):
        cancer = kb.cancers[cid]
        e = cancers.setdefault(cid, {"cancer_id": cid, "slug": cancer["slug"], "name_ar": cancer["name_ar"],
                                     "reasons": [], "symptoms": set(), "tests_ar": [], "specialty_ar": set(),
                                     "best_action": action, "demo": False})
        e["reasons"].append(reason)
        e["symptoms"] |= codes
        if tests and tests not in e["tests_ar"]:
            e["tests_ar"].append(tests)
        e["specialty_ar"].add(specialty or cancer.get("specialty_ar") or "طبيب مختص")
        if ACTION_RANK.get(action, 9) < ACTION_RANK.get(e["best_action"], 9):
            e["best_action"] = action
        e["demo"] = e["demo"] or reason.get("demo", False)
        for cd in codes:
            symptom_cancers.setdefault(cd, set()).add(cid)

    for r in usable_rules:
        if r["path"] != "C":
            continue
        for cid in r.get("cancer_ids") or []:
            add_reason(cid, set(r["used"]), {
                "type": "guideline", "rule_id": r["id"], "text_ar": r["why_ar"], "strength_ar": STRENGTH_AR[r["action"]],
                "source_name": r["source_name"], "source_url": r["source_url"], "demo": r["demo"]},
                r.get("tests_ar"), r.get("specialty_ar"), r["action"])

    # guideline first: the official-source channel only covers symptoms no usable guideline rule addresses
    guideline_codes = {cd for r in usable_rules for cd in r["used"]}
    for code, c in d.concepts.items():
        if code in guideline_codes:
            continue
        for cid, evs in _official_channel(code, c, kb, d).items():
            if not _cancer_ok(kb, cid, p):
                continue
            ev = evs[0]
            add_reason(cid, {code}, {
                "type": "official_source", "text_ar": f"«{ev['text_ar'] or ev['text_en']}» مدرج ضمن أعراض {kb.cancers[cid]['name_ar']}",
                "strength_ar": STRENGTH_AR["official"], "source_name": ev["source_name"], "source_url": ev["source_url"],
                "demo": ev["review_status"] != "Verified"},
                kb.concepts[code].get("tests_ar"), kb.cancers[cid].get("specialty_ar"), "consider_refer")

    # research context from case reports (never a reason on its own)
    for cid, e in cancers.items():
        ctx = []
        for code in sorted(e["symptoms"]):
            cc = kb.case_counts.get((cid, code))
            if cc and cc["n"] >= 5 and any(kb.usable(s) for s in cc["statuses"]):
                ctx.append({"concept": code, "n": cc["n"],
                            "text_ar": f"ورد «{kb.concepts[code]['name_ar']}» في {cc['n']} تقرير حالة منشور عن {e['name_ar']} في قاعدة بياناتنا."})
        e["case_context"] = ctx
        e["case_context_note_ar"] = ("تقارير الحالات المنشورة تميل لوصف الحالات النادرة أو غير المعتادة، "
                                    "لذلك نعرض عددها كسياق بحثي فقط وليس كنسبة احتمال.") if ctx else None
        e["symptoms"] = sorted(e["symptoms"])
        e["specialty_ar"] = sorted(e["specialty_ar"])
        e["strength_ar"] = STRENGTH_AR[e["best_action"]]
        e["why_listed_ar"] = "؛ ".join(dict.fromkeys(r["text_ar"] for r in e["reasons"]))

    # ---- per-symptom classification ----
    b_rules_by_code: dict[str, list[dict]] = {}
    for r in usable_rules:
        if r["path"] == "B":
            for cd in r["used"]:
                b_rules_by_code.setdefault(cd, []).append(r)

    symptoms_out = []
    tests_all: list[str] = []
    specialties: list[str] = []
    for code, c in d.concepts.items():
        meta = kb.concepts[code]
        my_flags = [fl for fl in flags if code in fl["concepts"]]
        linked = sorted(symptom_cancers.get(code, set()))
        if my_flags:
            category = "urgent"
        elif linked:
            category = "cancer_link"
        elif b_rules_by_code.get(code) or (c["unexplained"] and (is_persistent(c) or (c.get("severity") or 0) >= 2
                                                                or c.get("trend") == "worse" or meta["specificity"] == "specific")):
            category = "evaluation"
        else:
            category = "lifestyle"
        tests = [r["tests_ar"] for r in b_rules_by_code.get(code, [])] + ([meta["tests_ar"]] if meta.get("tests_ar") else [])
        if category in ("urgent", "cancer_link", "evaluation"):
            for t in tests:
                if t not in tests_all:
                    tests_all.append(t)
            if meta.get("specialty_ar") and meta["specialty_ar"] not in specialties:
                specialties.append(meta["specialty_ar"])
        symptoms_out.append({
            "code": code, "name_ar": meta["name_ar"], "category": category, "how_reported": c["how"],
            "summary_ar": _summarize(c), "flags": my_flags,
            "linked_cancers": [{"slug": kb.cancers[x]["slug"], "name_ar": kb.cancers[x]["name_ar"]} for x in linked],
            "other_causes_ar": meta.get("other_causes_ar"), "when_eval_ar": meta.get("when_eval_ar"),
            "self_care_ar": meta.get("self_care_ar") if category == "lifestyle" else None,
            "specialty_ar": meta.get("specialty_ar"), "tests_ar": tests,
            "test_reasons_ar": [r["why_ar"] for r in b_rules_by_code.get(code, [])],
            "content_review_status": kb.concept_status.get(code),
        })

    for e in cancers.values():
        for s in e["specialty_ar"]:
            if s not in specialties:
                specialties.insert(0, s)

    # ---- overall path + attention ----
    if any(fl["level"] == "emergency" for fl in flags):
        path, attention = "D", "emergency"
    elif cancers:
        path = "C"
        best = min(ACTION_RANK[e["best_action"]] for e in cancers.values())
        attention = "urgent" if any(fl["level"] == "urgent" for fl in flags) else ("soon" if best <= 1 else "two_weeks")
    elif any(s["category"] in ("evaluation", "urgent") for s in symptoms_out):
        path = "B"
        attention = "urgent" if flags else "weeks"
    else:
        path, attention = "A", "self_care"

    att_label, att_text = ATTENTION[attention]
    groups = {k: [s for s in symptoms_out if s["category"] == k] for k in ("urgent", "cancer_link", "evaluation", "lifestyle")}

    result = {
        "path": path,
        "attention": {"level": attention, "label_ar": att_label, "text_ar": att_text},
        "headline_ar": _headline(path, attention, groups, cancers),
        "symptoms": symptoms_out,
        "groups": {k: [s["code"] for s in v] for k, v in groups.items()},
        "alerts": flags,
        "history": _history_summary(state, kb, d),
        "cancer_evidence": {
            "has_association": bool(cancers),
            "summary_ar": ("وجدنا ارتباطًا في الأدلة الطبية بين بعض أعراضك وأنواع محددة من السرطان. هذا ليس تشخيصًا، "
                           "بل سبب وجيه للتحقق عند الطبيب لاستبعاد الاحتمال أو اكتشافه مبكرًا.") if cancers else
                          ("الأعراض التي ذكرتها لا تستوفي حاليًا معايير الارتباط بنوع محدد من السرطان في قاعدة أدلتنا المعتمدة. "
                           "هذا لا يعني ضمانًا بعدم وجود أي مرض، لذلك اتبع إرشادات المتابعة أدناه."),
            "types": sorted(cancers.values(), key=lambda e: (ACTION_RANK[e["best_action"]], e["name_ar"])),
        },
        "tests_ar": tests_all,
        "specialties_ar": specialties,
        "lifestyle_ar": _lifestyle(a, d, kb),
        "screening_ar": _screening(p),
        "free_text": {"text": d.free_text, "matched": [c for c, how in d.reported.items() if how == "complaint"
                                                       and c not in (a.get("complaints") or [])]} if d.free_text else None,
        "minor": p["age"] < 18,
        "minor_note_ar": "لأن عمرك أقل من 18 عامًا: اعرض هذه النتيجة على ولي أمرك، ويفضل المراجعة مع طبيب أطفال." if p["age"] < 18 else None,
        "demo_mode": kb.demo,
        "disclaimer_ar": ("هذا تقييم مبدئي للتوعية وتوجيهك للخطوة المناسبة، وليس تشخيصًا طبيًا ولا بديلًا عن الطبيب. "
                          "لا يمكن لأي أداة إلكترونية تأكيد وجود مرض أو نفيه."),
        "steps": len(state.get("history", [])),
    }
    return result


def _cancer_ok(kb: KB, cid: int, p: dict) -> bool:
    req = kb.cancers[cid].get("anatomy_required") or []
    return all(p["anatomy"].get(r) for r in req)


DUR_AR = {3: "أقل من أسبوع", 14: "من أسبوع إلى 3 أسابيع", 45: "من 3 أسابيع إلى 3 أشهر", 135: "من 3 إلى 6 أشهر", 270: "أكثر من 6 أشهر"}
TREND_AR = {"worse": "يزداد", "same": "ثابت", "better": "يتحسن", "fluctuating": "متذبذب"}
SEV_AR = {0: "لا يؤثر على النشاط", 1: "تأثير بسيط", 2: "تأثير متوسط", 3: "تأثير شديد"}


def _summarize(c: dict) -> str:
    parts = []
    if c.get("duration_days"):
        parts.append(f"المدة: {DUR_AR.get(c['duration_days'], str(c['duration_days']) + ' يوم')}")
    if c.get("severity") is not None:
        parts.append(SEV_AR[c["severity"]])
    if c.get("trend"):
        parts.append(TREND_AR[c["trend"]])
    if c.get("cause") == "yes":
        parts.append("له سبب معروف")
    return "، ".join(parts)


def _headline(path: str, attention: str, groups: dict, cancers: dict) -> str:
    if path == "D":
        names = "، ".join(s["name_ar"] for s in groups["urgent"])
        return f"بعض ما ذكرته ({names}) يحتاج رعاية طبية عاجلة الآن. اطلب المساعدة فورًا."
    if path == "C":
        names = "، ".join(e["name_ar"] for e in cancers.values())
        return (f"ننصحك بزيارة طبيب متخصص قريبًا. بعض أعراضك يرتبط في الأدلة الطبية بـ: {names} — "
                "وهذا ارتباط يستدعي التحقق وليس تشخيصًا، وكثير من هذه الأعراض يكون له أسباب أبسط.")
    if path == "B":
        return "أعراضك تحتاج تقييمًا طبيًا لمعرفة سببها، ولا يوجد في أدلتنا ارتباط كافٍ بنوع محدد من السرطان."
    return ("لا تظهر حاليًا علامات إنذار تستدعي تقييمًا عاجلًا للسرطان. هذا ليس ضمانًا بعدم وجود مرض؛ "
            "تابع الأعراض والتزم بالفحوص الوقائية المناسبة لعمرك.")


def _history_summary(state: dict, kb: KB, d: Derived) -> dict:
    a = state.get("answers", {})
    from .questions import MEDICAL_HISTORY
    labels = {o["value"]: o["label"] for o in MEDICAL_HISTORY}
    fam = [kb.cancers[int(x)]["name_ar"] for x in (a.get("family_history") or []) if x.isdigit() and int(x) in kb.cancers]
    smoking = {"never": "لا يدخن", "former": "مدخن سابق", "current": "مدخن حالي"}.get(a.get("smoking"))
    prior = [kb.concepts[c]["name_ar"] for c, v in d.concepts.items() if (v.get("prior") or "").startswith("yes")]
    return {
        "conditions_ar": [labels[x] for x in (a.get("medical_history") or []) if x in labels],
        "family_ar": fam, "family_unknown": "unknown" in (a.get("family_history") or []),
        "previous_cancer": a.get("previous_cancer") == "yes",
        "smoking_ar": smoking, "alcohol": a.get("alcohol"),
        "prior_episodes_ar": prior,
        "risk_habits_ar": [h["text_ar"] for cid, _ in d.candidates for h in kb.habits.get(cid, [])
                           if str(h["id"]) in (a.get(f"risk:{kb.cancers[cid]['slug']}") or [])],
    }


def _lifestyle(a: dict, d: Derived, kb: KB) -> list[str]:
    tips = []
    if a.get("smoking") == "current":
        tips.append("الإقلاع عن التدخين (سجائر وشيشة) هو أهم خطوة وقائية؛ اطلب من طبيبك المساعدة، فالفائدة تبدأ من أول يوم.")
    if a.get("alcohol") in ("occasional", "regular"):
        tips.append("تجنب الكحول؛ فهو مرتبط بعدة أنواع من السرطان.")
    if a.get("activity") == "low":
        tips.append("استهدف 150 دقيقة أسبوعيًا من النشاط المعتدل مثل المشي السريع.")
    if a.get("diet") == "rare":
        tips.append("أضف الخضروات والفاكهة الطازجة إلى وجباتك يوميًا.")
    if a.get("processed_meat") == "daily":
        tips.append("قلل اللحوم المصنعة (اللانشون والسجق والبسطرمة).")
    if a.get("sun") == "yes":
        tips.append("استخدم واقي الشمس وتجنب الشمس وقت الظهيرة.")
    for cid, _ in d.candidates[:2]:
        for h in kb.habits.get(cid, []):
            prev = (h.get("rule") or {}).get("prevention_ar")
            if prev and kb.usable(h["review_status"]) and str(h["id"]) in (a.get(f"risk:{kb.cancers[cid]['slug']}") or []):
                if prev not in tips:
                    tips.append(prev)
    return tips


def _screening(p: dict) -> list[dict]:
    """Age/anatomy-appropriate screening reminders from the library (usable sections only)."""
    rows = fetch_all("""SELECT e.rule, e.review_status, e.source_url, t.name_ar, m.slug, m.anatomy_required
                        FROM evidence_records e JOIN cancer_types t ON t.id = e.cancer_type_id
                        JOIN cancer_type_meta m ON m.cancer_type_id = t.id
                        WHERE e.kind='library_section' AND e.concept_code='screening' AND e.review_status <> 'Rejected'""")
    from .kb import get_kb
    kb = get_kb()
    out = []
    age, an = p["age"], p["anatomy"]
    starts = {"breast": (40, None), "colorectal": (45, None), "cervix": (25, "cervix"), "lung": (50, None),
              "prostate": (55, "prostate")}
    for r in rows:
        rule = r["rule"]
        if rule.get("available") in (False, None) or r["slug"] not in starts:
            continue
        min_age, organ = starts[r["slug"]]
        if age < min_age or (organ and not an.get(organ)) or not kb.usable(r["review_status"]):
            continue
        if r["slug"] == "breast" and not an.get("uterus") and not an.get("ovaries") and p.get("sex") == "male":
            continue
        out.append({"slug": r["slug"], "name_ar": r["name_ar"], "who_ar": rule.get("who"), "start_ar": rule.get("start"),
                    "how_ar": rule.get("how"), "egypt_ar": rule.get("egypt"), "source_url": r["source_url"],
                    "demo": r["review_status"] != "Verified"})
    return out


def scan_forbidden(obj) -> list[str]:
    """Words the result must never contain (used by tests and as a runtime guard)."""
    hits = []
    if isinstance(obj, str):
        hits += [w for w in FORBIDDEN_WORDS if w in obj]
    elif isinstance(obj, dict):
        for k, v in obj.items():
            if k not in ("source_name", "source_url"):
                hits += scan_forbidden(v)
    elif isinstance(obj, list):
        for v in obj:
            hits += scan_forbidden(v)
    return hits
