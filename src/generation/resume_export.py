"""
Resume and cover-letter exports (DOCX / PDF).

Accepted tailored bullets replace their source lines; everything else is kept
in order. Layout is a single-column, ATS-friendly document: name, contact line,
then sections with plain headings and bullets.
"""
import io
from pathlib import Path

from src.generation.pdf_export import _get_unicode_font_path
from src.schemas import TailoredBullet

BULLET_SECTIONS = {"experience", "projects", "leadership"}
BULLET_MIN_WORDS = 6


def build_tailored_lines(resume: dict, accepted: list[TailoredBullet]) -> list[dict]:
    """
    Apply accepted bullets to the resume's logical lines.

    The first cited line (in document order) is replaced by the bullet; other
    cited lines are removed. Bullets sharing an anchor line keep bullet order.
    Bullets whose citations are unknown are ignored.
    """
    lines = resume.get("lines", [])
    pos = {l["id"]: i for i, l in enumerate(lines)}

    anchors: dict[str, list[TailoredBullet]] = {}
    removed: set[str] = set()
    for b in accepted:
        ids = sorted({i for i in b.source_line_ids if i in pos}, key=lambda i: pos[i])
        if not ids:
            continue
        anchors.setdefault(ids[0], []).append(b)
        removed.update(ids[1:])

    out: list[dict] = []
    for line in lines:
        lid = line["id"]
        if lid in anchors:
            for b in anchors[lid]:
                out.append({"id": lid, "text": b.rewritten.strip(), "section": line["section"], "tailored": True})
        elif lid not in removed:
            out.append(dict(line))
    return out


def _blocks(resume: dict, accepted: list[TailoredBullet]) -> list[tuple[str, str]]:
    """Flatten the tailored resume to (kind, text) blocks: name/contact/heading/bullet/bold/text."""
    blocks: list[tuple[str, str]] = []
    current = None
    header_seen = 0
    for line in build_tailored_lines(resume, accepted):
        section, text = line["section"], line["text"]
        if section == "header":
            blocks.append(("name" if header_seen == 0 else "contact", text))
            header_seen += 1
            continue
        if section != current:
            current = section
            blocks.append(("heading", section.replace("_", " ").title()))
        if section in BULLET_SECTIONS:
            is_bullet = line.get("tailored") or len(text.split()) >= BULLET_MIN_WORDS
            blocks.append(("bullet" if is_bullet else "bold", text))
        else:
            blocks.append(("text", text))
    return blocks


def resume_to_docx(resume: dict, accepted: list[TailoredBullet]) -> bytes:
    from docx import Document
    from docx.shared import Pt

    doc = Document()
    normal = doc.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(10.5)

    for kind, text in _blocks(resume, accepted):
        if kind == "name":
            p = doc.add_paragraph()
            r = p.add_run(text)
            r.bold = True
            r.font.size = Pt(20)
        elif kind == "contact":
            doc.add_paragraph(text)
        elif kind == "heading":
            doc.add_heading(text, level=2)
        elif kind == "bullet":
            doc.add_paragraph(text, style="List Bullet")
        elif kind == "bold":
            p = doc.add_paragraph()
            p.add_run(text).bold = True
        else:
            doc.add_paragraph(text)

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def resume_to_pdf(resume: dict, accepted: list[TailoredBullet]) -> bytes:
    from fpdf import FPDF

    regular = _get_unicode_font_path()
    bold_path = Path(regular).with_name("DejaVuSans-Bold.ttf")
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_font("DejaVu", "", regular)
    pdf.add_font("DejaVu", "B", str(bold_path) if bold_path.exists() else regular)
    pdf.add_page()
    pdf.set_text_color(30, 30, 30)

    def para(text: str, style: str = "", size: float = 10, h: float = 5, indent: float = 0, gap: float = 1):
        pdf.set_font("DejaVu", style=style, size=size)
        pdf.set_x(pdf.l_margin + indent)
        pdf.multi_cell(0, h, text, new_x="LMARGIN", new_y="NEXT")
        pdf.ln(gap)

    for kind, text in _blocks(resume, accepted):
        if kind == "name":
            para(text, "B", 20, 10, gap=1)
        elif kind == "contact":
            para(text, "", 9, 5, gap=1)
        elif kind == "heading":
            pdf.ln(3)
            para(text.upper(), "B", 11, 6, gap=0)
            pdf.set_draw_color(160, 160, 160)
            pdf.line(pdf.l_margin, pdf.get_y(), pdf.w - pdf.r_margin, pdf.get_y())
            pdf.ln(2)
        elif kind == "bullet":
            para("• " + text, "", 10, 5, indent=4, gap=1)
        elif kind == "bold":
            para(text, "B", 10, 5, gap=0.5)
        else:
            para(text, "", 10, 5, gap=1)
    return bytes(pdf.output())


def cover_letter_to_docx(text: str, job_title: str, company: str) -> bytes:
    from docx import Document
    from docx.shared import Pt

    from src.generation.pdf_export import _strip_markdown

    doc = Document()
    doc.styles["Normal"].font.name = "Calibri"
    doc.styles["Normal"].font.size = Pt(11)
    head = doc.add_paragraph()
    head.add_run(f"{job_title} - {company}").bold = True
    for para in _strip_markdown(text).split("\n\n"):
        para = para.strip()
        if para:
            doc.add_paragraph(para)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
