"""
Professional Academic Study-Notes PDF & TXT Exporter for NCSC BCA AI Assistant.
Features:
  - Artifact sanitization (strips PAGE_ITEM, pilcrow, broken HTML, raw scraping noise)
  - A4 layout with running header, footer, and page numbers
  - Styled Definition boxes, Example callout boxes, code blocks, and KeepTogether headings
  - Smart proportional Markdown Comparison Tables (repeatRows=1, text wrapping, zero overflow)
  - Actual rendered high-DPI diagram embedding from ```mermaid blocks via diagram_renderer.py
  - Automated PDF quality validation via PyPDF2 before returning download bytes
"""

import io
import re
from datetime import datetime
from xml.sax.saxutils import escape as xml_escape

from PIL import Image as PILImage
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    HRFlowable,
    Image,
    KeepTogether,
    Paragraph,
    Preformatted,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

PRIMARY_NAVY = colors.HexColor("#1a237e")
SECONDARY_INDIGO = colors.HexColor("#283593")
ACCENT_ORANGE = colors.HexColor("#ff6f00")
TEXT_DARK = colors.HexColor("#1e293b")
TEXT_MUTED = colors.HexColor("#64748b")
BG_LIGHT = colors.HexColor("#f8fafc")
BG_QUOTE = colors.HexColor("#eef2ff")
BG_EXAMPLE = colors.HexColor("#fff7ed")
BORDER_LIGHT = colors.HexColor("#cbd5e1")
BORDER_EXAMPLE = colors.HexColor("#fdba74")


_PDF_CHAR_MAP = str.maketrans({
    "\u2010": "-",
    "\u2011": "-",
    "\u2012": "-",
    "\u2015": "-",
    "\u2212": "-",
    "\ufe58": "-",
    "\ufe63": "-",
    "\uff0d": "-",
    "\u00a0": " ",
    "\u2000": " ",
    "\u2001": " ",
    "\u2002": " ",
    "\u2003": " ",
    "\u2004": " ",
    "\u2005": " ",
    "\u2006": " ",
    "\u2007": " ",
    "\u2008": " ",
    "\u2009": " ",
    "\u200a": " ",
    "\u202f": " ",
    "\u205f": " ",
    "\u3000": " ",
    "\u200b": "",
    "\u200c": "",
    "\u200d": "",
    "\ufeff": "",
    "\ufe0e": "",
    "\ufe0f": "",
    "\u20e3": "",
    "\u2080": "0", "\u2081": "1", "\u2082": "2", "\u2083": "3", "\u2084": "4",
    "\u2085": "5", "\u2086": "6", "\u2087": "7", "\u2088": "8", "\u2089": "9",
    "\u2070": "0", "\u00b9": "1", "\u00b2": "2", "\u00b3": "3", "\u2074": "4",
    "\u2075": "5", "\u2076": "6", "\u2077": "7", "\u2078": "8", "\u2079": "9",
    "\u2192": "->", "\u2190": "<-", "\u21d2": "=>", "\u2194": "<->",
    "\u2264": "<=", "\u2265": ">=", "\u2260": "!=", "\u2248": "~",
    "\u2211": "Sum", "\u220f": "Prod", "\u221a": "sqrt", "\u221e": "inf",
    "\u22c5": "*", "\u230a": "floor(", "\u230b": ")", "\u2308": "ceil(", "\u2309": ")",
    "\u03b1": "alpha", "\u03b2": "beta", "\u03b3": "gamma", "\u03b4": "delta",
    "\u03b5": "epsilon", "\u03b7": "eta", "\u03b8": "theta", "\u03bb": "lambda",
    "\u03bc": "mu", "\u03c0": "pi", "\u03c3": "sigma", "\u03c6": "phi", "\u03c9": "omega",
    "\u2705": "[OK]", "\u274c": "[X]", "\u26a0": "[!]",
})


