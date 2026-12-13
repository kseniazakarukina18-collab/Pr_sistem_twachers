from io import BytesIO
from xml.sax.saxutils import escape

from docx import Document
from docx.shared import Cm, Pt
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

from .config import ROOT

for name, filename in [("Manrope", "Manrope_400Regular.ttf"), ("ManropeBold", "Manrope_700Bold.ttf")]:
    pdfmetrics.registerFont(TTFont(name, str(ROOT / "app/static" / filename)))


def pdf_bytes(title, lines):
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, title=title, leftMargin=45, rightMargin=45,
                            topMargin=44, bottomMargin=44)
    body = ParagraphStyle("Body", fontName="Manrope", fontSize=11, leading=16, alignment=TA_LEFT,
                          textColor=colors.HexColor("#171a36"), splitLongWords=True)
    headline = ParagraphStyle("Title", parent=body, fontName="ManropeBold", fontSize=22, leading=27)
    content = [Paragraph(escape(title), headline), Spacer(1, 18)]
    for line in lines:
        for paragraph in line.splitlines():
            content.extend([Paragraph(escape(paragraph), body), Spacer(1, 7)])
    doc.build(content)
    return buffer.getvalue()


def docx_bytes(title, lines):
    doc = Document()
    section = doc.sections[0]
    section.page_width = Cm(21)
    section.page_height = Cm(29.7)
    section.left_margin = Cm(2)
    section.right_margin = section.top_margin = section.bottom_margin = Cm(1)
    normal = doc.styles["Normal"]
    normal.font.name = "Times New Roman"
    normal.font.size = Pt(12)
    fmt = normal.paragraph_format
    fmt.space_before = fmt.space_after = Pt(0)
    fmt.first_line_indent = Cm(1.25)
    fmt.line_spacing = 1
    doc.add_paragraph().add_run(title).bold = True
    for line in lines:
        for paragraph in line.splitlines():
            doc.add_paragraph(paragraph)
    buffer = BytesIO()
    doc.save(buffer)
    return buffer.getvalue()


def lesson_lines(content, subject, grade):
    lines = [f"{subject}, {grade} класс. Время на тест – {content.minutes} мин."]
    for i, item in enumerate(content.questions, 1):
        lines.append(f"{i}. {item.text}")
        lines.extend(f"{letter}. {option}" for letter, option in zip("АБВ", item.options))
    return lines
