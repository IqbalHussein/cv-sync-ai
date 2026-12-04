"""
Stable, numbered logical lines for a resume.

Fit reports, tailoring and the UI all cite resume content as 'L<n>'. A logical
line is one bullet together with its wrapped continuation lines (PDF text
often breaks a bullet mid-sentence), or one plain non-heading line. Section
headings are not lines; they set the 'section' of the lines that follow.
"""
import re

from src.parsing.resume_parser import _looks_like_heading, heading_to_section

BULLET_RE = re.compile(r"^\s*[-•*–—●▪◦·○■]\s*")
SENTENCE_END = (".", "!", "?", ":", ";")


def _is_bullet(line: str) -> bool:
    return bool(BULLET_RE.match(line))


def _looks_like_subheading(line: str) -> bool:
    """Short all-caps or Title Case lines ('AVAILABILITY', 'Communication Skills') start a new item."""
    if line.isupper() and any(c.isalpha() for c in line):
        return True
    words = line.split()
    return (
        len(words) <= 4
        and not line.endswith(SENTENCE_END + (",",))
        and all(w[:1].isupper() or not w[:1].isalpha() for w in words)
    )


def split_resume_lines(resume_text: str) -> list[dict]:
    """
    Split normalized resume text (see text_utilities.normalize_text) into
    logical lines.

    Returns:
        List of {'id': 'L1', 'text': str, 'section': str} in document order.
        Bullet glyphs are stripped from 'text'. Lines before the first
        heading get section 'header'.
    """
    items: list[dict] = []
    section = "header"
    current: dict | None = None  # the open item that may take continuations

    def close():
        nonlocal current
        if current is not None:
            current["text"] = re.sub(r"\s+", " ", current["text"]).strip()
            if current["text"]:
                items.append(current)
        current = None

    for raw in resume_text.split("\n"):
        line = raw.strip()
        if not line:
            close()
            continue
        if _looks_like_heading(line):
            close()
            section = heading_to_section(line)
            continue
        if _is_bullet(line):
            close()
            current = {"text": BULLET_RE.sub("", line), "section": section, "bullet": True}
            continue
        if current is not None and current["bullet"] and (
            line[:1].islower()
            or (not current["text"].rstrip().endswith(SENTENCE_END) and not _looks_like_subheading(line))
        ):
            current["text"] += " " + line
            continue
        close()
        current = {"text": line, "section": section, "bullet": False}
    close()

    return [
        {"id": f"L{i}", "text": item["text"], "section": item["section"]}
        for i, item in enumerate(items, start=1)
    ]


def lines_by_id(lines: list[dict]) -> dict[str, dict]:
    """Index logical lines by their 'L<n>' id."""
    return {line["id"]: line for line in lines}


def format_lines_for_prompt(lines: list[dict]) -> str:
    """Render lines as '[L1] (experience) text' rows for LLM prompts."""
    return "\n".join(f"[{l['id']}] ({l['section']}) {l['text']}" for l in lines)
