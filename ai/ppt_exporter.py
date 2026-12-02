"""
Executive-Grade PowerPoint (.pptx) Presentation Exporter for Student BCA Assistant.
Converts Markdown study notes, RAG responses, or topic outlines into a modern,
visually structured 16:9 widescreen PowerPoint deck (.pptx).
"""

import io
import os
import re
from datetime import datetime
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.enum.shapes import MSO_SHAPE
from lxml import etree

from ai.pdf_exporter import _sanitize_pdf_text

DARK_NAVY = RGBColor(11, 19, 43)
NAVY = RGBColor(15, 23, 42)
INDIGO = RGBColor(37, 99, 235)
DEEP_BLUE = RGBColor(30, 58, 138)
TEAL = RGBColor(13, 148, 136)
AMBER = RGBColor(217, 119, 6)
SLATE = RGBColor(71, 85, 105)
MUTED = RGBColor(100, 116, 139)
CANVAS_BG = RGBColor(244, 247, 251)
CARD_BG = RGBColor(255, 255, 255)
ALT_ROW = RGBColor(241, 245, 249)
WHITE = RGBColor(255, 255, 255)
BORDER = RGBColor(226, 232, 240)

ACCENT_PALETTE = [INDIGO, TEAL, DEEP_BLUE, AMBER]


def _strip_md(text):
    """Normalizes inline markdown and unicode for clean PowerPoint text."""
    s = _sanitize_pdf_text(text or "")
    s = re.sub(r"\[([^\]]+)\]\((https?://[^)]+|/[^)]+)\)", r"\1", s)
    s = re.sub(r"\*\*([^*]+)\*\*", r"\1", s)
    s = re.sub(r"\*([^*]+)\*", r"\1", s)
    s = re.sub(r"`([^`]+)`", r"\1", s)
    return re.sub(r"\s+", " ", s).strip()


def _split_lead_in(text):
    """Splits 'Term: description' into (lead_in, rest) for bold executive typography."""
    m = re.match(r"^([^:–—-]{2,42})(?::|–|—|\s-\s)\s*(.+)$", text)
    if m:
        return m.group(1).strip(), m.group(2).strip()
    return "", text


def _parse_markdown_slides(markdown_text):
    """Parses Markdown into slide dicts: {'title': str, 'bullets': list[str], 'table': list[list[str]]|None}."""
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

    # Keep max 6 bullets per slide for clean breathing room
    balanced = []
    for sl in slides:
        bullets = sl["bullets"]
        if sl["table"] and not bullets:
            balanced.append(sl)
            continue
        if len(bullets) <= 6:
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


def _set_bg(slide, color):
    bg = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(13.333), Inches(7.5))
    bg.fill.solid()
    bg.fill.fore_color.rgb = color
    bg.line.fill.background()


def _add_slide_transition(slide, kind="fade", speed="med"):
    """Adds smooth PowerPoint OpenXML slide transition animation (<p:transition>)."""
    p_ns = "http://schemas.openxmlformats.org/presentationml/2006/main"
    sld = slide._element
    existing = sld.find(f"{{{p_ns}}}transition")
    if existing is not None:
        sld.remove(existing)
    tr = etree.Element(f"{{{p_ns}}}transition", spd=speed, advClick="1")
    if kind == "push":
        etree.SubElement(tr, f"{{{p_ns}}}push", dir="r")
    elif kind == "wipe":
        etree.SubElement(tr, f"{{{p_ns}}}wipe", dir="r")
    else:
        etree.SubElement(tr, f"{{{p_ns}}}fade")
    sld.append(tr)


