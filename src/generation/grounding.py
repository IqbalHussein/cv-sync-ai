"""
Grounding checks for generated resume bullets and cover letters.

We never block generated text; we flag spans that are not supported by the
source (numbers, skills, named entities) so the user can accept or reject.
"""
import re
from typing import Optional

from src.config.skills import ALL_SKILLS
from src.parsing.skills_extraction import extract_skills
from src.schemas import GroundingFlag

# 2,000 | 90% | $5k | 3x | 1.5M
_NUMBER_RE = re.compile(r"(?<![\w.])\$?\d[\d,]*(?:\.\d+)?\s?(?:%|[kKmMbB]\b|[xX]\b)?")
_ACRONYM_RE = re.compile(r"\b[A-Z][A-Z0-9]{1,5}\b(?:\s\d+\b)?")  # "AWS", "SOC 2"
_CAP_TOKEN = r"[A-Z][A-Za-z0-9&]*(?:[-'][A-Za-z0-9]+)*"
_CAP_RUN_RE = re.compile(rf"{_CAP_TOKEN}(?:[ \t]+{_CAP_TOKEN})*")
_SENT_START_RE = re.compile(r"[.!?:;\n]\s+|^\s*[-*•]\s*")

_STOP_ENTITIES = {
    "i", "i'm", "my", "we", "our", "the", "a", "an", "and", "or", "but", "in", "on", "at", "to", "for",
    "with", "by", "of", "as", "from", "this", "that", "these", "those", "it", "its", "their", "his", "her",
    "dear", "hiring", "manager", "team", "sincerely", "regards", "best", "thank", "thanks", "hello", "hi",
    "january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
    "november", "december", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday",
    "english", "french", "spanish", "german", "mandarin", "cover", "letter", "resume", "cv",
}
_STOP_ACRONYMS = {"I", "A", "AN", "AM", "PM", "OK", "US", "UK", "ID", "IT", "OR", "AND", "THE", "TO", "IS", "IN", "ON", "AT", "AS", "BY", "OF"}


def _norm_number(raw: str) -> str:
    s = raw.strip().lower().replace("$", "").replace(",", "").replace(" ", "")
    mult = 1
    if s.endswith("%"):
        s = s[:-1]
    elif s and s[-1] in "kmb":
        mult = {"k": 1_000, "m": 1_000_000, "b": 1_000_000_000}[s[-1]]
        s = s[:-1]
    elif s.endswith("x"):
        s = s[:-1]
    try:
        v = float(s) * mult
    except ValueError:
        return s
    return str(int(v)) if v == int(v) else str(v)


def _numbers(text: str) -> list[tuple[str, str]]:
    out = []
    for m in _NUMBER_RE.finditer(text):
        raw = m.group(0).strip().rstrip(",")
        out.append((raw, _norm_number(raw)))
    return out


def _entities(text: str) -> list[str]:
    """Capitalized phrases (not a lone sentence-initial word) plus acronyms anywhere."""
    found: list[str] = []
    starts = {0} | {m.end() for m in _SENT_START_RE.finditer(text)}
    for m in _CAP_RUN_RE.finditer(text):
        tokens = m.group(0).split()
        at_start = m.start() in starts
        while tokens and tokens[0].lower() in _STOP_ENTITIES:
            tokens.pop(0)
            at_start = False
        while tokens and tokens[-1].lower() in _STOP_ENTITIES:
            tokens.pop()
        if not tokens:
            continue
        if at_start and re.search(r"(ed|ing|ize|ise)$", tokens[0].lower()):
            tokens.pop(0)  # leading verb: "Designed Kafka Streams"
            at_start = False
        if not tokens:
            continue
        if len(tokens) == 1:
            w = tokens[0]
            if at_start or (w.isupper() and len(w) >= 2):
                continue  # sentence-initial word, or an acronym handled below
            found.append(w)
        else:
            found.append(" ".join(tokens))
    for m in _ACRONYM_RE.finditer(text):
        a = m.group(0)
        if a.split()[0] in _STOP_ACRONYMS:
            continue
        found.append(a)
    return found


def check_grounding(
    generated: str,
    cited_texts: list[str],
    resume_text: str,
    cited_ids: Optional[list[str]] = None,
    extra_allowed_text: str = "",
) -> list[GroundingFlag]:
    """
    Flag spans in `generated` that the source does not support.

    - unsupported_number: number/percent/money/multiplier absent from `cited_texts`.
    - unsupported_skill: known skill that appears nowhere in `resume_text`.
    - unsupported_entity: proper noun or acronym absent from the resume (and
      from `extra_allowed_text`, e.g. the target company or title).
    Flags are deduplicated by (kind, text).
    """
    flags: list[GroundingFlag] = []
    seen: set[tuple[str, str]] = set()
    where = f" (cited: {', '.join(cited_ids)})" if cited_ids else ""

    def add(kind: str, text: str, message: str):
        key = (kind, text.lower())
        if key not in seen:
            seen.add(key)
            flags.append(GroundingFlag(kind=kind, text=text, message=message))

    cited_nums = {n for _, n in _numbers("\n".join(cited_texts))}
    # "SOC 2" / "ISO 27001" are entities, not quantities
    numeric_text = re.sub(r"\b[A-Z]{2,6}\s\d+\b", " ", generated)
    for raw, norm in _numbers(numeric_text):
        if norm not in cited_nums:
            add("unsupported_number", raw, f"'{raw}' does not appear in the cited resume text{where}.")

    resume_skills = set(extract_skills(resume_text, ALL_SKILLS))
    for skill in extract_skills(generated, ALL_SKILLS):
        if skill not in resume_skills:
            add("unsupported_skill", skill, f"'{skill}' is not mentioned anywhere in your resume.")

    haystack = f"{resume_text}\n{extra_allowed_text}".lower()
    for ent in _entities(generated):
        if ent.lower() in haystack:
            continue
        if extract_skills(ent, ALL_SKILLS):
            continue  # reported as a skill instead
        add("unsupported_entity", ent, f"'{ent}' does not appear in your resume.")
    return flags