def _latex_to_readable(text):
    """Converts common inline/display LaTeX expressions into clean readable text."""
    if not text:
        return ""
    s = text

    def _conv_expr(inner):
        e = inner.strip()
        e = e.replace(r"\left\lfloor", "floor(").replace(r"\right\rfloor", ")")
        e = e.replace(r"\lfloor", "floor(").replace(r"\rfloor", ")")
        e = e.replace(r"\left\lceil", "ceil(").replace(r"\right\rceil", ")")
        e = e.replace(r"\left", "").replace(r"\right", "")
        for _ in range(3):
            e = re.sub(r"\\frac\{([^{}]+)\}\{([^{}]+)\}", r"(\1) / (\2)", e)
        e = re.sub(r"\\(?:text|mathrm|mathbf|mathit)\{([^{}]+)\}", r"\1", e)
        tex_map = [
            (r"\\times(?![a-zA-Z])", "x"), (r"\\cdot(?![a-zA-Z])", "*"), (r"\\pm(?![a-zA-Z])", "±"), (r"\\div(?![a-zA-Z])", "/"),
            (r"\\sum(?![a-zA-Z])", "Sum"), (r"\\prod(?![a-zA-Z])", "Prod"), (r"\\sqrt(?![a-zA-Z])", "sqrt"),
            (r"\\max(?![a-zA-Z])", "max"), (r"\\min(?![a-zA-Z])", "min"), (r"\\log(?![a-zA-Z])", "log"),
            (r"\\leq?(?![a-zA-Z])", "<="), (r"\\geq?(?![a-zA-Z])", ">="), (r"\\neq(?![a-zA-Z])", "!="),
            (r"\\approx(?![a-zA-Z])", "~"), (r"\\(?:to|rightarrow)(?![a-zA-Z])", "->"), (r"\\Rightarrow(?![a-zA-Z])", "=>"),
            (r"\\eta(?![a-zA-Z])", "eta"), (r"\\gamma(?![a-zA-Z])", "gamma"), (r"\\alpha(?![a-zA-Z])", "alpha"),
            (r"\\beta(?![a-zA-Z])", "beta"), (r"\\theta(?![a-zA-Z])", "theta"), (r"\\lambda(?![a-zA-Z])", "lambda"),
            (r"\\sigma(?![a-zA-Z])", "sigma"), (r"\\mu(?![a-zA-Z])", "mu"), (r"\\pi(?![a-zA-Z])", "pi"),
            (r"\\qquad(?![a-zA-Z])", "  "), (r"\\quad(?![a-zA-Z])", "  "),
        ]
        for pat, rep in tex_map:
            e = re.sub(pat, rep, e)
        e = e.replace(r"\;", " ").replace(r"\,", " ").replace(r"\ ", " ")
        e = re.sub(r"([_^])\{\(([^()]+)\)\}", r"\1(\2)", e)
        e = re.sub(r"([_^])\{([^{}]+)\}", r"\1(\2)", e)
        e = e.replace("{", "").replace("}", "")
        return re.sub(r"[ \t]{2,}", " ", e).strip()

    s = re.sub(r"\\\[([\s\S]*?)\\\]", lambda m: _conv_expr(m.group(1)), s)
    s = re.sub(r"\\\(([\s\S]*?)\\\)", lambda m: _conv_expr(m.group(1)), s)
    s = re.sub(r"\$\$([\s\S]*?)\$\$", lambda m: _conv_expr(m.group(1)), s)
    return s


def _sanitize_pdf_text(text):
    """Normalizes Unicode hyphens/spaces/symbols so ReportLab WinAnsi fonts never render black boxes."""
    if not text:
        return ""
    s = _latex_to_readable(text).translate(_PDF_CHAR_MAP)
    out = []
    for ch in s:
        if ch in "\n\r\t":
            out.append(ch)
            continue
        try:
            ch.encode("cp1252")
            out.append(ch)
        except UnicodeEncodeError:
            continue
    return "".join(out)


