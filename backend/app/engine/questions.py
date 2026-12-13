"""Graph-based adaptive question engine.

The questionnaire is not a fixed list. It is a graph whose nodes are question
templates and whose edges are guard conditions on the answers given so far:

  profile -> breast check -> complaints -> per-symptom branch (red-flag questions
  first, then duration / impact / frequency / trend / cause / prior episodes,
  then symptom-specific modules) -> constitutional screen -> related-symptom
  probes built from the evidence graph (symptom -> cancer type -> its other
  symptoms) -> risk habits for the cancers suggested by the evidence ->
  medical & family history -> prevention questions (only if needed to reach
  the minimum depth).

At each step the engine computes every node whose guard is satisfied and which
has not been answered, and asks the one with the lowest (phase, order) key.
Every answer can therefore open or close branches.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from .conditions import PERSISTENT_DAYS, Facts
from .kb import KB

MIN_STEPS_NON_URGENT = 15
MAX_PROBE_CANCERS = 3
MAX_PROBE_OPTIONS = 6

NONE = "none"


@dataclass
class Question:
    id: str
    kind: str                                  # single | multi | number | text
    text: str
    help: str | None = None
    options: list[dict] = field(default_factory=list)
    phase: int = 0
    order: float = 0.0
    optional: bool = False
    min: float | None = None
    max: float | None = None
    concept: str | None = None
    redflag: bool = False

    def public(self) -> dict:
        d = asdict(self)
        for k in ("phase", "order", "redflag"):
            d.pop(k, None)
        return d


def opt(value: str, label: str, **extra) -> dict:
    return {"value": value, "label": label, **extra}


# ---------------------------------------------------------------------------
# Static option sets
# ---------------------------------------------------------------------------
DURATION = [opt("3", "أقل من أسبوع"), opt("14", "من أسبوع إلى 3 أسابيع"), opt("45", "من 3 أسابيع إلى 3 أشهر"),
            opt("135", "من 3 إلى 6 أشهر"), opt("270", "أكثر من 6 أشهر")]
SEVERITY = [opt("0", "لا يؤثر على نشاطي"), opt("1", "تأثير بسيط"), opt("2", "تأثير متوسط — يعطلني أحيانًا"),
            opt("3", "تأثير شديد — يمنعني من أنشطتي اليومية")]
FREQUENCY = [opt("once", "حدث مرة واحدة"), opt("sometimes", "يتكرر أحيانًا (أقل من مرة أسبوعيًا)"),
             opt("weekly", "عدة مرات أسبوعيًا"), opt("daily", "يوميًا أو معظم الأيام")]
TREND = [opt("worse", "يزداد سوءًا"), opt("same", "ثابت كما هو"), opt("better", "يتحسن"), opt("fluctuating", "يأتي ويذهب")]
CAUSE = [opt("no", "لا، لا أعرف سببًا له"), opt("yes", "نعم، له سبب معروف (مثل نزلة برد، إصابة، دواء جديد، الدورة الشهرية، تشخيص سابق)"),
         opt("unsure", "لست متأكدًا")]
YESNO = [opt("yes", "نعم"), opt("no", "لا")]
YESNO_UNSURE = YESNO + [opt("unsure", "لا أعرف")]

ANATOMY = [opt("uterus", "الرحم"), opt("cervix", "عنق الرحم"), opt("ovaries", "المبايض"),
           opt("prostate", "البروستاتا"), opt("testes", "الخصيتان")]

MEDICAL_HISTORY = [
    opt("hcv", "التهاب الكبد الفيروسي سي (حالي أو سابق)", rf=1), opt("hbv", "التهاب الكبد الفيروسي بي", rf=13),
    opt("cirrhosis", "تليف الكبد", rf=5), opt("diabetes", "السكري", rf=17), opt("fatty_liver", "السمنة أو الكبد الدهني", rf=14),
    opt("hypertension", "ارتفاع ضغط الدم", rf=15), opt("ibd", "التهاب الأمعاء المزمن أو القولون التقرحي", rf=22),
    opt("immuno", "ضعف المناعة أو فيروس نقص المناعة", rf=21), opt("radiation", "علاج إشعاعي أو كيميائي سابق", rf=24),
    opt("hpv", "عدوى فيروس الورم الحليمي HPV", rf=25), opt("hpylori", "جرثومة المعدة", rf=26),
    opt("brca", "طفرة وراثية معروفة (مثل BRCA أو متلازمة لينش)", rf=20), opt("reflux", "ارتجاع مريئي مزمن (حموضة لسنوات)"),
    opt("endometriosis", "بطانة الرحم المهاجرة"), opt(NONE, "لا شيء مما سبق"),
]


# ---------------------------------------------------------------------------
# Symptom-specific modules. Keys/values must match attr names in rules.yaml.
# redflag=True questions are asked first, right after the symptom is reported.
# ---------------------------------------------------------------------------
def module_questions(code: str, module: str, name: str, kb: KB) -> list[Question]:
    q = lambda key, kind, text, options=(), **kw: Question(  # noqa: E731
        id=f"sx:{code}:m:{key}", kind=kind, text=text, options=list(options), concept=code, **kw)
    if module == "hemoptysis_amount":
        return [q("amount", "single", "ما كمية الدم التي تظهر مع الكحة؟",
                  [opt("spots", "نقاط أو خيوط دم صغيرة في البلغم"), opt("more", "أكثر من ذلك (ملعقة صغيرة أو أكثر / دم صريح)")], redflag=True),
                q("with", "multi", "هل يصاحب ذلك أي مما يلي؟",
                  [opt("breathing", "صعوبة في التنفس"), opt("heartbeat", "سرعة شديدة في ضربات القلب"),
                   opt("chest_pain", "ألم في الصدر أو أعلى الظهر"), opt(NONE, "لا شيء من ذلك")], redflag=True)]
    if module == "hematemesis_features":
        return [q("with", "multi", "هل يصاحب القيء الدموي أي مما يلي؟",
                  [opt("faint", "دوخة أو إحساس بالإغماء"), opt("confused", "تشوش أو ارتباك"), opt("fast_breathing", "تنفس سريع"),
                   opt("clammy", "جلد بارد ومتعرق وشاحب"), opt("abdominal_pain", "ألم في البطن"), opt("black_stool", "براز أسود"),
                   opt("unwell", "إحساس عام بالإعياء الشديد"), opt(NONE, "لا شيء من ذلك، وتوقف القيء")], redflag=True)]
    if module == "rectal_bleeding_features":
        return [q("pattern", "multi", "كيف يبدو النزيف؟",
                  [opt("nonstop", "نزيف مستمر لا يتوقف"), opt("clots", "كمية كبيرة أو جلطات دم كبيرة"),
                   opt("dark", "براز أسود أو أحمر داكن"), opt("bloody_diarrhea", "إسهال مصحوب بدم"),
                   opt("on_paper", "دم أحمر فاتح على ورق الحمام أو على سطح البراز"), opt("mixed", "دم مختلط بالبراز")], redflag=True)]
    if module == "chest_pain_features":
        return [q("features", "multi", "صف ألم الصدر:",
                  [opt("sudden_persistent", "بدأ فجأة ولا يزول (ضغط أو عصر أو حرقان)"),
                   opt("spreading", "ينتشر إلى الذراع أو الرقبة أو الفك أو الظهر"),
                   opt("with_sweating_or_breathless", "يصاحبه تعرق أو غثيان أو دوخة أو ضيق تنفس"),
                   opt("comes_goes", "يأتي ويذهب ويزول سريعًا"), opt(NONE, "لا شيء من ذلك")], redflag=True)]
    if module == "dyspnea_severity":
        return [q("severity", "multi", "متى وكيف يظهر ضيق التنفس؟",
                  [opt("cant_speak", "ألهث ولا أستطيع إكمال الكلام"), opt("blue_lips", "زرقة أو شحوب في الشفاه أو الجلد"),
                   opt("chest_tight", "ثقل أو ضيق شديد في الصدر"), opt("confused", "تشوش مفاجئ"),
                   opt("exertion", "مع المجهود فقط (صعود السلم، المشي السريع)"), opt("lying_down", "عند الاستلقاء")], redflag=True)]
    if module == "hematuria_features":
        return [q("visible", "single", "هل الدم في البول مرئي بالعين (بول أحمر أو وردي أو بلون الكولا)؟",
                  [opt("yes", "نعم، مرئي"), opt("no", "لا، ظهر في تحليل فقط")]),
                q("features", "multi", "هل يصاحبه أي مما يلي؟",
                  [opt("cannot_pass", "لا أستطيع التبول نهائيًا"), opt("burning_fever", "حرقان مع حرارة (أعراض التهاب)"),
                   opt("clots", "جلطات دم في البول"), opt(NONE, "لا شيء من ذلك")], redflag=True)]
    if module == "jaundice_features":
        return [q("with", "multi", "هل يصاحب الاصفرار أي مما يلي؟",
                  [opt("dark_urine", "بول داكن جدًا"), opt("pale_stool", "براز فاتح أو رمادي"), opt("itching", "حكة في الجلد"),
                   opt("fever", "حرارة"), opt(NONE, "لا شيء من ذلك")])]
    if module == "neuro_features":
        return [q("onset", "single", "كيف بدأت هذه الأعراض؟",
                  [opt("sudden", "فجأة (خلال دقائق أو ساعات) أو حدثت خلال آخر 24 ساعة"),
                   opt("gradual", "تدريجيًا على مدى أيام أو أسابيع")], redflag=True)]
    if module == "abdominal_location":
        return [q("location", "single", f"أين يتركز ({name}) في البطن؟",
                  [opt("upper", "أعلى البطن (فم المعدة)"), opt("right_upper", "أعلى البطن من الجهة اليمنى تحت الضلوع"),
                   opt("lower", "أسفل البطن"), opt("side", "أحد الجانبين"), opt("all", "منتشر في البطن كلها")])]
    if module == "nipple_side":
        return [q("side", "single", "هل التغير في حلمة واحدة أم في الاثنتين؟", [opt("one", "حلمة واحدة"), opt("both", "الاثنتان")])]
    if module == "weight_amount":
        return [q("kg_lost", "number", "كم كيلوجرامًا تقريبًا فقدت من وزنك؟", help="تقدير تقريبي يكفي", min=0, max=80),
                q("current_kg", "number", "كم وزنك الحالي تقريبًا (كجم)؟", min=25, max=300)]
    if module == "lump":
        qs = []
        if code == "lymph_nodes":
            qs.append(q("location", "multi", "أين تشعر بالتورم؟",
                        [opt("neck", "الرقبة"), opt("axilla", "الإبط"), opt("groin", "أعلى الفخذ"), opt("several", "في أكثر من مكان")]))
        qs += [q("size_change", "single", "هل يتغير حجمها؟",
                 [opt("growing", "تكبر"), opt("same", "ثابتة"), opt("shrinking", "تصغر"), opt("unknown", "لا أعرف")]),
               q("painful", "single", "هل هي مؤلمة عند اللمس؟", YESNO),
               q("hardness", "single", "كيف تبدو عند اللمس؟",
                 [opt("hard_fixed", "صلبة وثابتة في مكانها"), opt("soft_mobile", "لينة وتتحرك تحت الجلد"), opt("unknown", "لا أستطيع التحديد")]),
               q("area_changes", "single", "هل توجد تغيرات أخرى في نفس المنطقة (احمرار، تغير الجلد، جرح)؟", YESNO)]
        return qs
    if module == "skin_checklist":
        return [q("features", "multi", "أي من هذه الصفات تنطبق على الشامة أو البقعة؟",
                  [opt("size_change", "تغير حجمها مؤخرًا"), opt("irregular_shape", "شكلها أو حوافها غير منتظمة"),
                   opt("irregular_colour", "بها أكثر من لون أو لونها غير منتظم"), opt("diameter7", "قطرها 7 مم أو أكثر (أكبر من ممحاة القلم)"),
                   opt("inflammation", "ملتهبة أو محمرة"), opt("oozing", "تفرز سائلًا أو تنزف"), opt("sensation", "تغير الإحساس بها (حكة أو وخز)"),
                   opt("pearly", "حبة لامعة لؤلؤية أو شمعية"), opt("nodule_growing", "حبة بارزة صلبة تكبر بسرعة"),
                   opt("nonhealing", "جرح أو قرحة لا تلتئم منذ أكثر من 4 أسابيع"), opt(NONE, "لا شيء مما سبق")])]
    return []


def standard_questions(code: str, name: str, full: bool, episodic: bool) -> list[Question]:
    q = lambda key, kind, text, options, **kw: Question(  # noqa: E731
        id=f"sx:{code}:{key}", kind=kind, text=text, options=list(options), concept=code, **kw)
    qs = [q("duration", "single", f"منذ متى تعاني من: {name}؟", DURATION)]
    if full:
        qs.append(q("severity", "single", f"ما مدى تأثير ({name}) على نشاطك وحيويتك اليومية؟", SEVERITY))
    if episodic and full:
        qs.append(q("frequency", "single", f"كم مرة يتكرر ({name})؟", FREQUENCY))
    qs.append(q("trend", "single", f"هل ({name}) يزداد أم يقل؟", TREND))
    qs.append(q("cause", "single", f"هل يوجد سبب معروف لـ ({name})؟", CAUSE))
    if full:
        qs.append(q("prior", "single", f"هل عانيت من ({name}) من قبل وتم تشخيص سببه؟",
                    [opt("no", "لا، هذه أول مرة"), opt("yes_diagnosed", "نعم، وشُخّص سببه سابقًا"),
                     opt("yes_undiagnosed", "نعم، لكن لم يُعرف سببه")]))
    return qs


# ---------------------------------------------------------------------------
# Derived state
# ---------------------------------------------------------------------------
@dataclass
class Derived:
    reported: dict[str, str]                       # concept -> how it was reported (complaint|probe|constitutional|module)
    concepts: dict[str, dict]
    facts: set[str]
    candidates: list[tuple[int, float]]            # cancer_id, score (question routing only — never shown)
    free_text: str | None


CONSTITUTIONAL = ["weight_loss", "night_sweats", "fever", "fatigue", "appetite_loss"]
JAUNDICE_LINKS = {"dark_urine": "dark_urine_pale_stool", "pale_stool": "dark_urine_pale_stool", "itching": "itching"}


_AR_MAP = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ة": "ه", "ى": "ي", "ـ": ""})


def norm_ar(text: str) -> str:
    """Light Arabic normalisation: strip diacritics/tatweel, unify alef/ya/ta-marbuta, lowercase Latin."""
    text = "".join(ch for ch in text if not ("\u064b" <= ch <= "\u0652"))
    return " ".join(text.translate(_AR_MAP).lower().split())


def match_free_text(text: str, kb: KB) -> list[str]:
    """Map free text to known concepts through their synonyms. Unmatched text goes to the AI agent."""
    t = norm_ar(text)
    if not t:
        return []
    hits = []
    for code, c in kb.concepts.items():
        for syn in (c["synonyms"] or []) + [c["name_ar"]]:
            s = norm_ar(syn)
            if len(s) >= 3 and s in t:
                hits.append(code)
                break
    return hits


def _anatomy_ok(c: dict, anatomy: dict) -> bool:
    req = c.get("anatomy_required")
    return not req or bool(anatomy.get(req))


def derive(state: dict, kb: KB) -> Derived:
    a = state.get("answers", {})
    anatomy = state["profile"]["anatomy"]
    reported: dict[str, str] = {}

    def add(code: str, how: str):
        if code in kb.concepts and code not in reported and _anatomy_ok(kb.concepts[code], anatomy):
            reported[code] = how

    for code in a.get("complaints", []) or []:
        add(code, "complaint")
    for code in match_free_text(a.get("other_symptoms") or "", kb):
        add(code, "complaint")
    if a.get("breast_check") == "yes":
        for code in a.get("breast_which", []) or []:
            add(code, "complaint")
    for code in a.get("constitutional", []) or []:
        add(code, "constitutional")
    for k, v in a.items():
        if k.startswith("probe:"):
            for code in v or []:
                add(code, "probe")
    # symptoms revealed inside modules
    for v in (a.get("sx:jaundice:m:with") or []):
        if v in JAUNDICE_LINKS:
            add(JAUNDICE_LINKS[v], "module")
    if "black_stool" in (a.get("sx:hematemesis:m:with") or []):
        add("black_stool", "module")
    if "fever" in (a.get("sx:jaundice:m:with") or []):
        add("fever", "module")

    concepts: dict[str, dict] = {}
    for code in reported:
        p = f"sx:{code}:"
        attrs = {k[len(p) + 2:]: v for k, v in a.items() if k.startswith(p + "m:")}
        dur = a.get(p + "duration")
        cause = a.get(p + "cause")
        c = {"duration_days": int(dur) if dur else None, "severity": int(a[p + "severity"]) if a.get(p + "severity") else None,
             "frequency": a.get(p + "frequency"), "trend": a.get(p + "trend"), "cause": cause,
             "unexplained": cause != "yes", "prior": a.get(p + "prior"), "attrs": attrs, "how": reported[code]}
        if code == "weight_loss":
            try:
                lost, cur = float(attrs.get("kg_lost")), float(attrs.get("current_kg"))
                attrs["pct_gt5"] = "yes" if lost / (lost + cur) > 0.05 and (c["duration_days"] or 0) <= 270 else "no"
            except (TypeError, ValueError, ZeroDivisionError):
                pass
        if code == "skin_lesion":
            feats = set(attrs.get("features") or [])
            score = 2 * len(feats & {"size_change", "irregular_shape", "irregular_colour"}) + \
                len(feats & {"diameter7", "inflammation", "oozing", "sensation"})
            attrs["seven_point_score"] = score
            attrs["seven_point_score_gte3"] = "yes" if score >= 3 else "no"
        if code == "testicular_lump" and "painful" in attrs:
            pass
        concepts[code] = c

    facts: set[str] = set()
    smoking = a.get("smoking")
    if smoking in ("former", "current"):
        facts.add("ever_smoked")
    if smoking == "current":
        facts.add("current_smoker")
    if a.get("menopause") == "yes":
        facts.add("postmenopausal")
    if a.get("iron_deficiency") == "yes":
        facts.add("iron_deficiency_known")
    if a.get("recurrent_uti") == "yes":
        facts.add("recurrent_uti")
    if a.get("occupational") == "yes":
        facts.add("asbestos")
    for h in a.get("medical_history", []) or []:
        if h != NONE:
            facts.add(f"history:{h}")

    # candidate cancers for routing questions (uses all non-rejected evidence; nothing here is shown)
    scores: dict[int, float] = {}
    for code in concepts:
        w = 2.0 if kb.concepts[code]["specificity"] == "specific" else 1.0
        for cid in kb.concept_cancers(code):
            if _cancer_anatomy_ok(kb.cancers[cid], anatomy):
                scores[cid] = scores.get(cid, 0) + w
    candidates = sorted(scores.items(), key=lambda kv: -kv[1])
    return Derived(reported=reported, concepts=concepts, facts=facts, candidates=candidates,
                   free_text=(a.get("other_symptoms") or "").strip() or None)


def _cancer_anatomy_ok(cancer: dict, anatomy: dict) -> bool:
    req = cancer.get("anatomy_required") or []
    return all(anatomy.get(r) for r in req)


def to_facts(state: dict, d: Derived) -> Facts:
    p = state["profile"]
    return Facts(age=p["age"], anatomy=p["anatomy"], concepts=d.concepts, facts=d.facts)


# ---------------------------------------------------------------------------
# The graph: every applicable, unanswered node
# ---------------------------------------------------------------------------
def applicable_questions(state: dict, kb: KB, d: Derived | None = None) -> list[Question]:
    a = state.get("answers", {})
    p = state["profile"]
    anatomy = p["anatomy"]
    d = d or derive(state, kb)
    qs: list[Question] = []

    # phase 0 — anatomy (pre-filled from sex, editable: hysterectomy, etc.)
    qs.append(Question(
        id="anatomy", kind="multi", phase=0,
        text="لتخصيص الأسئلة: أي من هذه الأعضاء موجود لديك حاليًا؟",
        help="اخترنا مبدئيًا حسب الجنس الذي أدخلته؛ عدّل الاختيار إذا أُزيل أي عضو جراحيًا أو إذا كان وضعك مختلفًا. "
             "نسأل عن التشريح وليس عن الهوية، حتى لا نستبعد أمراضًا قد تصيبك.",
        options=ANATOMY + [opt(NONE, "لا شيء مما سبق")]))

    # phase 1 — breast check for everyone (men can get breast cancer too)
    qs.append(Question(id="breast_check", kind="single", phase=1,
                       text="هل لاحظت مؤخرًا أي كتلة أو تغير في الثدي أو الحلمة أو تحت الإبط؟",
                       help="نسأل الجميع رجالًا ونساءً، فسرطان الثدي قد يصيب الرجال أيضًا وإن كان نادرًا.",
                       options=YESNO))
    if a.get("breast_check") == "yes":
        qs.append(Question(id="breast_which", kind="multi", phase=1, order=1, text="ما الذي لاحظته؟",
                           options=[opt(c, kb.concepts[c]["name_ar"]) for c in
                                    ("breast_lump", "breast_change", "nipple_change", "axillary_lump") if c in kb.concepts]))

    # phase 2 — chief complaints, grouped by body area, filtered by anatomy
    groups: dict[str, list[dict]] = {}
    for code, c in kb.concepts.items():
        if c["group_code"] == "breast" or not _anatomy_ok(c, anatomy):
            continue
        groups.setdefault(c["group_code"], []).append(opt(code, c["name_ar"], group=c["group_code"],
                                                          group_label=kb.groups.get(c["group_code"])))
    complaint_opts = [o for g in kb.groups for o in groups.get(g, [])]
    complaint_opts.append(opt(NONE, "لا أعاني من أعراض حاليًا — أريد تقييمًا وقائيًا", group="none", group_label="بدون أعراض"))
    qs.append(Question(id="complaints", kind="multi", phase=2, text="ما الأعراض التي تعاني منها حاليًا؟",
                       help="اختر كل ما ينطبق عليك. الأعراض مقسمة حسب منطقة الجسم.", options=complaint_opts))
    qs.append(Question(id="other_symptoms", kind="text", phase=2, order=1, optional=True,
                       text="هل هناك أعراض أخرى لم تجدها في القائمة؟ اكتبها بكلماتك (اختياري)",
                       help="إذا لم نجد هذا العرض في قاعدة بياناتنا سيبحث المساعد الذكي عن أسبابه المحتملة في مصادر طبية موثوقة."))

    # phase 3 — per-symptom branches, in the order the symptoms were reported
    for idx, (code, how) in enumerate(d.reported.items()):
        c = kb.concepts[code]
        full = how == "complaint"
        base = 3 + idx / 100
        mods = []
        for m in c["modules"]:
            mods += module_questions(code, m, c["name_ar"], kb)
        rf = [m for m in mods if m.redflag]
        rest = [m for m in mods if not m.redflag]
        # modules needed by guideline rules are always asked, others only for full detail
        if not full:
            rest = [m for m in rest if m.id.endswith((":location", ":visible", ":kg_lost", ":current_kg", ":size_change",
                                                     ":painful", ":side", ":features", ":with"))]
        seq = rf + standard_questions(code, c["name_ar"], full, c["episodic"]) + rest
        for i, q in enumerate(seq):
            q.phase, q.order = 3, base + i / 1000
            qs.append(q)

    # phase 4 — constitutional screen (for everyone)
    qs.append(Question(id="constitutional", kind="multi", phase=4,
                       text="خلال الأشهر الماضية، هل لاحظت أيًا مما يلي؟",
                       options=[opt(c, kb.concepts[c]["name_ar"]) for c in CONSTITUTIONAL if c not in d.reported or
                                d.reported.get(c) == "constitutional"] + [opt(NONE, "لا شيء مما سبق")]))

    # phase 5 — related-symptom probes driven by the evidence graph
    asked_probe_concepts = set(d.reported)
    for rank, (cid, score) in enumerate(d.candidates[:MAX_PROBE_CANCERS]):
        related = []
        for code, c in kb.concepts.items():
            if code in asked_probe_concepts or not _anatomy_ok(c, anatomy):
                continue
            if cid in kb.concept_cancers(code):
                n = kb.case_counts.get((cid, code), {}).get("n", 0)
                related.append((0 if c["specificity"] == "specific" else 1, -n, code))
        related.sort()
        options = [opt(code, kb.concepts[code]["name_ar"]) for _, _, code in related[:MAX_PROBE_OPTIONS]]
        if not options:
            continue
        asked_probe_concepts |= {o["value"] for o in options}
        qs.append(Question(id=f"probe:{kb.cancers[cid]['slug']}", kind="multi", phase=5, order=rank,
                           text="لفهم أعراضك بشكل أدق: هل تعاني أيضًا من أي مما يلي؟",
                           help="هذه الأعراض ترتبط أحيانًا بالأعراض التي ذكرتها في المصادر الطبية.",
                           options=options + [opt(NONE, "لا شيء مما سبق")]))

    # phase 6 — habits & risk factors
    qs.append(Question(id="smoking", kind="single", phase=6, text="هل تدخن (سجائر أو شيشة أو أي تبغ)؟",
                       options=[opt("never", "لم أدخن أبدًا"), opt("former", "كنت أدخن وأقلعت"), opt("current", "أدخن حاليًا")]))
    qs.append(Question(id="alcohol", kind="single", phase=6, order=1, text="هل تتناول الكحول؟",
                       options=[opt("never", "لا"), opt("occasional", "أحيانًا"), opt("regular", "بانتظام")]))
    female_organs = anatomy.get("uterus") or anatomy.get("ovaries")
    if female_organs and p["age"] >= 40:
        qs.append(Question(id="menopause", kind="single", phase=6, order=2,
                           text="هل انقطعت الدورة الشهرية لديك منذ 12 شهرًا أو أكثر؟", options=YESNO_UNSURE))
    if "pallor_anemia" in d.reported:
        qs.append(Question(id="iron_deficiency", kind="single", phase=6, order=3,
                           text="هل أخبرك طبيب أن الأنيميا لديك سببها نقص الحديد؟", options=YESNO_UNSURE))
    if ({"urinary_symptoms", "hematuria"} & set(d.reported)) and p["age"] >= 50:
        qs.append(Question(id="recurrent_uti", kind="single", phase=6, order=4,
                           text="هل تتكرر لديك التهابات المسالك البولية (أكثر من مرتين في السنة)؟", options=YESNO))
    if {"cough", "dyspnea", "chest_pain", "hemoptysis"} & set(d.reported):
        qs.append(Question(id="occupational", kind="single", phase=6, order=5,
                           text="هل تعرضت في عملك لفترات طويلة لأتربة أو أبخرة أو مواد مثل الأسبستوس؟", options=YESNO_UNSURE))
    if "skin_lesion" in d.reported:
        qs.append(Question(id="sun", kind="single", phase=6, order=6, text="هل تتعرض للشمس لفترات طويلة دون حماية، أو أُصبت بحروق شمس متكررة؟",
                           options=YESNO))
    # cancer-specific habits from the original source_habits table
    seen_texts: set[str] = set()
    generic = ("تدخين", "التبغ", "الكحول", "السمنة", "زيادة الوزن", "تاريخ عائلي", "التاريخ العائلي", "وزن الجسم")
    for rank, (cid, _) in enumerate(d.candidates[:2]):
        opts = []
        for h in kb.habits.get(cid, []):
            t = h["text_ar"] or h["text_en"]
            if not t or t in seen_texts or any(g in t for g in generic):
                continue
            seen_texts.add(t)
            opts.append(opt(str(h["id"]), t))
        if opts:
            qs.append(Question(id=f"risk:{kb.cancers[cid]['slug']}", kind="multi", phase=6, order=10 + rank,
                               text="هل ينطبق عليك أي مما يلي؟", options=opts[:7] + [opt(NONE, "لا شيء مما سبق")]))

    # phase 7 — medical & family history
    qs.append(Question(id="medical_history", kind="multi", phase=7, text="هل لديك أي من هذه الحالات الصحية (حاليًا أو سابقًا)؟",
                       options=[o for o in MEDICAL_HISTORY if not (o["value"] == "endometriosis" and not female_organs)]))
    qs.append(Question(id="previous_cancer", kind="single", phase=7, order=1, text="هل سبق تشخيصك بأي نوع من السرطان؟",
                       options=YESNO))
    fam = [opt(str(cid), c["name_ar"]) for cid, c in kb.cancers.items()]
    qs.append(Question(id="family_history", kind="multi", phase=7, order=2,
                       text="هل أُصيب أحد أقاربك من الدرجة الأولى (الأب، الأم، الإخوة، الأبناء) بأي من هذه الأنواع؟",
                       options=fam + [opt("unknown", "لا أعرف"), opt(NONE, "لا أحد")]))

    # phase 8 — prevention questions; only used to reach the minimum depth (they feed lifestyle advice)
    filler = [
        Question(id="activity", kind="single", phase=8, text="كم دقيقة تمارس نشاطًا بدنيًا معتدلًا (مثل المشي السريع) أسبوعيًا؟",
                 options=[opt("low", "أقل من 60 دقيقة"), opt("mid", "من 60 إلى 150 دقيقة"), opt("high", "أكثر من 150 دقيقة")]),
        Question(id="diet", kind="single", phase=8, order=1, text="كم مرة تتناول خضروات أو فاكهة طازجة؟",
                 options=[opt("rare", "نادرًا"), opt("some", "عدة مرات أسبوعيًا"), opt("daily", "يوميًا")]),
        Question(id="processed_meat", kind="single", phase=8, order=2, text="كم مرة تتناول لحومًا مصنعة (لانشون، سجق، بسطرمة)؟",
                 options=[opt("rare", "نادرًا"), opt("weekly", "أسبوعيًا"), opt("daily", "يوميًا تقريبًا")]),
        Question(id="screening_done", kind="multi", phase=8, order=3, text="هل أجريت أيًا من هذه الفحوصات المبكرة من قبل؟",
                 options=_screening_options(p) + [opt(NONE, "لم أجرِ أيًا منها")]),
        Question(id="vaccines", kind="multi", phase=8, order=4, text="هل حصلت على أي من هذه التطعيمات؟",
                 options=[opt("hbv", "تطعيم الالتهاب الكبدي بي"), opt("hpv", "تطعيم فيروس الورم الحليمي HPV"),
                          opt("unknown", "لا أعرف"), opt(NONE, "لا")]),
    ]
    answered_core = sum(1 for k in a if not k.startswith("_"))
    pending_core = [q for q in qs if q.id not in a]
    if answered_core + len(pending_core) < MIN_STEPS_NON_URGENT or any(q.id in a for q in filler):
        need = MIN_STEPS_NON_URGENT - answered_core - len(pending_core)
        added = 0
        for q in filler:
            if q.id in a or added < max(need, 0):
                qs.append(q)
                if q.id not in a:
                    added += 1
    return qs


def _screening_options(p: dict) -> list[dict]:
    an, age = p["anatomy"], p["age"]
    out = []
    if age >= 40:
        out.append(opt("mammogram", "ماموجرام (أشعة الثدي)"))
    if an.get("cervix") and age >= 25:
        out.append(opt("cervical", "مسحة عنق الرحم أو تحليل HPV"))
    if age >= 45:
        out.append(opt("colorectal", "تحليل دم خفي في البراز أو منظار قولون"))
    if an.get("prostate") and age >= 50:
        out.append(opt("psa", "تحليل PSA للبروستاتا"))
    if age >= 50:
        out.append(opt("ldct", "أشعة مقطعية منخفضة الجرعة على الصدر"))
    out.append(opt("hcv", "تحليل فيروس سي (مثل حملة 100 مليون صحة)"))
    return out


def next_question(state: dict, kb: KB) -> tuple[Question | None, int, int]:
    """Returns (next question or None, answered count, estimated remaining)."""
    a = state.get("answers", {})
    pending = [q for q in applicable_questions(state, kb) if q.id not in a]
    pending.sort(key=lambda q: (q.phase, q.order))
    answered = len(state.get("history", []))
    return (pending[0] if pending else None), answered, len(pending)


def find_question(state: dict, kb: KB, qid: str) -> Question | None:
    for q in applicable_questions(state, kb):
        if q.id == qid:
            return q
    return None


class AnswerError(ValueError):
    pass


def normalize_answer(q: Question, value: Any) -> Any:
    valid = {o["value"] for o in q.options}
    if q.kind == "single":
        if value not in valid:
            raise AnswerError("اختيار غير صالح")
        return value
    if q.kind == "multi":
        if not isinstance(value, list):
            raise AnswerError("يجب اختيار عنصر واحد على الأقل")
        vals = [v for v in dict.fromkeys(value)]
        if not vals and not q.optional:
            raise AnswerError("يجب اختيار عنصر واحد على الأقل (أو «لا شيء مما سبق»)")
        if any(v not in valid for v in vals):
            raise AnswerError("اختيار غير صالح")
        if NONE in vals and len(vals) > 1:
            raise AnswerError("لا يمكن الجمع بين «لا شيء» واختيارات أخرى")
        return [] if vals == [NONE] else vals
    if q.kind == "number":
        try:
            num = float(value)
        except (TypeError, ValueError):
            raise AnswerError("أدخل رقمًا صحيحًا")
        if (q.min is not None and num < q.min) or (q.max is not None and num > q.max):
            raise AnswerError(f"القيمة يجب أن تكون بين {q.min:g} و {q.max:g}")
        return num
    if q.kind == "text":
        text = (value or "").strip()
        if len(text) > 500:
            raise AnswerError("النص طويل جدًا (500 حرف كحد أقصى)")
        return text
    raise AnswerError("نوع سؤال غير معروف")


def prune(state: dict, kb: KB) -> None:
    """Drop answers to questions that are no longer reachable (after going back or changing an answer)."""
    for _ in range(5):                       # converge: removing an answer can close further branches
        valid_ids = {q.id for q in applicable_questions(state, kb)}
        stale = [k for k in state["answers"] if k not in valid_ids]
        if not stale:
            return
        for k in stale:
            state["answers"].pop(k, None)
        state["history"] = [h for h in state["history"] if h in state["answers"]]


def is_persistent(c: dict) -> bool:
    return (c.get("duration_days") or 0) >= PERSISTENT_DAYS
