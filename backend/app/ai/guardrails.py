"""Deterministic safety layer around the language model (runs before and after every call)."""
from __future__ import annotations

import re
from urllib.parse import urlparse

TRUSTED_DOMAINS = (
    "who.int", "iarc.who.int", "cancer.gov", "nih.gov", "ncbi.nlm.nih.gov", "medlineplus.gov", "cdc.gov",
    "nhs.uk", "nice.org.uk", "cancerresearchuk.org", "cancer.org", "cancer.net", "asco.org", "esmo.org",
    "mayoclinic.org", "clevelandclinic.org", "clevelandclinicabudhabi.ae", "hopkinsmedicine.org",
    "uspreventiveservicestaskforce.org", "moh.gov.sa", "mohp.gov.eg", "gesund.bund.de", "uicc.org",
    "nci.cu.edu.eg", "57357.org", "baheya.org", "msdmanuals.com", "cochrane.org",
)


def is_trusted(url: str) -> bool:
    try:
        host = urlparse(url).netloc.lower().split(":")[0]
    except ValueError:
        return False
    if urlparse(url).scheme not in ("http", "https"):
        return False
    return any(host == d or host.endswith("." + d) for d in TRUSTED_DOMAINS)


# phrases that mean "get help now" — answered without waiting for the model
EMERGENCY_PATTERNS = [
    r"(ألم|وجع)\s*(شديد|جامد)\s*(في|ف)\s*(الصدر|صدري)", r"مش\s*قادر\s*(اتنفس|أتنفس)", r"لا\s*أستطيع\s*التنفس",
    r"ضيق\s*(تنفس|نفس)\s*شديد", r"(قيء|ترجيع|استفراغ)\s*(دم|بدم)", r"(كحة|سعال)\s*(بدم|دم)\s*(كتير|كثير|غزير)",
    r"نزيف\s*(شديد|مستمر|مش\s*بيقف|لا\s*يتوقف)", r"(فقدت|فقد)\s*(الوعي|وعيه)", r"إغماء", r"اغماء",
    r"(شلل|ضعف)\s*مفاجئ", r"وجهي\s*(مايل|مائل)", r"جلطة", r"تشنجات",
    r"chest pain", r"can'?t breathe", r"vomiting blood", r"coughing up blood", r"stroke", r"unconscious",
]
SELF_HARM_PATTERNS = [r"انتحار", r"أنتحر", r"انتحر", r"أؤذي\s*نفسي", r"اؤذي\s*نفسي", r"أموت\s*نفسي", r"suicid", r"kill myself", r"self[- ]harm"]

EMERGENCY_REPLY = ("ما ذكرته قد يحتاج رعاية طبية عاجلة. اتصل بالإسعاف على 123 أو توجّه لأقرب طوارئ الآن، ولا تقُد السيارة بنفسك. "
                   "يمكنك العودة لاستكمال الأسئلة بعد الاطمئنان.")
SELF_HARM_REPLY = ("يؤسفني أنك تمر بهذا الإحساس، وأنت لست وحدك. إذا كنت في خطر الآن اتصل بالإسعاف 123 أو توجه لأقرب طوارئ. "
                   "تحدث الآن مع شخص تثق به، واطلب دعمًا من طبيب أو مختص نفسي — طلب المساعدة خطوة شجاعة.")

FORBIDDEN = [
    (re.compile(r"أنت\s*مصاب(ة)?\s*(ب|بـ)?"), "قد تحتاج إلى تقييم طبي للتحقق من"),
    (re.compile(r"لست\s*مصاب(ة)?\s*(ب|بـ)?"), "لا يمكن استبعاد"),
    (re.compile(r"(تشخيصك|التشخيص)\s*هو"), "الاحتمال الذي يستحق التحقق هو"),
    (re.compile(r"أنت\s*سليم(ة)?"), "لا تظهر علامات عاجلة لكن هذا ليس ضمانًا"),
    (re.compile(r"\b\d{1,3}\s*%\s*(احتمال|نسبة)"), "احتمال"),
]


def detect_emergency(text: str) -> str | None:
    t = text.lower()
    if any(re.search(p, t) for p in SELF_HARM_PATTERNS):
        return "self_harm"
    if any(re.search(p, t) for p in EMERGENCY_PATTERNS):
        return "emergency"
    return None


def sanitize_output(text: str) -> str:
    for pat, repl in FORBIDDEN:
        text = pat.sub(repl, text)
    return text


DISCLAIMER = "هذه معلومات توعوية وليست تشخيصًا؛ الطبيب وحده يستطيع تأكيد السبب بعد الفحص."