def _clean_markdown_artifacts(markdown_text):
    """Removes scraping/extraction artifacts and normalizes fences/Unicode while preserving Mermaid blocks."""
    if not markdown_text:
        return ""
    txt = markdown_text.replace("\r\n", "\n")
    txt = re.sub(r"^`{4,}([a-zA-Z0-9_-]*)\s*$", r"```\1", txt, flags=re.MULTILINE)
    txt = txt.replace("¶", " ")
    txt = re.sub(r"\bPAGE_ITEM:\s*", "", txt)
    parts = re.split(r"(```[\s\S]*?```)", txt)
    cleaned_parts = []
    for part in parts:
        if part.startswith("```"):
            cleaned_parts.append(part)
        else:
            p = re.sub(r"<br\s*/?>", "\n", part, flags=re.IGNORECASE)
            p = re.sub(r"</?(?:div|span|p|table|tr|td|th|thead|tbody|section|article|font)[^>]*>", "", p, flags=re.IGNORECASE)
            p = re.sub(r"\[([^\]]+)\]\((https?://[^)]+)\)", r"\1", p)
            p = _sanitize_pdf_text(p)
            cleaned_parts.append(p)
    return "".join(cleaned_parts).strip()


def _md_inline_to_rml(text):
    """Safely converts Markdown inline spans (**bold**, *italic*, `code`) into ReportLab XML."""
    safe = xml_escape(_sanitize_pdf_text(text or ""))
    safe = re.sub(r"`([^`]+)`", r'<font name="Courier" color="#1a237e">\1</font>', safe)
    safe = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", safe)
    safe = re.sub(r"(?<!\*)\*([^*]+?)\*(?!\*)", r"<i>\1</i>", safe)
    return safe


def _derive_pdf_title(markdown_text, fallback_title="NCSC BCA Study Notes"):
    """Extracts a crisp title from the first Markdown heading if present."""
    for line in (markdown_text or "").splitlines():
        s = line.strip()
        m = re.match(r"^#{1,3}\s+(.+)$", s)
        if m:
            clean = _sanitize_pdf_text(re.sub(r"[*_`#]+", "", m.group(1)).strip())
            if clean:
                return clean[:90]
    return fallback_title


def _slugify_filename(title, ext="pdf"):
    slug = re.sub(r"[^a-zA-Z0-9]+", "_", (title or "NCSC_BCA_Notes")).strip("_")
    return f"{(slug or 'NCSC_BCA_Notes')[:60]}.{ext.lstrip('.')}"


def _compute_table_col_widths(rows, total_width):
    """Computes proportional column widths based on max text length per column."""
    col_count = max(len(r) for r in rows)
    max_lens = [8] * col_count
    for r_idx, r in enumerate(rows):
        for c_idx in range(col_count):
            cell_txt = re.sub(r"[*_`]+", "", r[c_idx]) if c_idx < len(r) else ""
            # Cap single-cell influence while giving headers fair weight
            weight = min(len(cell_txt), 75) if r_idx > 0 else max(min(len(cell_txt), 35), 10)
            if weight > max_lens[c_idx]:
                max_lens[c_idx] = weight
    total_weight = sum(max_lens) or col_count
    raw_widths = [(w / total_weight) * total_width for w in max_lens]
    min_w = max(24 * mm, total_width * 0.14)
    clamped = [max(w, min_w) for w in raw_widths]
    scale = total_width / sum(clamped)
    return [w * scale for w in clamped]