def _add_chrome(slide, title_text, slide_num, total_slides, section_tag="KEY INSIGHTS"):
    _set_bg(slide, CANVAS_BG)

    # Top sleek header band
    hdr = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(13.333), Inches(1.12))
    hdr.fill.solid()
    hdr.fill.fore_color.rgb = DARK_NAVY
    hdr.line.fill.background()

    accent = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(1.12), Inches(13.333), Inches(0.05))
    accent.fill.solid()
    accent.fill.fore_color.rgb = TEAL
    accent.line.fill.background()

    # Section tag + Title
    tb = slide.shapes.add_textbox(Inches(0.65), Inches(0.16), Inches(10.6), Inches(0.88))
    tf = tb.text_frame
    tf.word_wrap = True
    p_tag = tf.paragraphs[0]
    p_tag.text = section_tag
    p_tag.font.size = Pt(10)
    p_tag.font.bold = True
    p_tag.font.color.rgb = RGBColor(94, 234, 212)
    p_tag.space_after = Pt(2)

    p = tf.add_paragraph()
    p.text = title_text[:82]
    p.font.size = Pt(23)
    p.font.bold = True
    p.font.color.rgb = WHITE

    # Slide counter pill on top-right
    pill = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(11.75), Inches(0.35), Inches(1.0), Inches(0.42))
    pill.fill.solid()
    pill.fill.fore_color.rgb = DEEP_BLUE
    pill.line.color.rgb = TEAL
    pill.line.width = Pt(1)
    ptf = pill.text_frame
    ptf.vertical_anchor = MSO_ANCHOR.MIDDLE
    pp = ptf.paragraphs[0]
    pp.text = f"{slide_num:02d} / {total_slides:02d}"
    pp.alignment = PP_ALIGN.CENTER
    pp.font.size = Pt(11)
    pp.font.bold = True
    pp.font.color.rgb = WHITE

    # Subtle bottom footer
    ft = slide.shapes.add_textbox(Inches(0.65), Inches(7.12), Inches(12.0), Inches(0.28))
    fp = ft.text_frame.paragraphs[0]
    fp.text = "Student BCA Assistant  •  Narmada College of Science & Commerce (NCSC), Bharuch"
    fp.font.size = Pt(9.5)
    fp.font.color.rgb = MUTED


def _add_styled_card(slide, left, top, width, height, num_label, lead_text, body_text, accent_color):
    card = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(left), Inches(top), Inches(width), Inches(height))
    card.fill.solid()
    card.fill.fore_color.rgb = CARD_BG
    card.line.color.rgb = BORDER
    card.line.width = Pt(1)

    # Top accent bar on card
    bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(left), Inches(top), Inches(width), Inches(0.07))
    bar.fill.solid()
    bar.fill.fore_color.rgb = accent_color
    bar.line.fill.background()

    # Number badge
    badge = slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(left + 0.2), Inches(top + 0.2), Inches(0.38), Inches(0.38))
    badge.fill.solid()
    badge.fill.fore_color.rgb = accent_color
    badge.line.fill.background()
    btf = badge.text_frame
    btf.vertical_anchor = MSO_ANCHOR.MIDDLE
    bp = btf.paragraphs[0]
    bp.text = num_label
    bp.alignment = PP_ALIGN.CENTER
    bp.font.size = Pt(11)
    bp.font.bold = True
    bp.font.color.rgb = WHITE

    # Text content
    tb = slide.shapes.add_textbox(Inches(left + 0.68), Inches(top + 0.18), Inches(width - 0.88), Inches(height - 0.3))
    tf = tb.text_frame
    tf.word_wrap = True
    if lead_text:
        p1 = tf.paragraphs[0]
        p1.text = lead_text[:65]
        p1.font.size = Pt(14)
        p1.font.bold = True
        p1.font.color.rgb = NAVY
        p1.space_after = Pt(4)
        p2 = tf.add_paragraph()
        p2.text = body_text[:220]
        p2.font.size = Pt(12.5)
        p2.font.color.rgb = SLATE
    else:
        p1 = tf.paragraphs[0]
        p1.text = body_text[:240]
        p1.font.size = Pt(13)
        p1.font.color.rgb = NAVY


