"""Validate provider mentions against the original note before code lookup."""

import re
from bisect import bisect_right
from dataclasses import dataclass
from .schemas import Extraction, Finding
from .config import settings

LABELS = {
    "diagnoses": "ICD-10-CM",
    "symptoms": "ICD-10-CM",
    "procedures": "ICD-10-PCS",
    "medications": "RxNorm",
}
IDENTIFIERS = re.compile(
    r"(?im)^[ \t]*(?:patient(?: name| id)?|name|dob|date of birth|mrn|medical record number|address|phone|email|ssn)\s*[:#][^\n]*"
    r"|(?<![\w.+-])[\w.+-]{1,128}@[\w.-]+\.\w+|\b\d{3}[- .]\d{3}[- .]\d{4}\b|\b\d{3}-\d{2}-\d{4}\b"
)


def mask(text):
    return IDENTIFIERS.sub(lambda m: "█" * len(m[0]), text)


RULES = [
    (
        "family_history",
        r"family history|fhx|mother|father|sibling|brother|sister|maternal|paternal",
    ),
    (
        "uncertain_findings",
        r"cannot (?:exclude|rule out)|not ruled out|not excluded|possible|possibly|potential|may have|could be|suggestive of|cannot be excluded|questionable|query|suspect(?:ed)?|likely|probable|concern for|rule out|r/o|differential|unclear|pending",
    ),
    (
        "negated_findings",
        r"no|not|denies|denied|denying|without|negative for|absent|ruled out|excluded|never",
    ),
    (
        "historical_findings",
        r"history of|hx of|hx|previous history|h/o|past medical history|previous(?:ly)?|prior|resolved|discontinued|stopped|pmh",
    ),
    (
        "planned_findings",
        r"plan(?:ned)?|scheduled|consider|recommended|will|proposed|if",
    ),
]
CUES = [(key, re.compile(r"\b(?:" + pattern + r")\b", re.I)) for key, pattern in RULES]
HEADING = re.compile(
    r"(?im)^[ \t]*(family history|fhx|past medical history|pmh|surgical history|past surgical history|plan|allergies|diagnoses|assessment|impression|current medications|medications|procedures|symptoms|hospital course|discharge diagnoses|discharge medications|present illness)[ \t]*(?::|$)"
)
SECTIONS = {
    "family history": "family_history",
    "fhx": "family_history",
    "past medical history": "historical_findings",
    "pmh": "historical_findings",
    "past surgical history": "historical_findings",
    "surgical history": "historical_findings",
    "plan": "planned_findings",
    "allergies": "uncertain_findings",
}


class Context:
    """Index section and clause boundaries once for all candidate mentions."""

    def __init__(self, text):
        self.text = text
        self.headings = [
            (match.end(), SECTIONS.get(match[1].lower()))
            for match in HEADING.finditer(text)
        ]
        self.breaks = [
            m.end() for m in re.finditer(r"[.!?;]|\n|\b(?:but|however)\b", text, re.I)
        ]

    def reason(self, start, end):
        section = bisect_right(self.headings, start, key=lambda pair: pair[0])
        if section and (reason := self.headings[section - 1][1]):
            return reason
        left = bisect_right(self.breaks, start)
        right = bisect_right(self.breaks, end - 1)
        begin = self.breaks[left - 1] if left else 0
        stop = self.breaks[right] if right < len(self.breaks) else len(self.text)
        context = self.text[begin:stop]
        if begin and self.text[begin - 1] == "\n":
            previous = self.text[max(0, begin - 120) : begin].strip()
            if re.search(
                r"(?i)\b(?:no|no evidence of|denies|without|negative for|possible|history of|rule out)[: ]*$",
                previous,
            ):
                context = previous + " " + context
        if "?" in context:
            return "uncertain_findings"
        for key, rule in CUES:
            if rule.search(context):
                return key
        return None


@dataclass(frozen=True)
class Mention:
    category: str
    finding: Finding
    sources: list[dict]
    query: str


def validate(text, extraction, document=None):
    masked = mask(text)
    context = Context(text)
    groups = {name: [] for name in Extraction.model_fields}
    held = []
    active = []
    seen = set()
    declared = {}
    for category in groups:
        for f in getattr(extraction, category):
            declared.setdefault((f.term, f.source_span), set()).add(category)
    if len(declared) > settings.max_mentions:
        raise ValueError("Too many mentions")
    for category in groups:
        for f in getattr(extraction, category):
            key = (f.term, f.source_span)
            if key in seen:
                continue
            seen.add(key)
            span = f.source_span
            if "█" in span or not re.search(
                r"(?<!\w)" + re.escape(f.term) + r"(?!\w)", span
            ):
                raise ValueError("Invalid term evidence")
            starts = [m.start() for m in re.finditer(re.escape(span), masked)]
            if not starts or len(starts) > 100:
                raise ValueError("Missing or ambiguous evidence")
            for start in starts:
                if (start and span[0].isalnum() and text[start - 1].isalnum()) or (
                    start + len(span) < len(text)
                    and span[-1].isalnum()
                    and text[start + len(span)].isalnum()
                ):
                    raise ValueError("Partial word evidence")
            refs = (
                document.sources(span) if document else [{"page": 1, "method": "text"}]
            )
            if not refs:
                raise ValueError("Evidence crosses pages")
            reason = None
            if len(declared[key]) > 1:
                reason = "uncertain_findings"
            elif category not in LABELS:
                reason = category
            else:
                offsets = [
                    m.start()
                    for m in re.finditer(
                        r"(?<!\w)" + re.escape(f.term) + r"(?!\w)", span
                    )
                ]
                reasons = {
                    context.reason(i + j, i + j + len(f.term))
                    for i in starts
                    for j in offsets
                }
                reason = reasons.pop() if len(reasons) == 1 else "uncertain_findings"
            groups[reason or category].append(f.model_dump())
            if reason:
                held.append({**f.model_dump(), "reason": reason, "sources": refs})
            else:
                active.append(Mention(category, f, refs, f"{span} (Concept: {f.term})"))
    return active, groups, held
