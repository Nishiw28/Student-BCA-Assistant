"""
PowerPoint (.pptx) Presentation Exporter for Student BCA Assistant.
Converts Markdown study notes, RAG responses, or topic outlines into a clean
16:9 widescreen PowerPoint deck (.pptx) for instant download.
"""

import io
import os
import re
from datetime import datetime
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN
from pptx.enum.shapes import MSO_SHAPE

from ai.pdf_exporter import _sanitize_pdf_text

NAVY = RGBColor(15, 23, 42)
BLUE = RGBColor(30, 64, 175)
TEAL = RGBColor(13, 148, 136)
SLATE = RGBColor(71, 85, 105)
LIGHT_BG = RGBColor(248, 250, 252)
WHITE = RGBColor(255, 255, 255)
BORDER = RGBColor(203, 213, 225)


def _strip_md(text):
    """Normalizes inline markdown and unicode for clean PowerPoint text."""
    s = _sanitize_pdf_text(text or "")
    s = re.sub(r"\[([^\]]+)\]\((https?://[^)]+|/[^)]+)\)", r"\1", s)
    s = re.sub(r"\*\*([^*]+)\*\*", r"\1", s)
    s = re.sub(r"\*([^*]+)\*", r"\1", s)
    s = re.sub(r"`([^`]+)`", r"\1", s)
    return re.sub(r"\s+", " ", s).strip()


def _parse_markdown_slides(markdown_text):
    """Parses Markdown into a list of slide dicts: {'title': str, 'bullets': list[str], 'table': list[list[str]]|None}."""
    lines = _sanitize_pdf_text(markdown_text or "").splitlines()
    slides = []
    cur = {"title": "Overview", "bullets": [], "table": None}
    in_code = False
    table_buf = []

    def flush_table():
        nonlocal table_buf
        if table_buf and len(table_buf) >= 2:
            rows = []
            for idx, row_line in enumerate(table_buf):
                if idx == 1 and re.match(r"^\s*\|?[\s:\-|]+\|?\s*$", row_line):
                    continue
                cells = [_strip_md(c) for c in row_line.strip().strip("|").split("|")]
                if any(cells):
                    rows.append(cells)
            if rows:
                if cur["table"] is not None or cur["bullets"]:
                    slides.append(cur.copy())
                    cur["bullets"] = []
                cur["table"] = rows
        table_buf = []

    for raw in lines:
        s = raw.strip()
        if s.startswith("```"):
            in_code = not in_code
            continue
        if in_code:
            continue

        if s.startswith("|") and "|" in s[1:]:
            table_buf.append(s)
            continue
        else:
            flush_table()

        if not s or re.match(r"^[-_*]{3,}$", s):
            continue

        h_match = re.match(r"^(#{1,4})\s+(.+)$", s)
        if h_match:
            heading = _strip_md(h_match.group(2))
            if cur["bullets"] or cur["table"]:
                slides.append(cur)
                cur = {"title": heading, "bullets": [], "table": None}
            else:
                cur["title"] = heading
            continue

        b_match = re.match(r"^(?:[-*+•]|\d+[.)])\s+(.+)$", s)
        if b_match:
            cur["bullets"].append(_strip_md(b_match.group(1)))
            continue

        if s.startswith(">"):
            s = s.lstrip(">").strip()
        cleaned = _strip_md(s)
        if cleaned:
            cur["bullets"].append(cleaned)

    flush_table()
    if cur["bullets"] or cur["table"]:
        slides.append(cur)

    # Split any slide with >7 bullets so text never overflows
    balanced = []
    for sl in slides:
        bullets = sl["bullets"]
        if sl["table"] and not bullets:
            balanced.append(sl)
            continue
        if len(bullets) <= 7:
            balanced.append(sl)
        else:
            for idx in range(0, len(bullets), 6):
                part = idx // 6 + 1
                suffix = f" ({part})" if idx > 0 else ""
                balanced.append({
                    "title": f"{sl['title']}{suffix}",
                    "bullets": bullets[idx:idx + 6],
                    "table": sl["table"] if idx == 0 else None,
                })
    return balanced


def _add_chrome(slide, title_text, slide_num, total_slides):
    bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(13.333), Inches(0.12))
    bar.fill.solid()
    bar.fill.fore_color.rgb = BLUE
    bar.line.fill.background()

    tb = slide.shapes.add_textbox(Inches(0.6), Inches(0.28), Inches(12.1), Inches(0.65))
    tf = tb.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.text = title_text[:95]
    p.font.size = Pt(24)
    p.font.bold = True
    p.font.color.rgb = NAVY

    line = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.6), Inches(0.98), Inches(12.1), Inches(0.02))
    line.fill.solid()
    line.fill.fore_color.rgb = BORDER
    line.line.fill.background()

    ft = slide.shapes.add_textbox(Inches(0.6), Inches(7.1), Inches(12.1), Inches(0.3))
    fp = ft.text_frame.paragraphs[0]
    fp.text = f"Student BCA Assistant (NCSC, Bharuch)   •   Slide {slide_num} / {total_slides}"
    fp.font.size = Pt(10)
    fp.font.color.rgb = SLATE


