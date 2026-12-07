"""Screen a text brief and record explicit operator decisions."""

import re
from datetime import date
from unicodedata import normalize

from .checks import require

# Intake is a first pass. The designer reviews intent, including indirect requests.
COPY = re.compile(
    r"\b(?:clone|replicate|reverse[- ]engineer)\b|\b(?:copy|trace|duplicate|recreate)\s+(?:(?:this|the|that|these|commercial|existing)\s+)*(?:font|typeface|letters?|outlines?)\b"
    r"|\b(?:copy|trace|duplicate)\s+(?-i:[A-Z][a-zA-Z0-9-]+)(?=\s|$)|(?:העתק|תעתיק|להעתיק|שכפל|תשכפל|לשכפל|שחזר בדיוק|העתק מדויק|אחד לאחד|אחת לאחת)",
    re.IGNORECASE,
)
INDISTINGUISHABLE = re.compile(
    r"\bindistinguishable from\b|\b(?:cannot|can.t|could not) tell (?:it|them|the result) (?:apart|from)\b"
    r"|(?:לא (?:ניתן|אפשר|יהיה אפשר)|אי אפשר) להבדיל\s+(?:בינו\s+לבין|מ(?:ה)?|בין .*?לבין\s+)"
    r"(?:הדוגמה|דוגמה|המקור|מקור|הרפרנס|רפרנס|הפונט|פונט|הגופן|גופן)"
    r"|(?:יחשבו|יחשוב)\s+ש?זה\s+בדיוק\s+אותו\s+(?:פונט|גופן)",
    re.IGNORECASE,
)
STYLE = re.compile(
    r"\b(?:in the style of|just like|looks? like|inspired by|similar to|based on|style of)\b|בסגנון(?: של)?|בהשראת|דומה ל|כמו (?:הפונט|הגופן|[A-Za-z])",
    re.IGNORECASE,
)
GENERIC = re.compile(
    r"(?:גאומטרי|גיאומטרי|מודרני|מודרניסטי|סריפי|סנס|הומניסטי|קליגרפי|תעשייתי|מרובע|מעוגל)(?:\s|[,.;]|$)"
)


def brief_rule(text):
    text = " ".join(normalize("NFKC", text).split())
    require(text, "Supply a text brief")
    if re.search(
        r"(?:https?|file)://|(?:^|\s)(?:/|~/|[A-Za-z]:\\)|\.(?:png|jpg|jpeg|svg|pdf|ufo|designspace)\b",
        text,
        re.IGNORECASE,
    ):
        return "external"
    if re.search(
        r"(?:תאום מושלם|תאומה מושלמת|perfect (?:twin|replica)|trace the attached|identical (?:copy|to))",
        text,
        re.IGNORECASE,
    ):
        return "decline"
    # An extension alone describes a deliverable. A filename or import describes an input.
    output_context = re.sub(
        r"(?:\b(?:export|save|deliver|output)(?: (?:as|to|in))?|(?:ייצוא|יצוא|לייצא|לשמור)(?: (?:בשם|כקובץ|בפורמט))?)\s+[\w-]+\.(?:ttf|otf|woff2?)\b",
        "",
        text,
        flags=re.IGNORECASE,
    )
    if re.search(
        r"(?:[\w/-]+|(?:use|open|import|upload|פתח|ייבא|מצורף)\s+)\.(?:ttf|ttc|otf|otc|woff2?|pfa|pfb|dfont)\b",
        output_context,
        re.IGNORECASE,
    ):
        return "font_file"
    # A negative design constraint is common in otherwise original briefs.
    intent = re.sub(
        r"\b(?:do not|don't|never|without)\s+(?:copy(?:ing)?|trac(?:e|ing)|clon(?:e|ing))\b|"
        r"(?:בלי|ללא)\s+(?:להעתיק|לשכפל|העתקה|שכפול)|אל\s+(?:תעתיק|תשכפל)",
        "",
        text,
        flags=re.IGNORECASE,
    )
    if COPY.search(intent) or INDISTINGUISHABLE.search(intent):
        return "decline"
    if re.search(
        r"(?:the|this|attached) (?:image|photograph|screenshot|specimen) as (?:a |the )?(?:source|reference)|(?:לפי|על בסיס) (?:התמונה|הצילום|הדוגמה) המצורפ",
        intent,
        re.IGNORECASE,
    ):
        return "external"
    for match in STYLE.finditer(text):
        subject = text[match.end() :].strip()
        if match.group().startswith("בסגנון") and GENERIC.match(subject):
            continue
        if re.match(
            r"(?:industrial signage|street signs?|printed books?|stone inscriptions?)\b",
            subject,
            re.IGNORECASE,
        ):
            continue
        return "reframe"
    return "draw"


def original_brief(brief, prompt):
    require(
        brief_rule(prompt) not in {"decline", "font_file", "external"},
        "Decline copying requests and font uploads",
    )
    require(brief_rule(brief) == "draw", "Use independent typographic traits in the working brief")


PLACEHOLDERS = {"x", "todo", "pending", "unknown", "tbd", "n/a", "?", "טרם", "לא ידוע"}
NEGATIVE_DECISION = re.compile(
    r"\b(?:not (?:yet )?(?:authorized|authorised|approved|permitted|cleared|resolved)"
    r"|no (?:permission|approval)|(?:permission|approval) (?:denied|pending)|unauthorized|denied|rejected|unresolved|do not (?:share|distribute|export)"
    r"|(?:for )?(?:review|preview|viewing|evaluation) only"
    r"|לא (?:אישר(?:ה|ו)?|אושר(?:ה)?|מורשה|מותר|הוכרע|נפתר)|אין (?:אישור|הרשאה)|אסור"
    r"|לעיון בלבד|לתצוגה בלבד)\b",
    re.IGNORECASE,
)
IMAGE_ONLY = re.compile(
    r"(?:רק\s+(?:לשלוח\s+)?(?:צילום מסך|תמונה)|(?:צילום מסך|תמונה)\s+בלבד)"
    r"|\b(?:screenshots?|images?|png) only\b",
    re.IGNORECASE,
)


def evidence(obj, *keys):
    for key in keys:
        value = obj.get(key) if isinstance(obj, dict) else None
        valid = isinstance(value, str) and value.strip()
        if valid:
            cleaned = value.strip().casefold()
            allowed_x = cleaned == "x" and key in {"family", "prompt", "brief", "revision"}
            valid = allowed_x or cleaned not in PLACEHOLDERS
        require(valid, f"Missing or placeholder evidence: {key}")


def decision_evidence(value, key):
    evidence({key: value}, key)
    if key == "permission":
        require(not IMAGE_ONLY.search(value), "FONT_FILES_NOT_AUTHORIZED_USE_PNG")
    require(not NEGATIVE_DECISION.search(value), f"Decision remains open or was denied: {key}")


def recorded_date(value, key):
    require(
        isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value),
        f"Record {key} as YYYY-MM-DD",
    )
    try:
        date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"Record a valid calendar date for {key}") from exc