def _draw_page_chrome(canvas, doc, doc_title):
    """Draws clean running header and page-numbered footer on every A4 page."""
    canvas.saveState()
    page_w, page_h = A4
    left_x = doc.leftMargin
    right_x = page_w - doc.rightMargin

    # Subtle top header on page 2+
    if doc.page > 1:
        canvas.setFont("Helvetica-Bold", 8)
        canvas.setFillColor(PRIMARY_NAVY)
        canvas.drawString(left_x, page_h - 12 * mm, doc_title[:70])
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(TEXT_MUTED)
        canvas.drawRightString(right_x, page_h - 12 * mm, "Student BCA Assistant")
        canvas.setStrokeColor(BORDER_LIGHT)
        canvas.setLineWidth(0.5)
        canvas.line(left_x, page_h - 14 * mm, right_x, page_h - 14 * mm)

    # Bottom footer on all pages
    canvas.setStrokeColor(BORDER_LIGHT)
    canvas.setLineWidth(0.5)
    canvas.line(left_x, 14 * mm, right_x, 14 * mm)
    canvas.setFont("Helvetica", 8)
    canvas.setFillColor(TEXT_MUTED)
    canvas.drawString(left_x, 9.5 * mm, "Narmada College of Science & Commerce (NCSC), Bharuch • Study Material")
    canvas.setFont("Helvetica-Bold", 8)
    canvas.setFillColor(PRIMARY_NAVY)
    canvas.drawRightString(right_x, 9.5 * mm, f"Page {doc.page}")
    canvas.restoreState()


def generate_notes_txt(markdown_text, title=None, sources=None):
    """
    Renders Markdown notes and citations into a clean, readable plain-text (.txt) buffer.
    Returns: (BytesIO buffer positioned at 0, safe .txt download filename)
    """
    cleaned_md = _clean_markdown_artifacts(markdown_text)
    doc_title = (title or "").strip() or _derive_pdf_title(cleaned_md)
    filename = _slugify_filename(doc_title, ext="txt")

    cleaned_lines = [
        "STUDENT BCA ASSISTANT - STUDY NOTES",
        f"Title: {doc_title}",
        "College: Narmada College of Science & Commerce, Bharuch (VNSGU)",
        f"Generated: {datetime.now().strftime('%d %b %Y')}",
        "=" * 70,
        "",
    ]

    lines = cleaned_md.splitlines()
    i = 0
    while i < len(lines):
        s = lines[i].strip()
        if s.startswith("```"):
            lang = s[3:].strip().lower()
            i += 1
            block = []
            while i < len(lines) and not lines[i].strip().startswith("```"):
                block.append(lines[i])
                i += 1
            i += 1
            if lang == "mermaid":
                cleaned_lines.append("[Diagram Flow:]")
                for bl in block:
                    if "-->" in bl or "-.->" in bl:
                        cleaned_lines.append("  " + re.sub(r"[\[\]\(\)\{\}\"]", "", bl.strip()))
            else:
                cleaned_lines.append("-" * 40)
                cleaned_lines.extend(block)
                cleaned_lines.append("-" * 40)
            continue
        hm = re.match(r"^(#{1,4})\s+(.+)$", s)
        if hm:
            heading = re.sub(r"[*_`]+", "", hm.group(2)).strip()
            cleaned_lines.append("")
            cleaned_lines.append(heading.upper() if len(hm.group(1)) <= 2 else heading)
            cleaned_lines.append("-" * min(len(heading), 60))
            i += 1
            continue
        if s.startswith(">"):
            s = s.lstrip(">").strip()
        s = re.sub(r"\*\*(.+?)\*\*", r"\1", s)
        s = re.sub(r"(?<!\*)\*([^*]+?)\*(?!\*)", r"\1", s)
        s = re.sub(r"`([^`]+)`", r"\1", s)
        cleaned_lines.append(s)
        i += 1

    if sources:
        cleaned_lines.extend(["", "=" * 70, "VERIFIED SOURCES & REFERENCES:"])
        for src in sources:
            name = src.get("name") or src.get("source") or "Reference"
            url = src.get("url") or ""
            cleaned_lines.append(f"- {name}" + (f" ({url})" if url.startswith("http") else ""))

    buf = io.BytesIO("\n".join(cleaned_lines).encode("utf-8"))
    buf.seek(0)
    return buf, filename