def generate_notes_pptx(markdown_text, title=None, sources=None):
    """Generates a styled 16:9 PowerPoint (.pptx) from Markdown text and returns (BytesIO, filename)."""
    slides_data = _parse_markdown_slides(markdown_text)

    if not title:
        if slides_data:
            title = slides_data[0]["title"]
        else:
            title = "Study Presentation"
    title = _strip_md(title)[:90] or "Study Presentation"

    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank = prs.slide_layouts[6]

    # Slide 1: Cover Slide
    s1 = prs.slides.add_slide(blank)
    bg = s1.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(13.333), Inches(7.5))
    bg.fill.solid()
    bg.fill.fore_color.rgb = NAVY
    bg.line.fill.background()

    strip = s1.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(0.28), Inches(7.5))
    strip.fill.solid()
    strip.fill.fore_color.rgb = TEAL
    strip.line.fill.background()

    logo_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "static", "images", "ncsc_logo.png")
    if os.path.exists(logo_path):
        s1.shapes.add_picture(logo_path, Inches(0.9), Inches(0.75), height=Inches(1.0))

    tb = s1.shapes.add_textbox(Inches(0.9), Inches(2.25), Inches(11.4), Inches(2.8))
    tf = tb.text_frame
    tf.word_wrap = True
    p0 = tf.paragraphs[0]
    p0.text = "STUDENT BCA ASSISTANT — PRESENTATION DECK"
    p0.font.size = Pt(13)
    p0.font.bold = True
    p0.font.color.rgb = RGBColor(94, 234, 212)
    p0.space_after = Pt(12)

    p1 = tf.add_paragraph()
    p1.text = title
    p1.font.size = Pt(34)
    p1.font.bold = True
    p1.font.color.rgb = WHITE
    p1.space_after = Pt(14)

    p2 = tf.add_paragraph()
    p2.text = f"Narmada College of Science & Commerce (NCSC), Bharuch  |  Generated {datetime.now().strftime('%d %b %Y')}"
    p2.font.size = Pt(14)
    p2.font.color.rgb = RGBColor(203, 213, 225)

    valid_sources = [s for s in (sources or []) if isinstance(s, dict) and s.get("name")]
    total_slides = 1 + len(slides_data) + (1 if valid_sources else 0)

    # Content Slides
    for idx, sl in enumerate(slides_data, start=2):
        slide = prs.slides.add_slide(blank)
        _add_chrome(slide, sl["title"], idx, total_slides)

        top_y = 1.25
        if sl["bullets"]:
            card_h = 2.6 if sl["table"] else 5.55
            card = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(0.6), Inches(top_y), Inches(12.1), Inches(card_h))
            card.fill.solid()
            card.fill.fore_color.rgb = LIGHT_BG
            card.line.color.rgb = BORDER
            card.line.width = Pt(1)

            btb = slide.shapes.add_textbox(Inches(0.85), Inches(top_y + 0.18), Inches(11.6), Inches(card_h - 0.3))
            btf = btb.text_frame
            btf.word_wrap = True
            for b_idx, bullet in enumerate(sl["bullets"]):
                bp = btf.paragraphs[0] if b_idx == 0 else btf.add_paragraph()
                bp.text = f"•  {bullet[:260]}"
                bp.font.size = Pt(15 if len(sl["bullets"]) <= 5 else 13.5)
                bp.font.color.rgb = NAVY
                bp.space_after = Pt(8)
            top_y += card_h + 0.2

        if sl["table"]:
            rows_data = sl["table"][:7]
            ncols = min(max(len(r) for r in rows_data), 5)
            nrows = len(rows_data)
            tbl_h = min(0.55 * nrows, 6.8 - top_y)
            tbl_shape = slide.shapes.add_table(nrows, ncols, Inches(0.6), Inches(top_y), Inches(12.1), Inches(max(tbl_h, 1.5)))
            tbl = tbl_shape.table
            for r_i, row in enumerate(rows_data):
                for c_i in range(ncols):
                    cell = tbl.cell(r_i, c_i)
                    cell.text = (row[c_i] if c_i < len(row) else "")[:120]
                    for p in cell.text_frame.paragraphs:
                        p.font.size = Pt(12)
                        p.font.bold = (r_i == 0)
                        p.font.color.rgb = WHITE if r_i == 0 else NAVY
                    if r_i == 0:
                        cell.fill.solid()
                        cell.fill.fore_color.rgb = BLUE

    # Sources Slide
    if valid_sources:
        s_src = prs.slides.add_slide(blank)
        _add_chrome(s_src, "Verified References & Sources", total_slides, total_slides)
        stb = s_src.shapes.add_textbox(Inches(0.75), Inches(1.3), Inches(11.8), Inches(5.4))
        stf = stb.text_frame
        stf.word_wrap = True
        for s_idx, src in enumerate(valid_sources[:10]):
            sp = stf.paragraphs[0] if s_idx == 0 else stf.add_paragraph()
            url_txt = f" — {src['url']}" if src.get("url") else ""
            sp.text = f"•  {src['name']}{url_txt}"
            sp.font.size = Pt(13)
            sp.font.color.rgb = NAVY
            sp.space_after = Pt(8)

    buf = io.BytesIO()
    prs.save(buf)
    buf.seek(0)
    safe_name = re.sub(r"[^A-Za-z0-9]+", "_", title).strip("_")[:48] or "NCSC_BCA_Presentation"
    return buf, f"{safe_name}.pptx"