def generate_notes_pptx(markdown_text, title=None, sources=None):
    """Generates an executive 16:9 PowerPoint (.pptx) from Markdown text and returns (BytesIO, filename)."""
    slides_data = _parse_markdown_slides(markdown_text)

    if not title:
        title = slides_data[0]["title"] if slides_data else "Study Presentation"
    title = _strip_md(title)[:85] or "Study Presentation"

    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank = prs.slide_layouts[6]

    # --- Slide 1: Executive Cover ---
    s1 = prs.slides.add_slide(blank)
    _set_bg(s1, DARK_NAVY)
    _add_slide_transition(s1, kind="fade", speed="med")

    # Geometric right-side accent panel
    panel = s1.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(9.9), Inches(0), Inches(3.433), Inches(7.5))
    panel.fill.solid()
    panel.fill.fore_color.rgb = RGBColor(17, 29, 63)
    panel.line.fill.background()

    strip = s1.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(0.24), Inches(7.5))
    strip.fill.solid()
    strip.fill.fore_color.rgb = TEAL
    strip.line.fill.background()

    logo_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "static", "images", "ncsc_logo.png")
    if os.path.exists(logo_path):
        s1.shapes.add_picture(logo_path, Inches(0.85), Inches(0.75), height=Inches(1.05))

    tb = s1.shapes.add_textbox(Inches(0.85), Inches(2.2), Inches(8.6), Inches(3.3))
    tf = tb.text_frame
    tf.word_wrap = True
    p0 = tf.paragraphs[0]
    p0.text = "STUDENT BCA ASSISTANT  •  PRESENTATION DECK"
    p0.font.size = Pt(12.5)
    p0.font.bold = True
    p0.font.color.rgb = RGBColor(94, 234, 212)
    p0.space_after = Pt(14)

    p1 = tf.add_paragraph()
    p1.text = title
    p1.font.size = Pt(36)
    p1.font.bold = True
    p1.font.color.rgb = WHITE
    p1.space_after = Pt(16)

    p2 = tf.add_paragraph()
    p2.text = f"Narmada College of Science & Commerce (NCSC), Bharuch  |  {datetime.now().strftime('%d %b %Y')}"
    p2.font.size = Pt(13.5)
    p2.font.color.rgb = RGBColor(203, 213, 225)

    # Right-side quick agenda summary box on Cover
    ag_tb = s1.shapes.add_textbox(Inches(10.25), Inches(1.5), Inches(2.8), Inches(4.8))
    ag_tf = ag_tb.text_frame
    ag_tf.word_wrap = True
    ah = ag_tf.paragraphs[0]
    ah.text = "DECK OUTLINE"
    ah.font.size = Pt(11.5)
    ah.font.bold = True
    ah.font.color.rgb = RGBColor(94, 234, 212)
    ah.space_after = Pt(10)
    for idx_o, sl_o in enumerate(slides_data[:6], start=1):
        ap = ag_tf.add_paragraph()
        ap.text = f"{idx_o:02d}. {sl_o['title'][:30]}"
        ap.font.size = Pt(11.5)
        ap.font.color.rgb = RGBColor(226, 232, 240)
        ap.space_after = Pt(8)

    valid_sources = [s for s in (sources or []) if isinstance(s, dict) and s.get("name")]
    total_slides = 1 + len(slides_data) + (1 if valid_sources else 0)

    # --- Content Slides (Smart Grid vs Single Card + Table) ---
    for idx, sl in enumerate(slides_data, start=2):
        slide = prs.slides.add_slide(blank)
        _add_chrome(slide, sl["title"], idx, total_slides, section_tag=f"SECTION {idx - 1:02d}")
        _add_slide_transition(slide, kind="push" if idx % 2 == 0 else "fade", speed="med")

        bullets = sl["bullets"]
        has_tbl = bool(sl["table"])

        if bullets and not has_tbl and len(bullets) >= 3:
            # Modern 2-Column Card Grid
            cols = 2
            rows = (len(bullets) + 1) // 2
            card_w = 5.88
            gap_x = 0.32
            avail_h = 5.55
            gap_y = 0.22
            card_h = (avail_h - gap_y * (rows - 1)) / rows
            for b_i, b_txt in enumerate(bullets):
                r_i, c_i = divmod(b_i, cols)
                cx = 0.65 + c_i * (card_w + gap_x)
                cy = 1.38 + r_i * (card_h + gap_y)
                lead, rest = _split_lead_in(b_txt)
                _add_styled_card(
                    slide, cx, cy, card_w, card_h,
                    f"{b_i + 1:02d}", lead, rest,
                    ACCENT_PALETTE[b_i % len(ACCENT_PALETTE)],
                )
        else:
            top_y = 1.38
            if bullets:
                card_h = 2.45 if has_tbl else 5.45
                card = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(0.65), Inches(top_y), Inches(12.03), Inches(card_h))
                card.fill.solid()
                card.fill.fore_color.rgb = CARD_BG
                card.line.color.rgb = BORDER
                card.line.width = Pt(1)

                left_bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.65), Inches(top_y), Inches(0.1), Inches(card_h))
                left_bar.fill.solid()
                left_bar.fill.fore_color.rgb = INDIGO
                left_bar.line.fill.background()

                btb = slide.shapes.add_textbox(Inches(0.95), Inches(top_y + 0.18), Inches(11.5), Inches(card_h - 0.32))
                btf = btb.text_frame
                btf.word_wrap = True
                for b_idx, bullet in enumerate(bullets):
                    lead, rest = _split_lead_in(bullet)
                    bp = btf.paragraphs[0] if b_idx == 0 else btf.add_paragraph()
                    if lead:
                        r1 = bp.add_run()
                        r1.text = f"▸  {lead}: "
                        r1.font.size = Pt(15)
                        r1.font.bold = True
                        r1.font.color.rgb = DEEP_BLUE
                        r2 = bp.add_run()
                        r2.text = rest[:240]
                        r2.font.size = Pt(14.5)
                        r2.font.color.rgb = NAVY
                    else:
                        bp.text = f"▸  {rest[:260]}"
                        bp.font.size = Pt(15)
                        bp.font.color.rgb = NAVY
                    bp.space_after = Pt(10)
                top_y += card_h + 0.22

            if has_tbl:
                rows_data = sl["table"][:7]
                ncols = min(max(len(r) for r in rows_data), 5)
                nrows = len(rows_data)
                tbl_h = min(0.55 * nrows, 6.85 - top_y)
                tbl_shape = slide.shapes.add_table(nrows, ncols, Inches(0.65), Inches(top_y), Inches(12.03), Inches(max(tbl_h, 1.6)))
                tbl = tbl_shape.table
                for r_i, row in enumerate(rows_data):
                    for c_i in range(ncols):
                        cell = tbl.cell(r_i, c_i)
                        cell.vertical_anchor = MSO_ANCHOR.MIDDLE
                        cell.text = (row[c_i] if c_i < len(row) else "")[:120]
                        for p in cell.text_frame.paragraphs:
                            p.font.size = Pt(12)
                            p.font.bold = (r_i == 0)
                            p.font.color.rgb = WHITE if r_i == 0 else NAVY
                        cell.fill.solid()
                        if r_i == 0:
                            cell.fill.fore_color.rgb = DEEP_BLUE
                        else:
                            cell.fill.fore_color.rgb = WHITE if r_i % 2 == 1 else ALT_ROW

    # --- References Slide ---
    if valid_sources:
        s_src = prs.slides.add_slide(blank)
        _add_chrome(s_src, "Verified References & Sources", total_slides, total_slides, section_tag="CITATIONS")
        _add_slide_transition(s_src, kind="fade", speed="med")
        card = s_src.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(0.65), Inches(1.38), Inches(12.03), Inches(5.45))
        card.fill.solid()
        card.fill.fore_color.rgb = CARD_BG
        card.line.color.rgb = BORDER
        card.line.width = Pt(1)

        stb = s_src.shapes.add_textbox(Inches(0.9), Inches(1.6), Inches(11.5), Inches(5.0))
        stf = stb.text_frame
        stf.word_wrap = True
        for s_idx, src in enumerate(valid_sources[:10]):
            sp = stf.paragraphs[0] if s_idx == 0 else stf.add_paragraph()
            url_txt = f" — {src['url']}" if src.get("url") else ""
            sp.text = f"{s_idx + 1}.  {src['name']}{url_txt}"
            sp.font.size = Pt(13)
            sp.font.color.rgb = NAVY
            sp.space_after = Pt(8)

    buf = io.BytesIO()
    prs.save(buf)
    buf.seek(0)
    safe_name = re.sub(r"[^A-Za-z0-9]+", "_", title).strip("_")[:48] or "NCSC_BCA_Presentation"
    return buf, f"{safe_name}.pptx"