def validate_pdf_bytes(pdf_bytes, expect_diagram=False, expect_table=False):
    """
    Validates generated PDF bytes using PyPDF2:
      - Confirms valid PDF header and readable pages (>= 1)
      - Confirms meaningful extracted text exists
      - Confirms zero raw scraping/Mermaid syntax leaks
      - Confirms embedded image XObject exists if diagram was expected
    Returns: (is_valid: bool, report_dict: dict)
    """
    issues = []
    if not pdf_bytes or len(pdf_bytes) < 500:
        return False, {"issues": ["Generated PDF is empty or too small."], "pages": 0}

    try:
        import PyPDF2
        reader = PyPDF2.PdfReader(io.BytesIO(pdf_bytes))
        page_count = len(reader.pages)
        if page_count < 1:
            issues.append("PDF has 0 pages.")

        extracted_parts = []
        image_count = 0
        for p in reader.pages:
            try:
                extracted_parts.append(p.extract_text() or "")
            except Exception:
                pass
            try:
                res = p.get("/Resources")
                if res and "/XObject" in res:
                    xo = res["/XObject"].get_object()
                    for k in xo:
                        obj = xo[k].get_object()
                        if obj.get("/Subtype") == "/Image":
                            image_count += 1
            except Exception:
                pass

        full_text = "\n".join(extracted_parts)
        if len(full_text.strip()) < 30:
            issues.append("PDF extracted text is unexpectedly short.")
        if "PAGE_ITEM" in full_text:
            issues.append("Artifact 'PAGE_ITEM' detected in PDF text.")
        if "```mermaid" in full_text or re.search(r"\bflowchart\s+(?:TD|LR)\b", full_text):
            issues.append("Unrendered raw Mermaid code detected in PDF text.")
        if expect_diagram and image_count == 0:
            issues.append("Expected embedded diagram image was not found in PDF.")

        return len(issues) == 0, {
            "pages": page_count,
            "bytes": len(pdf_bytes),
            "images": image_count,
            "text_length": len(full_text),
            "issues": issues,
        }
    except Exception as e:
        return False, {"issues": [f"PDF reader validation error: {e}"], "pages": 0}


def generate_notes_pdf(markdown_text, title=None, sources=None):
    """
    Renders structured Markdown notes, comparison tables, and Mermaid diagrams
    into a validated, multi-page A4 PDF buffer.
    Returns: (BytesIO buffer positioned at 0, safe .pdf download filename)
    """
    cleaned_md = _clean_markdown_artifacts(markdown_text)
    doc_title = _sanitize_pdf_text((title or "").strip()) or _derive_pdf_title(cleaned_md)
    filename = _slugify_filename(doc_title)

    has_mermaid = bool(re.search(r"`{3,}\s*mermaid\b", cleaned_md, flags=re.IGNORECASE))
    has_table = bool(re.search(r"^\|.+\|\s*$", cleaned_md, flags=re.MULTILINE))

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=19 * mm,
        bottomMargin=19 * mm,
        title=doc_title,
        author="Student BCA Assistant",
    )

    base = getSampleStyleSheet()
    styles = {
        "brand": ParagraphStyle(
            "BrandSub", parent=base["Normal"], fontName="Helvetica-Bold",
            fontSize=8.5, textColor=ACCENT_ORANGE, spaceAfter=2,
        ),
        "title": ParagraphStyle(
            "DocTitle", parent=base["Heading1"], fontName="Helvetica-Bold",
            fontSize=16.5, leading=21, textColor=PRIMARY_NAVY, spaceAfter=4,
        ),
        "meta": ParagraphStyle(
            "DocMeta", parent=base["Normal"], fontSize=8.5,
            textColor=TEXT_MUTED, spaceAfter=8,
        ),
        "h1": ParagraphStyle(
            "H1", parent=base["Heading2"], fontName="Helvetica-Bold",
            fontSize=13, leading=17, textColor=PRIMARY_NAVY, spaceBefore=10, spaceAfter=4,
        ),
        "h2": ParagraphStyle(
            "H2", parent=base["Heading3"], fontName="Helvetica-Bold",
            fontSize=11.2, leading=15, textColor=PRIMARY_NAVY, spaceBefore=8, spaceAfter=3.5,
        ),
        "h3": ParagraphStyle(
            "H3", parent=base["Heading4"], fontName="Helvetica-Bold",
            fontSize=10.2, leading=14, textColor=SECONDARY_INDIGO, spaceBefore=6, spaceAfter=3,
        ),
        "body": ParagraphStyle(
            "Body", parent=base["Normal"], fontName="Helvetica",
            fontSize=9.8, leading=14.2, textColor=TEXT_DARK, spaceAfter=5,
        ),
        "bullet": ParagraphStyle(
            "BulletItem", parent=base["Normal"], fontName="Helvetica",
            fontSize=9.6, leading=13.8, leftIndent=14, firstLineIndent=-8,
            textColor=TEXT_DARK, spaceAfter=3.5,
        ),
        "quote": ParagraphStyle(
            "Quote", parent=base["Normal"], fontName="Helvetica",
            fontSize=9.6, leading=14, textColor=PRIMARY_NAVY,
        ),
        "caption": ParagraphStyle(
            "Caption", parent=base["Normal"], fontName="Helvetica-Oblique",
            fontSize=8.5, leading=11, textColor=TEXT_MUTED, alignment=1, spaceBefore=3, spaceAfter=8,
        ),
        "code": ParagraphStyle(
            "CodeBlock", parent=base["Code"], fontName="Courier",
            fontSize=8.2, leading=11.2, textColor=colors.HexColor("#0f172a"),
            backColor=BG_LIGHT, borderPadding=6,
        ),
        "cell": ParagraphStyle(
            "TableCell", parent=base["Normal"], fontName="Helvetica",
            fontSize=8.6, leading=11.6, textColor=TEXT_DARK,
        ),
        "cell_hdr": ParagraphStyle(
            "TableHdr", parent=base["Normal"], fontName="Helvetica-Bold",
            fontSize=8.8, leading=11.8, textColor=colors.white,
        ),
    }

    def _callout_box(inner_rml, is_example=False):
        bg = BG_EXAMPLE if is_example else BG_QUOTE
        stripe = ACCENT_ORANGE if is_example else PRIMARY_NAVY
        p = Paragraph(inner_rml, styles["quote"])
        box = Table([[p]], colWidths=[doc.width])
        box.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), bg),
            ("LINEBEFORE", (0, 0), (0, -1), 3.5, stripe),
            ("TOPPADDING", (0, 0), (-1, -1), 7),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
            ("LEFTPADDING", (0, 0), (-1, -1), 10),
            ("RIGHTPADDING", (0, 0), (-1, -1), 9),
        ]))
        return box

    story = [
        Paragraph("STUDENT BCA ASSISTANT &bull; STUDY NOTES", styles["brand"]),
        Paragraph(xml_escape(doc_title), styles["title"]),
        Paragraph(
            f"Narmada College of Science &amp; Commerce, Bharuch (VNSGU) &bull; Generated {datetime.now().strftime('%d %b %Y')}",
            styles["meta"],
        ),
        HRFlowable(width="100%", thickness=1.5, color=ACCENT_ORANGE, spaceAfter=9),
    ]

    def _append_flowable(flowable, pending_heading):
        if pending_heading is not None:
            story.append(KeepTogether([pending_heading, flowable]))
            return None
        story.append(flowable)
        return None

    lines = cleaned_md.split("\n")
    i = 0
    diagram_idx = 0
    pending_heading = None
    in_example_section = False

    while i < len(lines):
        line = lines[i].strip()
        if not line:
            i += 1
            continue

        # Code block or Mermaid diagram
        if line.startswith("```"):
            lang = line.lstrip("`").strip().lower()
            i += 1
            code_lines = []
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code_lines.append(lines[i])
                i += 1
            i += 1

            if lang == "mermaid":
                from ai.diagram_renderer import render_mermaid_to_png
                diagram_buf = render_mermaid_to_png("\n".join(code_lines))
                if diagram_buf is not None:
                    diagram_idx += 1
                    pil_img = PILImage.open(diagram_buf)
                    px_w, px_h = pil_img.size
                    diagram_buf.seek(0)
                    max_w = doc.width
                    max_h = 112 * mm
                    scale = min(max_w / max(px_w, 1), max_h / max(px_h, 1))
                    img_flow = Image(diagram_buf, width=px_w * scale, height=px_h * scale)
                    img_flow.hAlign = "CENTER"
                    cap = Paragraph(f"Figure {diagram_idx}: {xml_escape(doc_title)} - Architecture / Workflow Diagram", styles["caption"])
                    block = KeepTogether([Spacer(1, 3), img_flow, cap])
                    pending_heading = _append_flowable(block, pending_heading)
                continue

            # Regular code snippet
            code_txt = _sanitize_pdf_text("\n".join(code_lines))
            if code_txt.strip():
                pending_heading = _append_flowable(Preformatted(code_txt, styles["code"]), pending_heading)
                story.append(Spacer(1, 5))
            continue

        # Horizontal rule
        if re.match(r"^([-*_])\1{2,}$", line):
            if pending_heading is not None:
                story.append(pending_heading)
                pending_heading = None
            story.append(HRFlowable(width="100%", thickness=0.6, color=BORDER_LIGHT, spaceBefore=4, spaceAfter=6))
            i += 1
            continue

        # Headings
        hm = re.match(r"^(#{1,4})\s+(.+)$", line)
        if hm:
            if pending_heading is not None:
                story.append(pending_heading)
            lvl = len(hm.group(1))
            h_txt = hm.group(2).strip()
            in_example_section = "example" in h_txt.lower()
            # Skip repeating exact document title as first H1/H2
            if len(story) <= 4 and re.sub(r"[*_`]+", "", h_txt).strip().lower() == doc_title.lower():
                pending_heading = None
            else:
                style_key = "h1" if lvl <= 2 else ("h2" if lvl == 3 else "h3")
                pending_heading = Paragraph(_md_inline_to_rml(h_txt), styles[style_key])
            i += 1
            continue

        # Blockquote > (Definition / Important note callout)
        if line.startswith(">"):
            q_parts = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                q_parts.append(_md_inline_to_rml(lines[i].strip().lstrip(">").strip()))
                i += 1
            is_ex = any("example" in q.lower() for q in q_parts[:1])
            box = _callout_box("<br/>".join(q_parts), is_example=is_ex)
            pending_heading = _append_flowable(box, pending_heading)
            story.append(Spacer(1, 6))
            continue

        # Markdown Table | a | b |
        if line.startswith("|") and "|" in line[1:]:
            rows = []
            while i < len(lines):
                tl = lines[i].strip()
                if not (tl.startswith("|") and "|" in tl[1:]):
                    break
                if not re.match(r"^\|[\s\-:]+(\|[\s\-:]+)*\|?$", tl):
                    inner = tl[1:-1] if tl.endswith("|") else tl[1:]
                    rows.append([c.strip() for c in inner.split("|")])
                i += 1
            if rows:
                col_count = max(len(r) for r in rows)
                table_data = []
                for r_idx, r in enumerate(rows):
                    padded = r + [""] * (col_count - len(r))
                    st = styles["cell_hdr"] if r_idx == 0 else styles["cell"]
                    table_data.append([Paragraph(_md_inline_to_rml(c), st) for c in padded])
                col_widths = _compute_table_col_widths(rows, doc.width)
                tbl = Table(table_data, colWidths=col_widths, repeatRows=1, splitByRow=1)
                tbl.setStyle(TableStyle([
                    ("BACKGROUND", (0, 0), (-1, 0), PRIMARY_NAVY),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, BG_LIGHT]),
                    ("GRID", (0, 0), (-1, -1), 0.5, BORDER_LIGHT),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("TOPPADDING", (0, 0), (-1, -1), 5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                    ("LEFTPADDING", (0, 0), (-1, -1), 6),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ]))
                pending_heading = _append_flowable(tbl, pending_heading)
                story.append(Spacer(1, 7))
            continue

        # Bullet list (- or *)
        if re.match(r"^[-*]\s+", line):
            bullet_items = []
            while i < len(lines) and re.match(r"^\s*[-*]\s+", lines[i]):
                item_txt = re.sub(r"^\s*[-*]\s+", "", lines[i]).strip()
                bullet_items.append(Paragraph(f"&bull; {_md_inline_to_rml(item_txt)}", styles["bullet"]))
                i += 1
            if bullet_items:
                if in_example_section and len(bullet_items) <= 4:
                    joined = "<br/>".join(
                        f"&bull; {_md_inline_to_rml(re.sub(r'^<b>&bull;</b>', '', b.text).lstrip('&bull; '))}"
                        for b in bullet_items
                    )
                    # Render cleanly as an example box or items
                    pending_heading = _append_flowable(bullet_items[0], pending_heading)
                    for b in bullet_items[1:]:
                        story.append(b)
                else:
                    pending_heading = _append_flowable(bullet_items[0], pending_heading)
                    for b in bullet_items[1:]:
                        story.append(b)
                story.append(Spacer(1, 2.5))
            continue

        # Numbered list (1. ...)
        if re.match(r"^\d+\.\s+", line):
            num_items = []
            while i < len(lines) and re.match(r"^\s*\d+\.\s+", lines[i]):
                m_num = re.match(r"^\s*(\d+\.)\s+(.+)$", lines[i])
                num_lbl, item_txt = m_num.group(1), m_num.group(2).strip()
                num_items.append(Paragraph(f"<b>{xml_escape(num_lbl)}</b> {_md_inline_to_rml(item_txt)}", styles["bullet"]))
                i += 1
            if num_items:
                pending_heading = _append_flowable(num_items[0], pending_heading)
                for it in num_items[1:]:
                    story.append(it)
                story.append(Spacer(1, 2.5))
            continue

        # Normal paragraph
        p_lines = []
        while i < len(lines):
            cur = lines[i].strip()
            if (
                not cur
                or cur.startswith("#")
                or cur.startswith(">")
                or cur.startswith("```")
                or (cur.startswith("|") and "|" in cur[1:])
                or re.match(r"^[-*]\s+", cur)
                or re.match(r"^\d+\.\s+", cur)
                or re.match(r"^([-*_])\1{2,}$", cur)
            ):
                break
            p_lines.append(_md_inline_to_rml(cur))
            i += 1
        if p_lines:
            joined_p = " ".join(p_lines)
            if in_example_section or re.match(r"^(?:<b>)?Example\b", joined_p, re.IGNORECASE):
                flow = _callout_box(joined_p, is_example=True)
                pending_heading = _append_flowable(flow, pending_heading)
                story.append(Spacer(1, 5))
            else:
                pending_heading = _append_flowable(Paragraph(joined_p, styles["body"]), pending_heading)

    if pending_heading is not None:
        story.append(pending_heading)

    if sources:
        story.append(Spacer(1, 8))
        story.append(HRFlowable(width="100%", thickness=0.8, color=BORDER_LIGHT, spaceAfter=6))
        ref_hdr = Paragraph("Verified Sources &amp; References", styles["h3"])
        src_flows = []
        for src in sources:
            name = _sanitize_pdf_text(src.get("name") or src.get("source") or "Reference")
            url = src.get("url") or ""
            label = f"{name} ({url})" if url.startswith("http") else name
            src_flows.append(Paragraph(f"&bull; {xml_escape(label)}", styles["bullet"]))
        if src_flows:
            story.append(KeepTogether([ref_hdr, src_flows[0]]))
            story.extend(src_flows[1:])

    def _chrome(canv, d):
        _draw_page_chrome(canv, d, doc_title)

    doc.build(story, onFirstPage=_chrome, onLaterPages=_chrome)
    pdf_bytes = buffer.getvalue()

    is_valid, report = validate_pdf_bytes(pdf_bytes, expect_diagram=has_mermaid, expect_table=has_table)
    if not is_valid:
        print("PDF validation warning:", report)

    out_buf = io.BytesIO(pdf_bytes)
    out_buf.seek(0)
    return out_buf, filename
