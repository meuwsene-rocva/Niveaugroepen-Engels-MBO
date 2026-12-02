#!/usr/bin/env python3
"""Generate publication-grade PDF and editable DOCX bundles from content/.

Supports:
- Deel 0 general handbooks (`algemeen`)
- 4-week Placement Tests (`niveaumeting`: B1 Regulier & B2 Hoog/Tweetalig)
- 5-deliverable level bundles for every discovered level (`a2`, `b1`, `b2`, `c1`):
    1. `{CEFR}_01_Curriculum_Overzicht.{pdf,docx}`
    2. `{CEFR}_02_Studentenbundel.{pdf,docx}`
    3. `{CEFR}_03_Beoordelingsboekje.{pdf,docx}`
    4. `{CEFR}_04_Docenten_en_Toetsmap.{pdf,docx}`
    5. `{CEFR}_05_Afsluitende_Toets_Student.{pdf,docx}`
"""

from __future__ import annotations

import argparse
from collections import defaultdict
import html
import json
from pathlib import Path
import re
import sys
from typing import Any, Callable

import markdown
from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Pt, RGBColor
from weasyprint import HTML

try:
    from level_loader import LevelLoadError, discover_levels, load_level
except ImportError:
    from scripts.level_loader import LevelLoadError, discover_levels, load_level

ROOT: Path = Path(__file__).resolve().parent.parent
CONTENT: Path = ROOT / "content"
DOCS_OUT: Path = ROOT / "dist" / "docs"

THEME_COLORS: dict[str, tuple[str, str]] = {
    "algemeen": ("#1E3A5F", "#EFF6FF"),
    "A2": ("#D97706", "#FEF3C7"),
    "B1": ("#15803D", "#DCFCE7"),
    "B2": ("#1D4ED8", "#DBEAFE"),
    "C1": ("#6D28D9", "#EDE9FE"),
    "docent": ("#991B1B", "#FEE2E2"),
}

_PAGE_BREAK_RE = re.compile(
    r'^(?:<div\s+class=["\']page-break["\']\s*>\s*</div>|<!--\s*PAGEBREAK\s*-->)$',
    re.IGNORECASE,
)
_PAGE_BREAK_COMMENT_RE = re.compile(r"<!--\s*PAGEBREAK\s*-->", re.IGNORECASE)
_HTML_COMMENT_RE = re.compile(r"^<!--.*?-->$")
_BULLET_RE = re.compile(r"^(\s*)([-*+])\s+(.*)$")
_NUMBER_RE = re.compile(r"^(\s*)(\d+\.)\s+(.*)$")
_BR_SPLIT_RE = re.compile(r"<br\s*/?>", re.IGNORECASE)
_INLINE_TOKEN_RE = re.compile(
    r"(``(?:(?!``)[^\n])+?``|`[^`\n]+?`|\*\*\*[^*\n]+?\*\*\*|\*\*(?:(?!\*\*).)+?\*\*|\*[^*\n]+?\*|\[[^\]]+\]\([^)]+\)|<br\s*/?>)",
    re.IGNORECASE,
)
_MD_LINK_RE = re.compile(r"^\[([^\]]+)\]\(([^)]+)\)$")

_BULLET_STYLES: tuple[str, ...] = ("List Bullet", "List Bullet 2", "List Bullet 3")
_NUMBER_STYLES: tuple[str, ...] = ("List Number", "List Number 2", "List Number 3")

_EN_CEFR_GLOBAL: dict[str, str] = {
    "A2": (
        "Can understand sentences and frequently used expressions related to areas of most "
        "immediate relevance (personal information, shopping, local geography, employment) "
        "and communicate in simple, routine tasks."
    ),
    "B1": (
        "Can understand the main points of clear standard input on familiar matters regularly "
        "encountered in work, school, and leisure; can produce simple connected text and briefly "
        "give reasons and explanations for opinions and plans."
    ),
    "B2": (
        "Can understand the main ideas of complex text on both concrete and abstract topics; "
        "can interact with a degree of fluency and spontaneity, and produce clear, detailed text "
        "explaining a viewpoint on a topical issue with advantages and disadvantages."
    ),
    "C1": (
        "Can understand a wide range of demanding, longer texts and recognise implicit meaning; "
        "can express ideas fluently and spontaneously for social, academic, and professional "
        "purposes and produce clear, well-structured text on complex subjects."
    ),
}

# ---------------------------------------------------------------------------
# Markdown Normalisation, CSS & PDF Rendering
# ---------------------------------------------------------------------------


def normalize_md_lists(md_text: str) -> str:
    """Normalise 2-, 3-, and 4-space nested list indentation to 4-space steps.

    Skips fenced code blocks so code indentation is never altered.
    """
    out_lines: list[str] = []
    indent_stack: list[int] = []
    in_fence = False

    for raw_line in md_text.splitlines():
        stripped_left = raw_line.lstrip()
        if stripped_left.startswith("```"):
            in_fence = not in_fence
            indent_stack.clear()
            out_lines.append(raw_line)
            continue

        if in_fence:
            out_lines.append(raw_line)
            continue

        if not raw_line.strip():
            out_lines.append(raw_line)
            continue

        m_bullet = _BULLET_RE.match(raw_line)
        m_num = _NUMBER_RE.match(raw_line)
        if m_bullet or m_num:
            match = m_bullet or m_num
            assert match is not None
            raw_indent, marker, item_text = match.group(1), match.group(2), match.group(3)
            indent = len(raw_indent.expandtabs(4))
            while indent_stack and indent_stack[-1] > indent:
                indent_stack.pop()
            if not indent_stack or indent > indent_stack[-1]:
                indent_stack.append(indent)
            depth = len(indent_stack) - 1
            out_lines.append(f"{'    ' * depth}{marker} {item_text}")
        else:
            indent_stack.clear()
            out_lines.append(raw_line)

    return "\n".join(out_lines)


def _normalize_page_breaks_for_html(md_text: str) -> str:
    """Replace ``<!-- PAGEBREAK -->`` with ``<div class="page-break"></div>`` outside fences."""
    out_lines: list[str] = []
    in_fence = False
    for line in md_text.splitlines():
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            out_lines.append(line)
            continue
        if not in_fence and _PAGE_BREAK_COMMENT_RE.search(line):
            line = _PAGE_BREAK_COMMENT_RE.sub('<div class="page-break"></div>', line)
        out_lines.append(line)
    return "\n".join(out_lines)


def md_to_html(md_text: str) -> str:
    """Convert Markdown (with page breaks and 2/3/4-space nested lists) into HTML."""
    pre = _normalize_page_breaks_for_html(md_text)
    pre = normalize_md_lists(pre)
    return markdown.markdown(pre, extensions=["tables", "fenced_code", "sane_lists"])


def _escape_css_string(value: str) -> str:
    """Escape a string for safe inclusion inside double-quoted CSS inside ``<style>``."""
    return (
        str(value)
        .replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\r", " ")
        .replace("\n", " ")
        .replace("\f", " ")
        .replace("<", "\\3c ")
        .replace(">", "\\3e ")
    )


def build_css(
    accent: str,
    accent_bg: str,
    doc_title: str,
    badge_text: str,
    lang: str = "nl",
) -> str:
    safe_title = _escape_css_string(doc_title)
    if lang == "en":
        bottom_left = "CC BY-SA 4.0 · 100% Original & Copyright-Free"
        bottom_right = '"Page " counter(page) " of " counter(pages)'
    else:
        bottom_left = "CC BY-SA 4.0 · 100% Eigen & Rechtenvrij"
        bottom_right = '"Pagina " counter(page) " van " counter(pages)'

    return f"""
@page {{
    size: A4;
    margin: 2.2cm 2.0cm 2.2cm 2.0cm;
    @top-left {{
        content: "Engels op Niveau — MBO";
        font-family: "DejaVu Sans", Arial, sans-serif;
        font-size: 8.5pt;
        color: #64748B;
    }}
    @top-right {{
        content: "{safe_title}";
        font-family: "DejaVu Sans", Arial, sans-serif;
        font-size: 8.5pt;
        color: #64748B;
    }}
    @bottom-left {{
        content: "{bottom_left}";
        font-family: "DejaVu Sans", Arial, sans-serif;
        font-size: 8pt;
        color: #94A3B8;
    }}
    @bottom-right {{
        content: {bottom_right};
        font-family: "DejaVu Sans", Arial, sans-serif;
        font-size: 8.5pt;
        font-weight: bold;
        color: #475569;
    }}
}}
@page :first {{
    @top-left {{ content: none; }}
    @top-right {{ content: none; }}
}}
body {{
    font-family: "DejaVu Sans", Arial, sans-serif;
    font-size: 10pt;
    line-height: 1.55;
    color: #1E293B;
}}
.cover-banner {{
    background: linear-gradient(135deg, {accent} 0%, #0F172A 100%);
    color: #FFFFFF;
    padding: 24px 28px;
    border-radius: 10px;
    margin-bottom: 22px;
}}
.cover-banner .badge {{
    display: inline-block;
    background: rgba(255,255,255,0.2);
    color: #FFFFFF;
    font-size: 8.5pt;
    font-weight: bold;
    letter-spacing: 0.06em;
    padding: 4px 10px;
    border-radius: 999px;
    text-transform: uppercase;
    margin-bottom: 10px;
}}
.cover-banner h1 {{
    margin: 0 0 6px 0;
    font-size: 20pt;
    line-height: 1.2;
    color: #FFFFFF;
    border: none;
    padding: 0;
}}
.cover-banner .subtitle {{
    margin: 0;
    font-size: 10.5pt;
    color: #E2E8F0;
}}
h1 {{
    font-size: 16pt;
    color: {accent};
    border-bottom: 2px solid {accent};
    padding-bottom: 5px;
    margin-top: 22px;
    margin-bottom: 10px;
    page-break-after: avoid;
}}
h2 {{
    font-size: 13pt;
    color: {accent};
    margin-top: 20px;
    margin-bottom: 8px;
    page-break-after: avoid;
}}
h3 {{
    font-size: 11pt;
    color: #0F172A;
    margin-top: 14px;
    margin-bottom: 6px;
    page-break-after: avoid;
}}
h4 {{
    font-size: 10pt;
    color: #334155;
    margin-top: 10px;
    margin-bottom: 4px;
    font-weight: bold;
    page-break-after: avoid;
}}
h5, h6 {{
    font-size: 9.5pt;
    color: #475569;
    margin-top: 8px;
    margin-bottom: 4px;
    font-weight: bold;
    page-break-after: avoid;
}}
p {{
    margin: 0 0 8px 0;
}}
ul, ol {{
    margin: 4px 0 10px 0;
    padding-left: 20px;
}}
li {{
    margin-bottom: 4px;
}}
blockquote {{
    background: {accent_bg};
    border-left: 4px solid {accent};
    margin: 12px 0;
    padding: 10px 14px;
    border-radius: 0 6px 6px 0;
    color: #1E293B;
}}
blockquote p:last-child {{ margin-bottom: 0; }}
table {{
    width: 100%;
    max-width: 100%;
    border-collapse: collapse;
    table-layout: auto;
    margin: 12px 0 16px 0;
    font-size: 8.5pt;
}}
thead {{ display: table-header-group; }}
tr {{ break-inside: avoid; }}
th {{
    background: {accent};
    color: #FFFFFF;
    text-align: left;
    padding: 5px 5px;
    border: 1px solid {accent};
    font-weight: bold;
    overflow-wrap: break-word;
    word-break: break-word;
}}
td {{
    padding: 4px 5px;
    border: 1px solid #CBD5E1;
    vertical-align: top;
    overflow-wrap: break-word;
    word-break: normal;
}}
tbody tr:nth-child(even) td {{
    background: #F8FAFC;
}}
.passage-box {{
    background: #F8FAFC;
    border: 1px solid #CBD5E1;
    border-left: 4px solid {accent};
    border-radius: 6px;
    padding: 14px 16px;
    margin: 12px 0 16px 0;
}}
.question-card {{
    margin: 8px 0 12px 0;
    padding: 8px 12px;
    border: 1px solid #E2E8F0;
    border-radius: 6px;
    break-inside: avoid;
}}
.answer-pill {{
    display: inline-block;
    background: #FEE2E2;
    color: #991B1B;
    font-weight: bold;
    font-size: 8.5pt;
    padding: 2px 8px;
    border-radius: 4px;
    margin-top: 4px;
}}
.meta-box {{
    border: 1px solid #CBD5E1;
    border-radius: 6px;
    padding: 10px 14px;
    margin-bottom: 14px;
    background: #FFFFFF;
    break-inside: avoid;
}}
.write-lines {{
    margin-top: 12px;
}}
.write-line {{
    border-bottom: 1px solid #94A3B8;
    height: 24px;
}}
.page-break {{
    page-break-before: always;
}}
hr {{
    border: none;
    border-top: 1px solid #E2E8F0;
    margin: 16px 0;
}}
code {{
    background: #F1F5F9;
    padding: 1px 4px;
    border-radius: 3px;
    font-family: "DejaVu Sans Mono", monospace;
    font-size: 9pt;
}}
td code, th code {{
    white-space: normal;
    overflow-wrap: anywhere;
    word-break: break-all;
    font-size: 7.5pt;
    padding: 1px 2px;
}}
pre {{
    background: #F1F5F9;
    border: 1px solid #CBD5E1;
    border-radius: 6px;
    padding: 10px 12px;
    margin: 10px 0 14px 0;
    font-family: "DejaVu Sans Mono", monospace;
    font-size: 8.5pt;
    line-height: 1.45;
    white-space: pre-wrap;
    break-inside: avoid;
}}
pre code {{
    background: transparent;
    padding: 0;
    font-size: inherit;
}}
"""


def build_pdf_html(
    body_html: str,
    title: str,
    subtitle: str,
    badge: str,
    theme_key: str,
    lang: str = "nl",
) -> str:
    """Assemble full HTML document for WeasyPrint PDF rendering."""
    accent, accent_bg = THEME_COLORS.get(theme_key, THEME_COLORS["algemeen"])
    css = build_css(accent, accent_bg, title, badge, lang=lang)
    return f"""<!DOCTYPE html>
<html lang="{html.escape(lang)}">
<head>
<meta charset="utf-8" />
<title>{html.escape(title)}</title>
<style>{css}</style>
</head>
<body>
<div class="cover-banner">
  <div class="badge">{html.escape(badge)}</div>
  <h1>{html.escape(title)}</h1>
  <p class="subtitle">{html.escape(subtitle)}</p>
</div>
{body_html}
</body>
</html>
"""


def render_pdf(
    body_html: str,
    out_pdf: Path,
    title: str,
    subtitle: str,
    badge: str,
    theme_key: str,
    lang: str = "nl",
) -> None:
    full_html = build_pdf_html(body_html, title, subtitle, badge, theme_key, lang=lang)
    out_pdf.parent.mkdir(parents=True, exist_ok=True)
    HTML(string=full_html).write_pdf(str(out_pdf))


# ---------------------------------------------------------------------------
# DOCX OOXML Styling & Markdown Rendering
# ---------------------------------------------------------------------------


def hex_to_rgb(hex_color: str) -> RGBColor:
    h = hex_color.lstrip("#")
    return RGBColor(int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def set_cell_shading(cell: Any, fill_hex: str) -> None:
    tcPr = cell._tc.get_or_add_tcPr()
    shd = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{fill_hex.lstrip("#")}"/>')
    tcPr.append(shd)


def set_table_borders(table: Any) -> None:
    tblPr = table._tbl.tblPr
    borders = parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        '<w:top w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/>'
        '<w:left w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/>'
        '<w:bottom w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/>'
        '<w:right w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/>'
        '<w:insideH w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/>'
        '<w:insideV w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/>'
        "</w:tblBorders>"
    )
    tblPr.append(borders)


def set_row_repeat_header(row: Any) -> None:
    """Attach ``<w:tblHeader/>`` so Word repeats header row across page breaks."""
    trPr = row._tr.get_or_add_trPr()
    trPr.append(parse_xml(f'<w:tblHeader {nsdecls("w")}/>'))


def set_row_cant_split(row: Any) -> None:
    """Attach ``<w:cantSplit/>`` so Word never splits a table row mid-paragraph."""
    trPr = row._tr.get_or_add_trPr()
    trPr.append(parse_xml(f'<w:cantSplit {nsdecls("w")}/>'))


def style_callout_paragraph(paragraph: Any, accent_hex: str, accent_bg: str) -> None:
    """Style a blockquote paragraph as a left-bordered shaded callout box."""
    pPr = paragraph._p.get_or_add_pPr()
    pPr.append(
        parse_xml(
            f'<w:pBdr {nsdecls("w")}>'
            f'<w:left w:val="single" w:sz="18" w:space="8" w:color="{accent_hex.lstrip("#")}"/>'
            "</w:pBdr>"
        )
    )
    pPr.append(
        parse_xml(
            f'<w:shd {nsdecls("w")} w:val="clear" w:color="auto" w:fill="{accent_bg.lstrip("#")}"/>'
        )
    )
    paragraph.paragraph_format.left_indent = Cm(0.45)
    paragraph.paragraph_format.right_indent = Cm(0.25)
    paragraph.paragraph_format.space_before = Pt(3)
    paragraph.paragraph_format.space_after = Pt(4)


def style_code_paragraph(paragraph: Any) -> None:
    """Style a fenced code block paragraph with monospace border, fill, and keep_together."""
    pPr = paragraph._p.get_or_add_pPr()
    pPr.append(
        parse_xml(
            f'<w:pBdr {nsdecls("w")}>'
            '<w:top w:val="single" w:sz="4" w:space="4" w:color="CBD5E1"/>'
            '<w:left w:val="single" w:sz="4" w:space="6" w:color="CBD5E1"/>'
            '<w:bottom w:val="single" w:sz="4" w:space="4" w:color="CBD5E1"/>'
            '<w:right w:val="single" w:sz="4" w:space="6" w:color="CBD5E1"/>'
            "</w:pBdr>"
        )
    )
    pPr.append(parse_xml(f'<w:shd {nsdecls("w")} w:val="clear" w:color="auto" w:fill="F1F5F9"/>'))
    paragraph.paragraph_format.left_indent = Cm(0.3)
    paragraph.paragraph_format.right_indent = Cm(0.3)
    paragraph.paragraph_format.space_before = Pt(4)
    paragraph.paragraph_format.space_after = Pt(6)
    paragraph.paragraph_format.keep_together = True


def add_docx_field(
    paragraph: Any,
    field_name: str,
    font_size_pt: float = 8.5,
    color_rgb: RGBColor = RGBColor(71, 85, 105),
    bold: bool = True,
) -> None:
    """Insert an OOXML complex field (e.g., ``PAGE`` or ``NUMPAGES``) into a paragraph."""
    r_begin = paragraph.add_run()
    fld_begin = OxmlElement("w:fldChar")
    fld_begin.set(qn("w:fldCharType"), "begin")
    r_begin._r.append(fld_begin)

    r_instr = paragraph.add_run()
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = f" {field_name} "
    r_instr._r.append(instr)

    r_sep = paragraph.add_run()
    fld_sep = OxmlElement("w:fldChar")
    fld_sep.set(qn("w:fldCharType"), "separate")
    r_sep._r.append(fld_sep)

    r_val = paragraph.add_run("1")
    r_val.bold = bold
    r_val.font.size = Pt(font_size_pt)
    r_val.font.color.rgb = color_rgb

    r_end = paragraph.add_run()
    fld_end = OxmlElement("w:fldChar")
    fld_end.set(qn("w:fldCharType"), "end")
    r_end._r.append(fld_end)


def add_inline_formatted(paragraph: Any, text: str) -> None:
    """Render ``***bold-italic***``, ``**bold**``, ``*italic*``, `` `code` ``,
    ``[label](url)``, and ``<br/>`` spans cleanly into a python-docx paragraph.
    """
    tokens = _INLINE_TOKEN_RE.split(text)
    for tok in tokens:
        if not tok:
            continue
        if _BR_SPLIT_RE.fullmatch(tok):
            paragraph.add_run().add_break()
        elif tok.startswith("***") and tok.endswith("***") and len(tok) > 6:
            inner = tok[3:-3]
            start_idx = len(paragraph.runs)
            if _INLINE_TOKEN_RE.search(inner):
                add_inline_formatted(paragraph, inner)
                for r in paragraph.runs[start_idx:]:
                    r.bold = True
                    r.italic = True
            else:
                r = paragraph.add_run(html.unescape(inner))
                r.bold = True
                r.italic = True
        elif tok.startswith("**") and tok.endswith("**") and len(tok) > 4:
            inner = tok[2:-2]
            start_idx = len(paragraph.runs)
            if _INLINE_TOKEN_RE.search(inner):
                add_inline_formatted(paragraph, inner)
                for r in paragraph.runs[start_idx:]:
                    r.bold = True
            else:
                r = paragraph.add_run(html.unescape(inner))
                r.bold = True
        elif tok.startswith("*") and tok.endswith("*") and len(tok) > 2:
            inner = tok[1:-1]
            start_idx = len(paragraph.runs)
            if _INLINE_TOKEN_RE.search(inner):
                add_inline_formatted(paragraph, inner)
                for r in paragraph.runs[start_idx:]:
                    r.italic = True
            else:
                r = paragraph.add_run(html.unescape(inner))
                r.italic = True
        elif tok.startswith("``") and tok.endswith("``") and len(tok) > 4:
            code_txt = tok[2:-2]
            if (
                len(code_txt) >= 2
                and code_txt.startswith(" ")
                and code_txt.endswith(" ")
                and code_txt.strip()
            ):
                code_txt = code_txt[1:-1]
            r = paragraph.add_run(code_txt)
            r.font.name = "DejaVu Sans Mono"
            r.font.size = Pt(9)
        elif tok.startswith("`") and tok.endswith("`") and len(tok) > 2:
            r = paragraph.add_run(tok[1:-1])
            r.font.name = "DejaVu Sans Mono"
            r.font.size = Pt(9)
        else:
            m_link = _MD_LINK_RE.match(tok)
            if m_link:
                add_inline_formatted(paragraph, m_link.group(1))
            else:
                paragraph.add_run(html.unescape(tok))


def _split_top_level_br(text: str) -> list[str]:
    """Split *text* on ``<br>`` / ``<br/>`` tokens occurring outside inline Markdown spans."""
    parts: list[str] = []
    current: list[str] = []
    for tok in _INLINE_TOKEN_RE.split(text):
        if not tok:
            continue
        if _BR_SPLIT_RE.fullmatch(tok):
            parts.append("".join(current))
            current = []
        else:
            current.append(tok)
    parts.append("".join(current))
    return parts


def _add_styled_heading(
    doc: Document,
    level: int,
    text: str,
    color_rgb: RGBColor,
    font_size_pt: float | None = None,
) -> None:
    docx_level = min(max(level, 1), 4)
    p = doc.add_heading(level=docx_level)
    add_inline_formatted(p, text)
    for run in p.runs:
        run.font.color.rgb = color_rgb
        if font_size_pt is not None:
            run.font.size = Pt(font_size_pt)
        if docx_level == 4:
            run.bold = True


def _split_md_table_row(line: str) -> list[str]:
    """Split a Markdown table row on unescaped ``|`` and unescape ``\\|``."""
    stripped = line.strip()
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|") and not stripped.endswith(r"\|"):
        stripped = stripped[:-1]
    cells = re.split(r"(?<!\\)\|", stripped)
    return [c.strip().replace(r"\|", "|") for c in cells]


def render_docx_from_markdown(
    md_text: str,
    out_docx: Path,
    title: str,
    subtitle: str,
    badge: str,
    theme_key: str,
    lang: str = "nl",
) -> None:
    accent_hex, accent_bg = THEME_COLORS.get(theme_key, THEME_COLORS["algemeen"])
    accent_rgb = hex_to_rgb(accent_hex)

    doc = Document()
    for section in doc.sections:
        section.page_width = Cm(21.0)
        section.page_height = Cm(29.7)
        section.top_margin = Cm(2.0)
        section.bottom_margin = Cm(2.0)
        section.left_margin = Cm(2.0)
        section.right_margin = Cm(2.0)

        hdr = section.header.paragraphs[0]
        hdr.text = f"Engels op Niveau — MBO  |  {title}"
        hdr.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        hdr.runs[0].font.size = Pt(8.5)
        hdr.runs[0].font.color.rgb = RGBColor(100, 116, 139)

        ftr = section.footer.paragraphs[0]
        ftr.text = ""
        ftr.paragraph_format.tab_stops.add_tab_stop(Cm(17.0), WD_TAB_ALIGNMENT.RIGHT)

        if lang == "en":
            left_text = "CC BY-SA 4.0 · 100% Original & Copyright-Free"
            page_prefix = "Page "
            page_mid = " of "
        else:
            left_text = "CC BY-SA 4.0 · 100% Eigen & Rechtenvrij"
            page_prefix = "Pagina "
            page_mid = " van "

        r_left = ftr.add_run(left_text)
        r_left.font.size = Pt(8)
        r_left.font.color.rgb = RGBColor(148, 163, 184)

        ftr.add_run("\t")

        r_pg_pre = ftr.add_run(page_prefix)
        r_pg_pre.bold = True
        r_pg_pre.font.size = Pt(8.5)
        r_pg_pre.font.color.rgb = RGBColor(71, 85, 105)

        add_docx_field(ftr, "PAGE")

        r_pg_mid = ftr.add_run(page_mid)
        r_pg_mid.bold = True
        r_pg_mid.font.size = Pt(8.5)
        r_pg_mid.font.color.rgb = RGBColor(71, 85, 105)

        add_docx_field(ftr, "NUMPAGES")

    style = doc.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(10.5)
    style.font.color.rgb = RGBColor(30, 41, 59)

    # Banner table at top
    banner = doc.add_table(rows=1, cols=1)
    banner.alignment = WD_TABLE_ALIGNMENT.CENTER
    set_row_cant_split(banner.rows[0])
    cell = banner.cell(0, 0)
    set_cell_shading(cell, accent_hex)
    p0 = cell.paragraphs[0]
    r_badge = p0.add_run(badge.upper() + "\n")
    r_badge.bold = True
    r_badge.font.size = Pt(8.5)
    r_badge.font.color.rgb = RGBColor(226, 232, 240)
    r_title = p0.add_run(title + "\n")
    r_title.bold = True
    r_title.font.size = Pt(18)
    r_title.font.color.rgb = RGBColor(255, 255, 255)
    r_sub = p0.add_run(subtitle)
    r_sub.font.size = Pt(10)
    r_sub.font.color.rgb = RGBColor(226, 232, 240)
    doc.add_paragraph("")

    lines = md_text.splitlines()
    indent_stack: list[int] = []
    i = 0
    while i < len(lines):
        raw_line = lines[i].rstrip("\r\n")
        line = raw_line.rstrip()
        stripped = line.strip()

        if not stripped or stripped == "---":
            if stripped == "---":
                indent_stack.clear()
            i += 1
            continue

        if _PAGE_BREAK_RE.match(stripped):
            indent_stack.clear()
            doc.add_page_break()
            i += 1
            continue

        if _HTML_COMMENT_RE.match(stripped):
            i += 1
            continue

        # Fenced code block (checked BEFORE headings, lists, quotes, tables)
        if line.lstrip().startswith("```"):
            indent_stack.clear()
            i += 1
            code_lines: list[str] = []
            while i < len(lines) and not lines[i].lstrip().startswith("```"):
                code_lines.append(lines[i].rstrip("\r\n"))
                i += 1
            if i < len(lines) and lines[i].lstrip().startswith("```"):
                i += 1
            p = doc.add_paragraph()
            style_code_paragraph(p)
            for c_idx, cl in enumerate(code_lines):
                if c_idx > 0:
                    p.add_run().add_break()
                r = p.add_run(cl)
                r.font.name = "DejaVu Sans Mono"
                r.font.size = Pt(8.5)
                r.font.color.rgb = RGBColor(15, 23, 42)
            continue

        # Skip duplicate top-level H1 if at top of document (banner already holds title)
        if line.startswith("# ") and i < 3:
            indent_stack.clear()
            i += 1
            continue

        # Headings (longest prefix first)
        if line.startswith("###### "):
            indent_stack.clear()
            _add_styled_heading(doc, 4, line[7:].strip(), RGBColor(71, 85, 105), font_size_pt=9.5)
            i += 1
        elif line.startswith("##### "):
            indent_stack.clear()
            _add_styled_heading(doc, 4, line[6:].strip(), RGBColor(71, 85, 105), font_size_pt=9.5)
            i += 1
        elif line.startswith("#### "):
            indent_stack.clear()
            _add_styled_heading(doc, 4, line[5:].strip(), RGBColor(51, 65, 85), font_size_pt=10)
            i += 1
        elif line.startswith("### "):
            indent_stack.clear()
            _add_styled_heading(doc, 3, line[4:].strip(), RGBColor(15, 23, 42))
            i += 1
        elif line.startswith("## "):
            indent_stack.clear()
            _add_styled_heading(doc, 2, line[3:].strip(), accent_rgb)
            i += 1
        elif line.startswith("# "):
            indent_stack.clear()
            _add_styled_heading(doc, 1, line[2:].strip(), accent_rgb)
            i += 1

        # Callout / Blockquote box (supports bare `>` paragraph breaks & trailing `  ` hard breaks)
        elif line.lstrip().startswith(">"):
            indent_stack.clear()
            quote_blocks: list[list[tuple[str, bool]]] = [[]]
            while i < len(lines) and lines[i].lstrip().startswith(">"):
                q_raw = lines[i].rstrip("\r\n")
                after_gt = q_raw.lstrip()[1:]
                if after_gt.startswith(" "):
                    after_gt = after_gt[1:]
                if not after_gt.strip():
                    if quote_blocks[-1]:
                        quote_blocks.append([])
                else:
                    hard_break = after_gt.endswith("  ")
                    quote_blocks[-1].append((after_gt.rstrip(), hard_break))
                i += 1
            for blk in quote_blocks:
                if not blk:
                    continue
                p = doc.add_paragraph()
                style_callout_paragraph(p, accent_hex, accent_bg)
                for seg_idx, (seg_text, _hb) in enumerate(blk):
                    if seg_idx > 0:
                        if blk[seg_idx - 1][1]:
                            p.add_run().add_break()
                        else:
                            p.add_run(" ")
                    add_inline_formatted(p, seg_text)

        # Markdown pipe table
        elif stripped.startswith("|"):
            indent_stack.clear()
            tbl_lines: list[str] = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                tbl_lines.append(lines[i].strip())
                i += 1
            rows: list[list[str]] = []
            for tl in tbl_lines:
                parts = _split_md_table_row(tl)
                if parts and all(re.match(r"^:?-{2,}:?$", c) for c in parts):
                    continue
                rows.append(parts)
            if rows:
                ncols = max(len(r) for r in rows)
                table = doc.add_table(rows=len(rows), cols=ncols)
                table.alignment = WD_TABLE_ALIGNMENT.CENTER
                set_table_borders(table)
                set_row_repeat_header(table.rows[0])
                for row_obj in table.rows:
                    set_row_cant_split(row_obj)
                for r_idx, row_vals in enumerate(rows):
                    for c_idx in range(ncols):
                        val = row_vals[c_idx] if c_idx < len(row_vals) else ""
                        c = table.cell(r_idx, c_idx)
                        p = c.paragraphs[0]
                        p.paragraph_format.space_before = Pt(2)
                        p.paragraph_format.space_after = Pt(2)
                        if r_idx == 0:
                            set_cell_shading(c, accent_hex)
                            add_inline_formatted(p, val)
                            for run in p.runs:
                                run.bold = True
                                run.font.size = Pt(9)
                                run.font.color.rgb = RGBColor(255, 255, 255)
                        else:
                            if r_idx % 2 == 0:
                                set_cell_shading(c, "F8FAFC")
                            parts_br = _split_top_level_br(val)
                            for b_i, sub in enumerate(parts_br):
                                target_p = p if b_i == 0 else c.add_paragraph()
                                target_p.paragraph_format.space_before = Pt(1)
                                target_p.paragraph_format.space_after = Pt(2)
                                add_inline_formatted(target_p, sub.strip())
                                for run in target_p.runs:
                                    run.font.size = Pt(9)
                doc.add_paragraph("")

        # Nested bullet / numbered lists (2-, 3-, and 4-space indents)
        else:
            m_bullet = _BULLET_RE.match(raw_line)
            m_num = _NUMBER_RE.match(raw_line)
            if m_bullet or m_num:
                match = m_bullet or m_num
                assert match is not None
                raw_indent = match.group(1)
                item_text = match.group(3).strip()
                indent = len(raw_indent.expandtabs(4))
                while indent_stack and indent_stack[-1] > indent:
                    indent_stack.pop()
                if not indent_stack or indent > indent_stack[-1]:
                    indent_stack.append(indent)
                depth = min(len(indent_stack) - 1, 2)
                style_name = _BULLET_STYLES[depth] if m_bullet else _NUMBER_STYLES[depth]
                p = doc.add_paragraph(style=style_name)
                add_inline_formatted(p, item_text)
                i += 1
            else:
                indent_stack.clear()
                p = doc.add_paragraph()
                add_inline_formatted(p, line)
                i += 1

    out_docx.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out_docx))


# ---------------------------------------------------------------------------
# Shared Level Document Helpers (Anti-Leakage by Construction)
# ---------------------------------------------------------------------------


_INLINE_CODE_SPAN_RE = re.compile(r"(``(?:(?!``)[^\n])+?``|`[^`\n]+?`)")


def _escape_md_inline(value: Any) -> str:
    """Escape raw HTML angle brackets and ampersands outside inline backtick code spans."""
    text = str(value if value is not None else "")
    parts = _INLINE_CODE_SPAN_RE.split(text)
    escaped: list[str] = []
    for idx, part in enumerate(parts):
        if idx % 2 == 1:
            escaped.append(part)
        else:
            escaped.append(
                part.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            )
    return "".join(escaped)


def _escape_table_cell(value: Any) -> str:
    """Safely format a value for a Markdown table cell without breaking pipes, HTML, or rows."""
    text = str(value if value is not None else "").strip()
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _escape_md_inline(text)
    text = text.replace("|", r"\|")
    text = text.replace("\n", "<br/>")
    return text


def _format_blockquote(text: str) -> str:
    """Format multi-paragraph prose cleanly as a continuous Markdown blockquote."""
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text.strip()) if p.strip()]
    if not paragraphs:
        return ""
    blocks: list[str] = []
    for para in paragraphs:
        para_lines = [ln.rstrip() for ln in para.splitlines()]
        formatted_lines = [
            f"> {ln}  " if idx < len(para_lines) - 1 else f"> {ln}"
            for idx, ln in enumerate(para_lines)
        ]
        blocks.append("\n".join(formatted_lines))
    return "\n>\n".join(blocks) + "\n"


def _render_nl_support_block(md_content: str, heading: str) -> str:
    """Render optional Dutch support block cleanly as callout or subsection."""
    cleaned = md_content.strip()
    if not cleaned:
        return ""
    has_rich_blocks = any(
        ln.lstrip().startswith(("#", "|", "```", "- ", "* ", "1. "))
        for ln in cleaned.splitlines()
    )
    if has_rich_blocks:
        return f"#### {heading}\n\n{cleaned}\n"
    return f"> **{heading}**  \n" + _format_blockquote(cleaned)


def _format_weight_label(key: str, is_en: bool) -> str:
    en_map = {
        "preparation_script_pct": "Preparation / Script",
        "live_execution_pct": "Live Execution",
        "preparation_questions_pct": "Prepared Questions",
        "live_interview_pct": "Live Interview",
        "written_pct": "Written Analysis",
        "defence_pct": "Oral Defence",
    }
    nl_map = {
        "preparation_script_pct": "Voorbereiding / Script",
        "live_execution_pct": "Live uitvoering",
        "preparation_questions_pct": "Voorbereide vragen",
        "live_interview_pct": "Live interview",
        "written_pct": "Schriftelijke analyse",
        "defence_pct": "Mondelinge verdediging",
    }
    lookup = en_map if is_en else nl_map
    if key in lookup:
        return lookup[key]
    return key.removesuffix("_pct").replace("_", " ").strip().title()


def _format_weights_summary(weights: dict[str, int] | None, is_en: bool) -> str:
    if not weights:
        return ""
    parts = [f"{_format_weight_label(k, is_en)} {v}%" for k, v in weights.items()]
    return " / ".join(parts)


def _get_labels(mode: str) -> dict[str, Any]:
    """Return consistent localised UI labels for all 4 ``instruction_language_mode`` values."""
    if mode == "bilingual_nl_en":
        return {
            "is_en_student": False,
            "is_en_curriculum": False,
            "show_nl_support": True,
            "show_nl_vocab_col": True,
            "curriculum_lang": "nl",
            "student_lang": "nl",
            "assessment_lang": "nl",
            "exam_lang": "nl",
            "curriculum_title": "Curriculumoverzicht",
            "curriculum_badge": "Curriculum",
            "student_title": "Studentenbundel",
            "student_badge": "Studentenbundel",
            "assessment_title": "Beoordelingsboekje & Taalportfolio",
            "assessment_badge": "Beoordelingsboekje",
            "exam_title": "Afsluitende Toets",
            "exam_badge": "Studentenversie · Afsluitende Toets",
            "progression": "Doorstroomtraject / Progression",
            "instruction_language": "Instructietaal / Instruction Language",
            "lesson_structure": "Lesopbouw / Lesson Structure",
            "total_minutes": "Totale lestijd / Total Lesson Time",
            "plenary_minutes": "Gezamenlijk deel / Plenary",
            "independent_minutes": "Zelfstandig deel / Independent Portfolio Work",
            "minutes": "minuten / minutes",
            "cefr_global_hdr": "Globale ERK-omschrijving / Global CEFR Descriptor",
            "cefr_cando_hdr": "ERK Can-Do doelen per vaardigheid / CEFR Can-Do Goals",
            "skill": "Vaardigheid / Skill",
            "can_do": "Can-Do doel / Descriptor",
            "skill_names": {
                "listening": "Luisteren / Listening",
                "reading": "Lezen / Reading",
                "writing": "Schrijven / Writing",
                "speaking": "Spreken / Speaking",
                "interaction": "Gesprekken voeren / Interaction",
            },
            "period_planning_hdr": "Periode- en moduleplanning / Period & Module Pacing",
            "period": "Periode",
            "weeks": "Weken / Weeks",
            "focus": "Focus",
            "targets": "Portfolio-doelen / Portfolio Targets",
            "portfolio_matrix_hdr": "Compleet Taalportfolio-overzicht / Complete Portfolio Matrix",
            "num_col": "Nr.",
            "portfolio_item": "Portfolio-onderdeel / Portfolio Item",
            "category": "Categorie",
            "pass_rule": "Slaagregel / Pass Rule",
            "ai_proof_policy": "AI-proof toetsbeleid / AI-Proof Policy",
            "progression_rules_hdr": "Doorstroom- en eindtoetsregels / Progression & Final Exam Rules",
            "final_exam_overview_hdr": "Overzicht Afsluitende Toets (4 vaardigheden) / Final Exam Overview",
            "format": "Afnamevorm / Format",
            "student_name": "Naam student / Student Name",
            "student_id": "Studentnummer / Student ID",
            "class_prog": "Klas / Opleiding",
            "teacher": "Docent / Teacher",
            "slb": "SLB'er / Study Coach",
            "start_date": "Startdatum / Start Date",
            "target_level": "Doelniveau / Target Level",
            "date": "Datum / Date",
            "attempt": "Poging / Attempt",
            "answer_prompt": "Antwoord / Answer",
            "pts": "pt",
            "ai_study_note": (
                "Werk zelfstandig en eerlijk aan je oefeningen. Schrijf- en boektoetsen worden "
                "altijd onder toezicht in de les gemaakt zonder AI of vertaalhulpmiddelen. "
                "(Practise independently; all summative writing and book assessments are completed "
                "under in-class supervision without AI or translation tools.)"
            ),
            "part1_modules": "Deel 1 — Basis-, Spreek- & Schrijfmodules / Core, Speaking & Writing Modules",
            "part2_vocab": "Deel 2 — Vocabulaire / Vocabulary",
            "part2b_colloc": "Deel 2B — Collocations",
            "part3_grammar": "Deel 3 — Grammatica / Grammar",
            "part3b_enrichment": "Deel 3B — Grammatica Verdieping / Grammar Enrichment",
            "part4_erk": "Deel 4 — ERK Vaardigheidstraining / CEFR Skills Training",
            "part5_books": "Deel 5 — Vrije Leeslijst & Boekopdrachten / Reading List & Book Assignments",
            "objectives": "Leerdoelen / Learning Objectives",
            "lesson": "Les / Lesson",
            "theory": "Uitleg / Theory",
            "nl_support": "Nederlandse uitleg / Dutch Support",
            "nl_grammar_support": "Nederlandse grammatica-ondersteuning / Dutch Grammar Support",
            "example_box": "Voorbeeld / Example",
            "exercises": "Oefeningen / Exercises",
            "deepening_exercises": "Verdiepingsoefeningen / Deepening Exercises",
            "assessment_overview": "Toetsoverzicht / Assessment Overview",
            "duration": "Duur / Duration",
            "word_range": "Woordenaantal / Word Range",
            "time_limit": "Tijdslimiet / Time Limit",
            "weights": "Weging / Weighting",
            "audio_ref": "Zelfstudie-audio / Self-Study Audio",
            "word_col": "Woord / Word",
            "pos_col": "Woordsoort / PoS",
            "def_col": "Definitie (EN)",
            "nl_col": "Vertaling (NL)",
            "example_col": "Voorbeeldzin / Example",
            "phrase_col": "Uitdrukking / Phrase",
            "cat_col": "Categorie / Category",
            "meaning_col": "Betekenis (EN)",
            "examples": "Voorbeelden / Examples",
            "common_mistakes": "Veelgemaakte fouten / Common Mistakes",
            "wrong_col": "Fout / Wrong",
            "right_col": "Goed / Correct",
            "why_col": "Waarom / Why",
            "can_do_goal": "Can-Do doel / Goal",
            "reading": "Lezen / Reading",
            "listening": "Luisteren / Listening",
            "speaking": "Spreken / Speaking",
            "writing": "Schrijven / Writing",
            "useful_phrases": "Handige zinnen / Useful Phrases",
            "self_check": "Zelfcontrole / Self-Check Checklist",
            "reading_list_hdr": "Aanbevolen Rechtenvrije Leeslijst / Recommended Reading List",
            "title_col": "Titel / Title",
            "author_col": "Auteur / Author",
            "pages_col": "Pag. (ca.)",
            "genre_col": "Genre",
            "avail_col": "Beschikbaarheid / Availability",
            "eu_pd_note": (
                "Let op bij titels gemarkeerd met [Publiek domein EU]: deze werken zijn publiek "
                "domein in Nederland en de EU (auteur > 70 jaar geleden overleden); buiten de EU "
                "(zoals in de VS) kunnen andere auteursrechttermijnen gelden."
            ),
            "book_assignments_hdr": "Boekopdrachten / Book Assignments",
            "oral_defence_note": (
                "Verplichte mondelinge verdediging van 5 minuten vereist voor geldigheid / "
                "Mandatory 5-minute oral defence required for validity."
            ),
            "tracker_hdr": "1. 10-Weken Aanwezigheids- & Voortgangsregistratie / 10-Week Minimum Duration Tracker",
            "week": "Week",
            "portfolio_focus": "Portfoliofocus / Focus",
            "initials": "Paraaf docent / Teacher Initials",
            "rules_callout_title": "Kernregels Taalportfolio & Doorstroom / Core Portfolio & Progression Rules",
            "afvink_hdr": "2. Master Afvinkformulier Taalportfolio / Master Portfolio Checklist",
            "subcheck_hdr": "3. Onderdeel-checklists & Deeltoetsen / Item Sub-Checklists & Subtests",
            "att_cols": ["Pog. 1", "Pog. 2", "Pog. 3", "Pog. 4"],
            "passed_col": "Behaald (≥70%)",
            "date_init_col": "Datum / Paraaf",
            "final_summary_hdr": "4. Afsluitende Toets & Ondertekening / Final Exam Summary & Signatures",
            "eligibility": "Toelatingseisen Afsluitende Toets / Eligibility",
            "elig_weeks": "Minimaal 10 weken op niveau afgerond / Minimum 10 weeks completed",
            "elig_portfolio": "Alle portfolio-onderdelen behaald (≥ 70%) / All portfolio items passed (≥ 70%)",
            "final_pct_col": "Eindscore % (≥40%)",
            "average_row": "Gemiddelde (≥ 70%)",
            "lowest_row": "Laagste vaardigheid (≥ 40%)",
            "decision_row": "Doorstroombesluit / Progression Decision",
            "decision_opts": "[ ] Geslaagd — Doorstroom / Pass   [ ] Herkansing / Resit",
            "signatures_hdr": "Ondertekening / Signatures",
            "role_col": "Rol / Role",
            "name_sig_col": "Naam & Handtekening / Name & Signature",
            "sig_student": "Student",
            "sig_teacher": "Docent / Assessor",
            "sig_slb": "SLB'er (optioneel / optional)",
            "rubrics_hdr": "5. Volledige 100-Punten Beoordelingsrubrics / Complete 100-Point Assessment Rubrics",
            "criterion_col": "Criterium / Criterion",
            "section_col": "Onderdeel / Section",
            "max_col": "Max",
            "bands_col": "Niveaubeschrijvingen / Performance Bands",
            "total_lbl": "Totaal / Total",
            "pass_70": "Voldoende / Pass ≥ 70%",
            "rubric_meta": "Totaal: 100 punten (= 100%) · Cesuur ≥ 70%",
            "section_weights_lbl": "Weging per onderdeel / Section weights",
            "exam_cover_part1": "Onderdeel 1 — Reading",
            "exam_cover_part2": "Onderdeel 2 — Listening",
            "exam_cover_part3": "Onderdeel 3 — Writing",
            "exam_cover_part4": "Onderdeel 4 — Speaking",
            "exam_include_all": "Zorg dat jouw tekst alle onderstaande punten bevat / Make sure your text includes all of the following:",
            "exam_write_reminder": "Schrijf je tekst uit op het verstrekte schrijfblad of in de afgeschermde toetsomgeving zonder AI of vertaaltools.",
            "exam_prep_time": "Voorbereidingstijd / Preparation time",
            "exam_part1_pitch": "Part 1 — Voorbereide presentatie / Prepared Pitch",
            "exam_part2_qa": "Part 2 — Spontane vervolgvragen / Spontaneous Follow-up Q&A",
            "exam_part2_notice": (
                "Na jouw presentatie stelt de docent spontane vervolgvragen over jouw onderwerp. "
                "(After your pitch, the teacher will ask spontaneous follow-up questions about your topic.)"
            ),
            "tracks_header": "Luisterfragmenten / Audio Tracks",
            "pass_rule_templates": {
                "multi_test": "Min. {req} van {tot} toetsen ≥ {pct}%",
                "multi_test_units": "{units} units + min. {req} van {tot} toetsen ≥ {pct}%",
                "five_micro_tests": "Alle 5 deeltoetsen ≥ {pct}%",
                "two_module_tests": "{units} units + 2 deeltoetsen (U1–5, U6–10) beide ≥ {pct}%",
                "three_module_tests": "{units} units + 3 deeltoetsen (U1–4, U5–9, U10–14) alle 3 ≥ {pct}%",
                "written_plus_oral_defence": "Schriftelijke analyse ≥ {pct}% + VERPLICHTE 5-min mondelinge verdediging",
                "checklist_and_test": "{n} onderwerpen + eindtoets ≥ {pct}%",
                "unit_completion": "{units} units afgerond (≥ {pct}%)",
                "lessons": "{lessons} lessen + gecontroleerde eindtoets ≥ {pct}%",
                "fallback": "Rubric / beoordeling ≥ {pct}%",
            },
        }

    if mode == "en_with_nl_grammar":
        return {
            "is_en_student": True,
            "is_en_curriculum": False,
            "show_nl_support": True,
            "show_nl_vocab_col": True,
            "curriculum_lang": "nl",
            "student_lang": "en",
            "assessment_lang": "nl",
            "exam_lang": "en",
            "curriculum_title": "Curriculumoverzicht",
            "curriculum_badge": "Curriculum",
            "student_title": "Student Workbook",
            "student_badge": "Student Workbook",
            "assessment_title": "Beoordelingsboekje & Taalportfolio",
            "assessment_badge": "Beoordelingsboekje",
            "exam_title": "Final Exam",
            "exam_badge": "Student Booklet · Final Exam",
            "progression": "Doorstroomtraject",
            "instruction_language": "Instructietaal",
            "lesson_structure": "Lesopbouw",
            "total_minutes": "Totale lestijd",
            "plenary_minutes": "Gezamenlijk deel",
            "independent_minutes": "Zelfstandig deel (portfolio)",
            "minutes": "minuten",
            "cefr_global_hdr": "Globale ERK-omschrijving",
            "cefr_cando_hdr": "ERK Can-Do doelen per vaardigheid",
            "skill": "Vaardigheid",
            "can_do": "Can-Do doel",
            "skill_names": {
                "listening": "Luisteren (Listening)",
                "reading": "Lezen (Reading)",
                "writing": "Schrijven (Writing)",
                "speaking": "Spreken (Speaking)",
                "interaction": "Gesprekken voeren (Interaction)",
            },
            "period_planning_hdr": "Periode- en moduleplanning",
            "period": "Periode",
            "weeks": "Weken",
            "focus": "Focus",
            "targets": "Portfolio-doelen",
            "portfolio_matrix_hdr": "Compleet Taalportfolio-overzicht",
            "num_col": "Nr.",
            "portfolio_item": "Portfolio-onderdeel",
            "category": "Categorie",
            "pass_rule": "Slaagregel",
            "ai_proof_policy": "AI-proof toetsbeleid",
            "progression_rules_hdr": "Doorstroom- en eindtoetsregels",
            "final_exam_overview_hdr": "Overzicht Afsluitende Toets (4 vaardigheden)",
            "format": "Afnamevorm",
            "student_name": "Naam student",
            "student_id": "Studentnummer",
            "class_prog": "Klas / Opleiding",
            "teacher": "Docent",
            "slb": "SLB'er",
            "start_date": "Startdatum",
            "target_level": "Doelniveau",
            "date": "Datum",
            "attempt": "Poging",
            "answer_prompt": "Answer",
            "pts": "pt",
            "ai_study_note": (
                "Practise independently and honestly. All summative writing tasks and book "
                "assessments are completed under in-class supervision without AI or translation tools."
            ),
            "part1_modules": "Part 1 — Core, Speaking & Writing Modules",
            "part2_vocab": "Part 2 — Vocabulary",
            "part2b_colloc": "Part 2B — Collocations",
            "part3_grammar": "Part 3 — Grammar",
            "part3b_enrichment": "Part 3B — Grammar Enrichment",
            "part4_erk": "Part 4 — CEFR (ERK) Skills Training",
            "part5_books": "Part 5 — Free Reading List & Book Assignments",
            "objectives": "Learning Objectives",
            "lesson": "Lesson",
            "theory": "Theory & Explanation",
            "nl_support": "Nederlandse ondersteuning",
            "nl_grammar_support": "Nederlandse grammatica-ondersteuning",
            "example_box": "Worked Example",
            "exercises": "Practice Exercises",
            "deepening_exercises": "Deepening Exercises",
            "assessment_overview": "Assessment Overview",
            "duration": "Duration",
            "word_range": "Word Range",
            "time_limit": "Time Limit",
            "weights": "Weighting",
            "audio_ref": "Self-Study Audio",
            "word_col": "Word",
            "pos_col": "PoS",
            "def_col": "Definition (EN)",
            "nl_col": "Translation (NL)",
            "example_col": "Example",
            "phrase_col": "Phrase",
            "cat_col": "Category",
            "meaning_col": "Meaning (EN)",
            "examples": "Examples",
            "common_mistakes": "Common Mistakes",
            "wrong_col": "Wrong",
            "right_col": "Correct",
            "why_col": "Why",
            "can_do_goal": "Can-Do Goal",
            "reading": "Reading",
            "listening": "Listening",
            "speaking": "Speaking",
            "writing": "Writing",
            "useful_phrases": "Useful Phrases",
            "self_check": "Self-Check Checklist",
            "reading_list_hdr": "Recommended Copyright-Free Reading List",
            "title_col": "Title",
            "author_col": "Author",
            "pages_col": "Approx. Pages",
            "genre_col": "Genre",
            "avail_col": "Availability",
            "eu_pd_note": (
                "Note on titles marked [Public Domain EU]: these works are in the public domain "
                "in the Netherlands and the EU (author died more than 70 years ago); copyright "
                "terms may differ outside the EU."
            ),
            "book_assignments_hdr": "Book Assignments",
            "oral_defence_note": "Mandatory 5-minute oral defence required for validity.",
            "tracker_hdr": "1. 10-Weken Voortgangs- & Aanwezigheidsregistratie",
            "week": "Week",
            "portfolio_focus": "Portfoliofocus",
            "initials": "Paraaf docent",
            "rules_callout_title": "Kernregels Taalportfolio & Doorstroom",
            "afvink_hdr": "2. Master Afvinkformulier Taalportfolio",
            "subcheck_hdr": "3. Onderdeel-checklists & Deeltoetsen",
            "att_cols": ["Pog. 1", "Pog. 2", "Pog. 3", "Pog. 4"],
            "passed_col": "Behaald (≥70%)",
            "date_init_col": "Datum / Paraaf",
            "final_summary_hdr": "4. Afsluitende Toets & Ondertekening",
            "eligibility": "Toelatingseisen Afsluitende Toets",
            "elig_weeks": "Minimaal 10 weken onderwijs op dit niveau afgerond",
            "elig_portfolio": "Alle portfolio-onderdelen behaald (≥ 70%)",
            "final_pct_col": "Eindscore % (≥40%)",
            "average_row": "Gemiddelde (≥ 70%)",
            "lowest_row": "Laagste vaardigheid (≥ 40%)",
            "decision_row": "Doorstroombesluit",
            "decision_opts": "[ ] Geslaagd — Doorstroom   [ ] Herkansing",
            "signatures_hdr": "Ondertekening",
            "role_col": "Rol",
            "name_sig_col": "Naam & Handtekening",
            "sig_student": "Student",
            "sig_teacher": "Docent / Assessor",
            "sig_slb": "SLB'er (optioneel)",
            "rubrics_hdr": "5. Volledige 100-Punten Beoordelingsrubrics",
            "criterion_col": "Criterium",
            "section_col": "Onderdeel",
            "max_col": "Max",
            "bands_col": "Niveaubeschrijvingen",
            "total_lbl": "Totaal",
            "pass_70": "Voldoende ≥ 70%",
            "rubric_meta": "Totaal: 100 punten (= 100%) · Cesuur ≥ 70%",
            "section_weights_lbl": "Weging per onderdeel",
            "exam_cover_part1": "Part 1 — Reading",
            "exam_cover_part2": "Part 2 — Listening",
            "exam_cover_part3": "Part 3 — Writing",
            "exam_cover_part4": "Part 4 — Speaking",
            "exam_include_all": "Make sure your text includes all of the following:",
            "exam_write_reminder": "Write your response on the provided answer sheet or in the supervised exam environment without AI or translation tools.",
            "exam_prep_time": "Preparation time",
            "exam_part1_pitch": "Part 1 — Prepared Pitch / Presentation",
            "exam_part2_qa": "Part 2 — Spontaneous Follow-up Q&A",
            "exam_part2_notice": (
                "After your pitch, the assessor will ask 3 to 4 spontaneous follow-up questions "
                "about your topic and related themes."
            ),
            "tracks_header": "Audio Recordings",
            "pass_rule_templates": {
                "multi_test": "Min. {req} of {tot} tests ≥ {pct}%",
                "multi_test_units": "{units} units + min. {req} of {tot} tests ≥ {pct}%",
                "five_micro_tests": "All 5 micro-tests ≥ {pct}%",
                "two_module_tests": "{units} units + 2 subtests (U1–5, U6–10) both ≥ {pct}%",
                "three_module_tests": "{units} units + 3 subtests (U1–4, U5–9, U10–14) all 3 ≥ {pct}%",
                "written_plus_oral_defence": "Written analysis ≥ {pct}% + MANDATORY 5-min oral defence",
                "checklist_and_test": "{n} topics + final test ≥ {pct}%",
                "unit_completion": "{units} units completed (≥ {pct}%)",
                "lessons": "{lessons} lessons + supervised test ≥ {pct}%",
                "fallback": "Rubric / assessment ≥ {pct}%",
            },
        }

    # Full English immersion: "en_only" (B2) & "en_academic" (C1)
    is_academic = mode == "en_academic"
    return {
        "is_en_student": True,
        "is_en_curriculum": True,
        "show_nl_support": False,
        "show_nl_vocab_col": False,
        "curriculum_lang": "en",
        "student_lang": "en",
        "assessment_lang": "en",
        "exam_lang": "en",
        "curriculum_title": "Curriculum Overview",
        "curriculum_badge": "Curriculum",
        "student_title": "Student Workbook",
        "student_badge": "Student Workbook",
        "assessment_title": "Assessment Booklet & Portfolio",
        "assessment_badge": "Assessment Booklet",
        "exam_title": "Final Exam",
        "exam_badge": "Student Booklet · Final Exam",
        "progression": "Progression Pathway",
        "instruction_language": "Language of Instruction",
        "lesson_structure": "Lesson Structure",
        "total_minutes": "Total Lesson Duration",
        "plenary_minutes": "Plenary Session",
        "independent_minutes": "Independent Portfolio Work",
        "minutes": "minutes",
        "cefr_global_hdr": "Global CEFR Level Descriptor",
        "cefr_cando_hdr": "CEFR Can-Do Descriptors by Skill",
        "skill": "Skill",
        "can_do": "Can-Do Descriptor",
        "skill_names": {
            "listening": "Listening",
            "reading": "Reading",
            "writing": "Writing",
            "speaking": "Speaking",
            "interaction": "Spoken Interaction",
        },
        "period_planning_hdr": "Period & Module Pacing Plan",
        "period": "Period",
        "weeks": "Weeks",
        "focus": "Focus",
        "targets": "Portfolio Targets",
        "portfolio_matrix_hdr": "Complete Language Portfolio Matrix",
        "num_col": "No.",
        "portfolio_item": "Portfolio Item",
        "category": "Category",
        "pass_rule": "Pass Requirement",
        "ai_proof_policy": "AI-Proof Assessment Policy",
        "progression_rules_hdr": "Progression & Final Exam Regulations",
        "final_exam_overview_hdr": "Final Exam Overview (Four Skills)",
        "format": "Format",
        "student_name": "Student Name",
        "student_id": "Student ID",
        "class_prog": "Class / Programme",
        "teacher": "Teacher",
        "slb": "Study Coach (SLB'er)",
        "start_date": "Start Date",
        "target_level": "Target Level",
        "date": "Date",
        "attempt": "Attempt",
        "answer_prompt": "Answer",
        "pts": "pt",
        "ai_study_note": (
            "Engage with every exercise independently and uphold academic integrity. All summative "
            "writing papers, in-class tests, and book assessments are completed under supervision "
            "without AI or translation tools."
            if is_academic
            else "Practise independently and honestly. All summative writing tasks, tests, and "
            "book assessments are completed under in-class supervision without AI or translation tools."
        ),
        "part1_modules": "Part 1 — Core, Speaking & Writing Modules",
        "part2_vocab": "Part 2 — Academic Vocabulary" if is_academic else "Part 2 — Vocabulary",
        "part2b_colloc": "Part 2B — Collocations (B2 & C1)",
        "part3_grammar": "Part 3 — Advanced Grammar" if is_academic else "Part 3 — Grammar",
        "part3b_enrichment": "Part 3B — Grammar Enrichment & Deepening",
        "part4_erk": "Part 4 — CEFR Skills Training",
        "part5_books": "Part 5 — Free Reading List & Book Assignments",
        "objectives": "Learning Objectives",
        "lesson": "Lesson",
        "theory": "Theory & Framework" if is_academic else "Theory & Explanation",
        "nl_support": "Additional Support",
        "nl_grammar_support": "Grammar Support",
        "example_box": "Exemplar" if is_academic else "Worked Example",
        "exercises": "Practice Exercises",
        "deepening_exercises": "Deepening Exercises",
        "assessment_overview": "Assessment Specification",
        "duration": "Duration",
        "word_range": "Word Range",
        "time_limit": "Time Limit",
        "weights": "Weighting",
        "audio_ref": "Self-Study Audio",
        "word_col": "Word",
        "pos_col": "PoS",
        "def_col": "Definition",
        "nl_col": "Translation (NL)",
        "example_col": "Example",
        "phrase_col": "Phrase",
        "cat_col": "Category",
        "meaning_col": "Meaning",
        "examples": "Examples",
        "common_mistakes": "Common Pitfalls & Errors" if is_academic else "Common Mistakes",
        "wrong_col": "Incorrect",
        "right_col": "Correct",
        "why_col": "Rationale",
        "can_do_goal": "Can-Do Goal",
        "reading": "Reading",
        "listening": "Listening",
        "speaking": "Speaking",
        "writing": "Writing",
        "useful_phrases": "Useful Phrases & Academic Discourse" if is_academic else "Useful Phrases",
        "self_check": "Self-Check Checklist",
        "reading_list_hdr": "Recommended Copyright-Free Reading List",
        "title_col": "Title",
        "author_col": "Author",
        "pages_col": "Approx. Pages",
        "genre_col": "Genre",
        "avail_col": "Availability",
        "eu_pd_note": (
            "Jurisdiction note for titles marked [Public Domain EU]: these works are in the public "
            "domain in the Netherlands and the European Union (life + 70 years); copyright terms "
            "may differ in non-EU jurisdictions."
        ),
        "book_assignments_hdr": "Book Assignments",
        "oral_defence_note": (
            "Mandatory 5-minute Oral Defence required for validity — written report alone cannot "
            "be awarded a passing mark without completing the live defence."
        ),
        "tracker_hdr": "1. 10-Week Minimum Duration Tracker",
        "week": "Week",
        "portfolio_focus": "Portfolio Focus",
        "initials": "Teacher Initials",
        "rules_callout_title": "Core Portfolio & Progression Regulations",
        "afvink_hdr": "2. Master Portfolio Checklist",
        "subcheck_hdr": "3. Item Sub-Checklists, Subtests & Weighting",
        "att_cols": ["Att. 1", "Att. 2", "Att. 3", "Att. 4"],
        "passed_col": "Passed (≥70%)",
        "date_init_col": "Date / Init.",
        "final_summary_hdr": "4. Final Exam Summary & Signatures",
        "eligibility": "Final Exam Eligibility Requirements",
        "elig_weeks": "Minimum 10 weeks completed at this level",
        "elig_portfolio": "All portfolio items passed (≥ 70%)",
        "final_pct_col": "Final % (≥40%)",
        "average_row": "Average (≥ 70%)",
        "lowest_row": "Lowest Skill (≥ 40%)",
        "decision_row": "Progression Decision",
        "decision_opts": "[ ] Pass — Promote to Next Level   [ ] Resit Required",
        "signatures_hdr": "Signatures",
        "role_col": "Role",
        "name_sig_col": "Name & Signature",
        "sig_student": "Student Signature",
        "sig_teacher": "Teacher Signature",
        "sig_slb": "Study Coach / SLB'er Confirmation (optional)",
        "rubrics_hdr": "5. Complete 100-Point Assessment Rubrics",
        "criterion_col": "Criterion",
        "section_col": "Section",
        "max_col": "Max",
        "bands_col": "Performance Bands",
        "total_lbl": "Total",
        "pass_70": "Pass ≥ 70%",
        "rubric_meta": "Total: 100 points (= 100%) · Pass ≥ 70%",
        "section_weights_lbl": "Section weights",
        "exam_cover_part1": "Part 1 — Reading",
        "exam_cover_part2": "Part 2 — Listening",
        "exam_cover_part3": "Part 3 — Writing",
        "exam_cover_part4": "Part 4 — Speaking",
        "exam_include_all": "Ensure your response addresses all of the following requirements:",
        "exam_write_reminder": (
            "Write your text on the provided answer sheet or in the supervised exam environment "
            "without AI or translation tools."
        ),
        "exam_prep_time": "Preparation time",
        "exam_part1_pitch": "Part 1 — Prepared Pitch / Standpoint",
        "exam_part2_qa": "Part 2 — Spontaneous Follow-up Discussion",
        "exam_part2_notice": (
            "Following your presentation, the assessor will ask spontaneous follow-up questions "
            "to explore your reasoning and perspective."
        ),
        "tracks_header": "Audio Recordings",
        "pass_rule_templates": {
            "multi_test": "≥ {req} of {tot} tests ≥ {pct}%",
            "multi_test_units": "{units} units + ≥ {req} of {tot} tests ≥ {pct}%",
            "five_micro_tests": "All 5 micro-tests ≥ {pct}%",
            "two_module_tests": "{units} units + 2 subtests (U1–5, U6–10) both ≥ {pct}%",
            "three_module_tests": "{units} units + 3 subtests (U1–4, U5–9, U10–14) all 3 ≥ {pct}%",
            "written_plus_oral_defence": "Written analysis ≥ {pct}% + MANDATORY 5-min oral defence",
            "checklist_and_test": "{n} topics + final test ≥ {pct}%",
            "unit_completion": "{units} units completed (≥ {pct}%)",
            "lessons": "{lessons} lessons + supervised test ≥ {pct}%",
            "fallback": "Rubric / assessment ≥ {pct}%",
        },
    }


def _iter_exercise_questions(
    exercises: list[dict[str, Any]] | None,
) -> list[tuple[str | None, str | None, list[dict[str, Any]]]]:
    """Normalise both flat ``Question[]`` and grouped ``Exercise[]`` blocks."""
    if not exercises:
        return []
    groups: list[tuple[str | None, str | None, list[dict[str, Any]]]] = []
    flat_buf: list[dict[str, Any]] = []

    def _flush_flat() -> None:
        if flat_buf:
            groups.append((None, None, list(flat_buf)))
            flat_buf.clear()

    for item in exercises:
        if not isinstance(item, dict):
            continue
        if isinstance(item.get("questions"), list):
            _flush_flat()
            groups.append(
                (
                    item.get("title"),
                    item.get("instructions"),
                    [q for q in item["questions"] if isinstance(q, dict)],
                )
            )
        else:
            flat_buf.append(item)

    _flush_flat()
    return groups


def _render_student_questions(
    questions: list[dict[str, Any]],
    start_num: int,
    labels: dict[str, Any],
) -> tuple[list[str], int]:
    """Render student-facing questions.

    ANTI-LEAKAGE GUARANTEE: Strictly reads ONLY ``prompt``, ``points``, ``type``,
    ``options``, and ``section_label``. NEVER accesses ``answer``,
    ``accepted_answers``, or ``explanation``.
    """
    out: list[str] = []
    num = start_num
    last_section: str | None = None
    ans_lbl = labels["answer_prompt"]
    pts_lbl = labels["pts"]

    for q in questions:
        sec_lbl = q.get("section_label")
        if sec_lbl and sec_lbl != last_section:
            out.append(f"#### {_escape_md_inline(sec_lbl)}\n")
            last_section = sec_lbl

        pts = q.get("points", 1)
        prompt = _escape_md_inline(str(q.get("prompt", "")).strip())
        qtype = q.get("type", "short_answer")
        options = q.get("options") or []

        out.append(f"**{num}. {prompt}** *({pts} {pts_lbl})*\n")
        if qtype in ("mcq", "true_false") and options:
            for opt in options:
                out.append(f"- {_escape_md_inline(opt)}")
        else:
            out.append(f"- *{ans_lbl}:* __________________________________________________")
        out.append("")
        num += 1

    return out, num


def _render_answer_key_table(
    questions: list[dict[str, Any]],
    start_num: int = 1,
    source_label_fn: Callable[[dict[str, Any]], str] | None = None,
) -> tuple[list[str], int]:
    """Render confidential answer key table — USED EXCLUSIVELY in 04_Docenten_en_Toetsmap."""
    out: list[str] = []
    if not questions:
        return out, start_num

    if source_label_fn is not None:
        out.append("| Nr. | Bron/Tekst | Antwoord | Ptn | Toelichting |")
        out.append("|---|---|---|---:|---|")
    else:
        out.append("| Nr. | Antwoord | Ptn | Toelichting |")
        out.append("|---|---|---:|---|")

    num = start_num
    for q in questions:
        ans = _escape_table_cell(q.get("answer", ""))
        accepted = q.get("accepted_answers") or []
        if accepted:
            acc_str = ", ".join(_escape_table_cell(a) for a in accepted)
            ans_cell = f"**{ans}** *(ook goed: {acc_str})*"
        else:
            ans_cell = f"**{ans}**"
        pts = q.get("points", 1)
        expl = _escape_table_cell(q.get("explanation", ""))
        if source_label_fn is not None:
            src = _escape_table_cell(source_label_fn(q))
            out.append(f"| {num} | {src} | {ans_cell} | {pts} | {expl} |")
        else:
            out.append(f"| {num} | {ans_cell} | {pts} | {expl} |")
        num += 1

    out.append("")
    return out, num


def _render_rubric_markdown(
    rubric: dict[str, Any],
    labels: dict[str, Any],
    heading_level: int = 3,
) -> list[str]:
    """Render a 100-point rubric table with optional section weights and descending bands."""
    hashes = "#" * heading_level
    out: list[str] = []
    title = _escape_md_inline(rubric.get("title", rubric.get("id", "Rubric")))
    linked = rubric.get("linked_item_id", "")
    criteria = rubric.get("criteria") or []

    out.append(f"{hashes} {title}\n")
    meta_parts = [labels["rubric_meta"]]
    if linked:
        meta_parts.insert(0, f"`{linked}`")

    # Compute distinct section totals when criteria use weighted sections
    section_totals: dict[str, int] = defaultdict(int)
    for crit in criteria:
        sec = str(crit.get("section", "general"))
        section_totals[sec] += int(crit.get("max_points", 0))
    has_sections = any(sec != "general" for sec in section_totals)

    if has_sections:
        sec_summary = " · ".join(
            f"{sec.title()} {pts}%" for sec, pts in section_totals.items()
        )
        meta_parts.append(f"{labels['section_weights_lbl']}: {sec_summary}")

    out.append(f"*{' · '.join(meta_parts)}*\n")

    if has_sections:
        out.append(
            f"| {labels['criterion_col']} | {labels['section_col']} | "
            f"{labels['max_col']} | {labels['bands_col']} |"
        )
        out.append("|---|---|---:|---|")
    else:
        out.append(
            f"| {labels['criterion_col']} | {labels['max_col']} | {labels['bands_col']} |"
        )
        out.append("|---|---:|---|")

    for crit in criteria:
        bands = sorted(
            crit.get("bands") or [],
            key=lambda b: int(b.get("points", 0)),
            reverse=True,
        )
        band_text = "<br/>".join(
            f"**{b['points']}p ({_escape_table_cell(b['label'])}):** "
            f"{_escape_table_cell(b['description'])}"
            for b in bands
        )
        cname = _escape_table_cell(crit.get("name", ""))
        max_pts = crit.get("max_points", 0)
        if has_sections:
            sec_cell = _escape_table_cell(str(crit.get("section", "general")).title())
            out.append(f"| **{cname}** | {sec_cell} | {max_pts} | {band_text} |")
        else:
            out.append(f"| **{cname}** | {max_pts} | {band_text} |")

    if has_sections:
        out.append(
            f"| **{labels['total_lbl']}** | | **___ / 100** | **{labels['pass_70']}** |"
        )
    else:
        out.append(f"| **{labels['total_lbl']}** | **___ / 100** | **{labels['pass_70']}** |")
    out.append("")
    return out


def _format_portfolio_rule(item: dict[str, Any], labels: dict[str, Any]) -> str:
    """Format dynamic pass rule from a ``curriculum_meta.json`` portfolio item."""
    atype = item.get("assessment_type", "")
    pct = item.get("pass_pct", 70)
    tpl = labels["pass_rule_templates"]
    is_en = labels["is_en_curriculum"]

    if atype == "multi_test":
        req = item.get("required_tests_passed", 2)
        tot = item.get("total_tests", 2)
        units = item.get("required_units")
        if units:
            base = tpl["multi_test_units"].format(units=units, req=req, tot=tot, pct=pct)
        else:
            base = tpl["multi_test"].format(req=req, tot=tot, pct=pct)
    elif atype == "five_micro_tests":
        base = tpl["five_micro_tests"].format(pct=pct)
    elif atype == "two_module_tests":
        base = tpl["two_module_tests"].format(units=item.get("required_units", 10), pct=pct)
    elif atype == "three_module_tests":
        base = tpl["three_module_tests"].format(units=item.get("required_units", 14), pct=pct)
    elif atype == "written_plus_oral_defence":
        base = tpl["written_plus_oral_defence"].format(pct=pct)
    elif atype == "checklist_and_test":
        base = tpl["checklist_and_test"].format(n=len(item.get("topics") or []), pct=pct)
    elif atype == "unit_completion":
        base = tpl["unit_completion"].format(units=item.get("required_units", 8), pct=pct)
    elif item.get("lessons"):
        base = tpl["lessons"].format(lessons=item["lessons"], pct=pct)
    else:
        base = tpl["fallback"].format(pct=pct)

    weights = item.get("weights")
    if isinstance(weights, dict) and weights:
        w_str = _format_weights_summary(weights, is_en=is_en)
        base = f"{base} ({w_str})"

    return base


def _index_tracks(level_data: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {
        t["id"]: t
        for t in (level_data.get("listening_tracks") or [])
        if isinstance(t, dict) and t.get("id")
    }


def _index_rubrics(level_data: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {
        r["id"]: r
        for r in (level_data.get("rubrics") or [])
        if isinstance(r, dict) and r.get("id")
    }


# ---------------------------------------------------------------------------
# 5 Level Deliverable Markdown Builders (Pure dict -> str)
# ---------------------------------------------------------------------------


def _collect_level_ai_policies(
    level_data: dict[str, Any],
    level_id: str,
) -> dict[str, str]:
    """Collect English AI-proof policy strings from ``level_data`` indexed by portfolio_item_id."""
    buckets: dict[str, list[str]] = defaultdict(list)

    def _add(item_id: str | None, policy: Any) -> None:
        if not item_id or not policy:
            return
        text = str(policy).strip()
        if text and text not in buckets[item_id]:
            buckets[item_id].append(text)

    for mod in level_data.get("modules") or []:
        if isinstance(mod, dict):
            _add(mod.get("id"), mod.get("ai_policy"))
    for vt in level_data.get("vocabulary_tests") or []:
        if isinstance(vt, dict) and level_id:
            _add(f"{level_id}_vocab", vt.get("ai_policy"))
    for cm in level_data.get("collocation_modules") or []:
        if isinstance(cm, dict):
            ctest = cm.get("test")
            if isinstance(ctest, dict):
                _add(cm.get("portfolio_item_id"), ctest.get("ai_policy"))
    for gt in level_data.get("grammar_tests") or []:
        if isinstance(gt, dict):
            _add(gt.get("portfolio_item_id"), gt.get("ai_policy"))
    for st in level_data.get("erk_subtests") or []:
        if isinstance(st, dict) and level_id:
            _add(f"{level_id}_skills", st.get("ai_policy"))
    for book in level_data.get("book_assignments") or []:
        if isinstance(book, dict):
            _add(book.get("id"), book.get("ai_policy"))

    result = {item_id: "; ".join(vals) for item_id, vals in buckets.items() if vals}
    if level_id and f"{level_id}_skills" not in result:
        result[f"{level_id}_skills"] = (
            "Supervised practice and skills assessments preparing for the Final Exam."
        )
    return result


def _get_final_exam_skill_rows(
    level_data: dict[str, Any],
    meta_level: dict[str, Any],
    labels: dict[str, Any],
    cefr: str,
) -> list[tuple[str, str]]:
    """Return ``(skill_label, format_summary)`` rows for Final Exam overview tables.

    When ``labels["is_en_curriculum"]`` is ``True`` (B2 & C1), derives non-confidential
    English labels and format summaries from ``level_data["final_test"]`` rather than
    Dutch ``curriculum_meta.json`` strings.
    """
    if not labels["is_en_curriculum"]:
        return [
            (str(sk.get("name", sk.get("id", ""))), str(sk.get("format", "")))
            for sk in (meta_level.get("final_test_skills") or [])
        ]

    ft = level_data.get("final_test") or {}
    ft_r = ft.get("reading") or {}
    ft_l = ft.get("listening") or {}
    ft_w = ft.get("writing") or {}
    ft_s = ft.get("speaking") or {}

    r_dur = ft_r.get("duration_minutes")
    r_fmt = (
        f"Supervised reading comprehension exam ({r_dur} min)"
        if r_dur
        else "Supervised reading comprehension exam"
    )

    l_dur = ft_l.get("duration_minutes")
    l_fmt = (
        f"Supervised listening exam with original MP3 audio ({l_dur} min)"
        if l_dur
        else "Supervised listening exam with original MP3 audio"
    )

    w_bits: list[str] = []
    if ft_w.get("word_range"):
        w_bits.append(str(ft_w["word_range"]))
    if ft_w.get("duration_minutes"):
        w_bits.append(f"{ft_w['duration_minutes']} min")
    w_fmt = (
        f"Supervised in-class writing task ({', '.join(w_bits)})"
        if w_bits
        else "Supervised in-class writing task"
    )

    s_base = str(
        ft_s.get("format") or "Live speaking presentation & spontaneous Q&A"
    ).strip().rstrip(".")
    s_bits: list[str] = []
    if ft_s.get("duration_minutes"):
        s_bits.append(f"{ft_s['duration_minutes']} min")
    if ft_s.get("preparation_minutes") is not None:
        s_bits.append(f"{ft_s['preparation_minutes']} min preparation")
    s_fmt = f"{s_base} ({'; '.join(s_bits)})" if s_bits else s_base

    return [
        (f"Reading {cefr}", r_fmt),
        (f"Listening {cefr}", l_fmt),
        (f"Writing {cefr}", w_fmt),
        (f"Speaking {cefr}", s_fmt),
    ]


def level_curriculum_markdown(
    level_data: dict[str, Any],
    meta_level: dict[str, Any],
    global_rules: dict[str, Any],
) -> str:
    """Deliverable 1: ``{CEFR}_01_Curriculum_Overzicht``."""
    mode = level_data.get("instruction_language_mode", "en_with_nl_grammar")
    labels = _get_labels(mode)
    level_id = str(level_data.get("level_id") or meta_level.get("id") or "")
    cefr = level_data.get("cefr_code", meta_level.get("code", ""))
    name = level_data.get("name", meta_level.get("name", ""))
    prog = level_data.get("progression_label", meta_level.get("progression_label", ""))
    overview = level_data.get("curriculum_overview") or {}
    ls = level_data.get("lesson_structure") or meta_level.get("lesson_structure") or {}

    portfolio_items = meta_level.get("portfolio_items") or []
    item_title_by_id = {p["id"]: p["title"] for p in portfolio_items if isinstance(p, dict)}

    # Index English AI policies from level_data for full-English immersion on B2/C1
    ai_policy_by_id = _collect_level_ai_policies(level_data, level_id)

    out: list[str] = []
    out.append(
        f"# {labels['curriculum_title']} — {_escape_md_inline(cefr)} ({_escape_md_inline(name)})\n"
    )
    out.append(
        f"> **{labels['progression']}:** {_escape_md_inline(prog)}  \n"
        f"> **{labels['instruction_language']}:** "
        f"{_escape_md_inline(level_data.get('instruction_language_note', ''))}\n"
    )

    intro_md = overview.get("intro_md", "").strip()
    if intro_md:
        out.append(f"{intro_md}\n")

    # Lesson structure + global CEFR summary
    out.append(f"## 1. {labels['lesson_structure']} & {labels['cefr_global_hdr']}\n")
    out.append(f"| {labels['lesson_structure']} | {labels['duration']} |\n|---|---:|")
    out.append(f"| **{labels['total_minutes']}** | {ls.get('total_minutes', 90)} {labels['minutes']} |")
    out.append(f"| {labels['plenary_minutes']} | {ls.get('plenary_minutes', 45)} {labels['minutes']} |")
    out.append(
        f"| {labels['independent_minutes']} | {ls.get('independent_minutes', 45)} {labels['minutes']} |\n"
    )

    if labels["is_en_curriculum"]:
        cefr_global = _EN_CEFR_GLOBAL.get(cefr, meta_level.get("cefr_global", ""))
    else:
        cefr_global = meta_level.get("cefr_global", "")
    if cefr_global:
        out.append(f"> **{labels['cefr_global_hdr']} ({cefr}):** {_escape_md_inline(cefr_global)}\n")

    # CEFR Can-Do table
    can_do = overview.get("cefr_can_do") or {}
    if can_do:
        out.append(f"## 2. {labels['cefr_cando_hdr']}\n")
        out.append(f"| {labels['skill']} | {labels['can_do']} |\n|---|---|")
        for sk in ("listening", "reading", "writing", "speaking", "interaction"):
            if sk in can_do:
                sk_lbl = labels["skill_names"].get(sk, sk.title())
                out.append(f"| **{sk_lbl}** | {_escape_table_cell(can_do[sk])} |")
        out.append("")

    # Period & module pacing table
    planning = overview.get("period_planning") or []
    if planning:
        out.append(f"## 3. {labels['period_planning_hdr']}\n")
        out.append(
            f"| {labels['period']} | {labels['weeks']} | {labels['focus']} | {labels['targets']} |\n"
            "|---|---|---|---|"
        )
        for row in planning:
            p_num = row.get("period", "")
            mod_lbl = row.get("modules_label")
            p_cell = f"P{p_num} ({mod_lbl})" if mod_lbl else f"P{p_num}"
            targets = [
                item_title_by_id.get(tid, tid) for tid in (row.get("portfolio_targets") or [])
            ]
            targets_str = "<br/>".join(_escape_table_cell(t) for t in targets)
            out.append(
                f"| **{_escape_table_cell(p_cell)}** | {_escape_table_cell(row.get('weeks', ''))} | "
                f"{_escape_table_cell(row.get('focus', ''))} | {targets_str} |"
            )
        out.append("")

    # Complete Portfolio Matrix
    out.append(f"## 4. {labels['portfolio_matrix_hdr']}\n")
    out.append(
        f"| {labels['num_col']} | {labels['portfolio_item']} | {labels['category']} | "
        f"{labels['pass_rule']} | {labels['ai_proof_policy']} |\n"
        "|---:|---|---|---|---|"
    )
    for idx, item in enumerate(portfolio_items, 1):
        rule_str = _format_portfolio_rule(item, labels)
        if labels["is_en_curriculum"] and item["id"] in ai_policy_by_id:
            ai_policy = ai_policy_by_id[item["id"]]
        else:
            ai_policy = item.get("ai_proof", "")
        out.append(
            f"| {idx} | **{_escape_table_cell(item.get('title', item['id']))}** | "
            f"{_escape_table_cell(item.get('category', ''))} | "
            f"{_escape_table_cell(rule_str)} | {_escape_table_cell(ai_policy)} |"
        )
    out.append("")

    # Progression & Final Exam Rules
    min_w = global_rules.get("min_weeks_on_level", 10)
    port_pct = global_rules.get("portfolio_pass_pct", 70)
    max_att = global_rules.get("max_test_attempts", 4)
    avg_pct = global_rules.get("final_test_avg_pass_pct", 70)
    min_sk = global_rules.get("final_test_min_skill_pct", 40)

    out.append(f"## 5. {labels['progression_rules_hdr']}\n")
    if labels["is_en_curriculum"]:
        out.append(f"- **Minimum duration on level:** {min_w} weeks before requesting the Final Exam.")
        out.append(f"- **Portfolio pass threshold:** ≥ {port_pct}% for every required portfolio item (maximum {max_att} attempts per item).")
        out.append(f"- **Final Exam pass rule:** Mean score ≥ {avg_pct}% across all four skills, with **no individual skill below {min_sk}%** (inclusive floor ≥ {min_sk}%).")
    else:
        out.append(f"- **Minimale verblijfsduur op niveau:** {min_w} weken voordat de Afsluitende Toets kan worden aangevraagd.")
        out.append(f"- **Portfoliocesuur:** ≥ {port_pct}% voor ieder verplicht portfolio-onderdeel (maximaal {max_att} pogingen per onderdeel).")
        out.append(f"- **Afsluitende Toets:** Gemiddeld ≥ {avg_pct}% over alle vier vaardigheden, waarbij **geen enkele vaardigheid lager mag zijn dan {min_sk}%** (ondergrens ≥ {min_sk}%).")
    out.append("")

    final_skill_rows = _get_final_exam_skill_rows(level_data, meta_level, labels, cefr)
    if final_skill_rows:
        out.append(f"### {labels['final_exam_overview_hdr']}\n")
        out.append(f"| {labels['skill']} | {labels['format']} |\n|---|---|")
        for sk_name, sk_fmt in final_skill_rows:
            out.append(
                f"| **{_escape_table_cell(sk_name)}** | {_escape_table_cell(sk_fmt)} |"
            )
        out.append("")

    return "\n".join(out)


def level_student_workbook_markdown(
    level_data: dict[str, Any],
    meta_level: dict[str, Any],
) -> str:
    """Deliverable 2: ``{CEFR}_02_Studentenbundel``.

    STRICT ANTI-LEAKAGE: Never accesses answer keys, accepted_answers, explanations,
    listening transcripts, summative tests, teacher instructions/guides, book question
    banks, or any part of ``final_test``.
    """
    mode = level_data.get("instruction_language_mode", "en_with_nl_grammar")
    labels = _get_labels(mode)
    cefr = level_data.get("cefr_code", meta_level.get("code", ""))
    name = level_data.get("name", meta_level.get("name", ""))
    prog = level_data.get("progression_label", meta_level.get("progression_label", ""))
    tracks_by_id = _index_tracks(level_data)

    out: list[str] = []
    out.append(
        f"# {labels['student_title']} — {_escape_md_inline(cefr)} ({_escape_md_inline(name)})\n"
    )
    out.append(
        f"> **{labels['progression']}:** {_escape_md_inline(prog)}  \n"
        f"> **{labels['instruction_language']}:** "
        f"{_escape_md_inline(level_data.get('instruction_language_note', ''))}  \n"
        f"> {labels['ai_study_note']}\n"
    )
    out.append(
        f"| {labels['student_name']} | {labels['student_id']} | {labels['class_prog']} | {labels['teacher']} |\n"
        "|---|---|---|---|\n"
        "| | | | |\n"
    )

    # Part 1 — Core, Speaking & Writing Modules
    out.append(f"## {labels['part1_modules']}\n")
    for mod in level_data.get("modules") or []:
        out.append(f"### {_escape_md_inline(mod['name'])}\n")
        out.append(
            f"> **{labels['period']}:** P{mod.get('period', '')} · "
            f"**{labels['weeks']}:** {mod.get('weeks', '')} · "
            f"**{labels['ai_proof_policy']}:** {_escape_md_inline(mod.get('ai_policy', ''))}\n"
        )
        for lesson in mod.get("lessons") or []:
            out.append(
                f"#### {labels['lesson']} {lesson.get('lesson_number', '')}: "
                f"{_escape_md_inline(lesson.get('title', ''))}\n"
            )
            objectives = lesson.get("objectives") or []
            if objectives:
                out.append(f"**{labels['objectives']}:**\n")
                for obj in objectives:
                    out.append(f"- {_escape_md_inline(obj)}")
                out.append("")
            theory_md = (lesson.get("theory_md") or "").strip()
            if theory_md:
                out.append(f"{theory_md}\n")
            if labels["show_nl_support"] and lesson.get("theory_nl_support_md"):
                out.append(
                    _render_nl_support_block(str(lesson["theory_nl_support_md"]), labels["nl_support"])
                )
            if lesson.get("model_example_md"):
                out.append(f"**{labels['example_box']}:**\n")
                out.append(_format_blockquote(str(lesson["model_example_md"])))
            ex_groups = _iter_exercise_questions(lesson.get("exercises"))
            if ex_groups:
                out.append(f"**{labels['exercises']}:**\n")
                q_num = 1
                for g_title, g_instr, qs in ex_groups:
                    if g_title:
                        out.append(f"*{_escape_md_inline(g_title)}*\n")
                    if g_instr:
                        out.append(f"{_escape_md_inline(g_instr)}\n")
                    q_lines, q_num = _render_student_questions(qs, q_num, labels)
                    out.extend(q_lines)

        # Student-safe assessment overview ONLY (NEVER teacher_instructions_md or assessment.questions!)
        assess = mod.get("assessment")
        if isinstance(assess, dict):
            out.append(
                f"#### {labels['assessment_overview']}: {_escape_md_inline(assess.get('title', ''))}\n"
            )
            meta_bits = [f"**{labels['duration']}:** {assess.get('duration_minutes', '')} min"]
            if assess.get("word_range"):
                meta_bits.append(f"**{labels['word_range']}:** {_escape_md_inline(assess['word_range'])}")
            if assess.get("time_limit_desc"):
                meta_bits.append(f"**{labels['time_limit']}:** {_escape_md_inline(assess['time_limit_desc'])}")
            if assess.get("weights"):
                w_str = _format_weights_summary(assess["weights"], is_en=labels["is_en_student"])
                meta_bits.append(f"**{labels['weights']}:** {w_str}")
            tid = assess.get("audio_track_id")
            if tid and tid in tracks_by_id and tracks_by_id[tid].get("student_self_study") is True:
                tr = tracks_by_id[tid]
                meta_bits.append(
                    f"**{labels['audio_ref']}:** {_escape_md_inline(tr.get('title', ''))} "
                    f"(`{tr.get('audio_filename', '')}`)"
                )
            out.append("> " + " · ".join(meta_bits) + "\n")
            if assess.get("student_instructions_md"):
                out.append(f"{assess['student_instructions_md'].strip()}\n")

    # Part 2 — Vocabulary Units (NEVER vocabulary_tests!)
    vocab_units = level_data.get("vocabulary_units") or []
    if vocab_units:
        out.append('<div class="page-break"></div>\n')
        out.append(f"## {labels['part2_vocab']}\n")
        by_part: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for vu in vocab_units:
            by_part[str(vu.get("part", "Part 1"))].append(vu)

        for part_name, units in by_part.items():
            out.append(f"### {_escape_md_inline(part_name)}\n")
            for vu in units:
                out.append(
                    f"#### Unit {vu.get('unit_number', '')}: {_escape_md_inline(vu.get('theme', ''))}\n"
                )
                if labels["show_nl_vocab_col"]:
                    out.append(
                        f"| {labels['word_col']} | {labels['pos_col']} | {labels['def_col']} | "
                        f"{labels['nl_col']} | {labels['example_col']} |"
                    )
                    out.append("|---|---|---|---|---|")
                    for w in vu.get("words") or []:
                        out.append(
                            f"| **{_escape_table_cell(w.get('word', ''))}** | "
                            f"{_escape_table_cell(w.get('pos', ''))} | "
                            f"{_escape_table_cell(w.get('definition_en', ''))} | "
                            f"{_escape_table_cell(w.get('translation_nl', ''))} | "
                            f"{_escape_table_cell(w.get('example', ''))} |"
                        )
                else:
                    out.append(
                        f"| {labels['word_col']} | {labels['pos_col']} | {labels['def_col']} | "
                        f"{labels['example_col']} |"
                    )
                    out.append("|---|---|---|---|")
                    for w in vu.get("words") or []:
                        out.append(
                            f"| **{_escape_table_cell(w.get('word', ''))}** | "
                            f"{_escape_table_cell(w.get('pos', ''))} | "
                            f"{_escape_table_cell(w.get('definition_en', ''))} | "
                            f"{_escape_table_cell(w.get('example', ''))} |"
                        )
                out.append("")
                ex_groups = _iter_exercise_questions(vu.get("exercises"))
                if ex_groups:
                    out.append(f"**{labels['exercises']} — Unit {vu.get('unit_number', '')}:**\n")
                    q_num = 1
                    for g_title, g_instr, qs in ex_groups:
                        if g_title:
                            out.append(f"*{_escape_md_inline(g_title)}*\n")
                        if g_instr:
                            out.append(f"{_escape_md_inline(g_instr)}\n")
                        q_lines, q_num = _render_student_questions(qs, q_num, labels)
                        out.extend(q_lines)

    # Part 2B — Collocations (C1; NEVER module["test"]!)
    colloc_mods = level_data.get("collocation_modules") or []
    if colloc_mods:
        out.append('<div class="page-break"></div>\n')
        out.append(f"## {labels['part2b_colloc']}\n")
        for cmod in colloc_mods:
            out.append(
                f"### {_escape_md_inline(cmod.get('title', ''))} "
                f"({_escape_md_inline(cmod.get('track', ''))})\n"
            )
            for cl in cmod.get("lessons") or []:
                out.append(
                    f"#### {labels['lesson']} {cl.get('lesson_number', '')}: "
                    f"{_escape_md_inline(cl.get('title', ''))}\n"
                )
                out.append(
                    f"| {labels['phrase_col']} | {labels['cat_col']} | "
                    f"{labels['meaning_col']} | {labels['example_col']} |"
                )
                out.append("|---|---|---|---|")
                for col in cl.get("collocations") or []:
                    meaning = col.get("meaning_en") or col.get("meaning", "")
                    out.append(
                        f"| **{_escape_table_cell(col.get('phrase', ''))}** | "
                        f"{_escape_table_cell(col.get('category', ''))} | "
                        f"{_escape_table_cell(meaning)} | "
                        f"{_escape_table_cell(col.get('example', ''))} |"
                    )
                out.append("")
                ex_groups = _iter_exercise_questions(cl.get("exercises"))
                if ex_groups:
                    out.append(f"**{labels['exercises']}:**\n")
                    q_num = 1
                    for g_title, g_instr, qs in ex_groups:
                        if g_title:
                            out.append(f"*{_escape_md_inline(g_title)}*\n")
                        if g_instr:
                            out.append(f"{_escape_md_inline(g_instr)}\n")
                        q_lines, q_num = _render_student_questions(qs, q_num, labels)
                        out.extend(q_lines)

    # Part 3 — Grammar Units (NEVER grammar_tests!)
    def _append_grammar_section(units_list: list[dict[str, Any]], section_title: str) -> None:
        out.append('<div class="page-break"></div>\n')
        out.append(f"## {section_title}\n")
        by_part_g: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for gu in units_list:
            by_part_g[str(gu.get("part", "Part 1"))].append(gu)
        for part_name, gunits in by_part_g.items():
            out.append(f"### {_escape_md_inline(part_name)}\n")
            for gu in gunits:
                out.append(f"#### {_escape_md_inline(gu.get('topic', ''))}\n")
                if gu.get("explanation_en_md"):
                    out.append(f"{str(gu['explanation_en_md']).strip()}\n")
                if labels["show_nl_support"] and gu.get("explanation_nl_md"):
                    out.append(
                        _render_nl_support_block(
                            str(gu["explanation_nl_md"]), labels["nl_grammar_support"]
                        )
                    )
                examples = gu.get("examples") or []
                if examples:
                    out.append(f"**{labels['examples']}:**\n")
                    for ex in examples:
                        out.append(f"- {_escape_md_inline(ex)}")
                    out.append("")
                mistakes = gu.get("common_mistakes") or []
                if mistakes:
                    out.append(f"**{labels['common_mistakes']}:**\n")
                    out.append(
                        f"| {labels['wrong_col']} | {labels['right_col']} | {labels['why_col']} |"
                    )
                    out.append("|---|---|---|")
                    for cm in mistakes:
                        right_val = cm.get("right") or cm.get("correct", "")
                        out.append(
                            f"| {_escape_table_cell(cm.get('wrong', ''))} | "
                            f"**{_escape_table_cell(right_val)}** | "
                            f"{_escape_table_cell(cm.get('why', ''))} |"
                        )
                    out.append("")
                ex_groups = _iter_exercise_questions(gu.get("exercises"))
                if ex_groups:
                    out.append(f"**{labels['exercises']}:**\n")
                    q_num = 1
                    for g_title, g_instr, qs in ex_groups:
                        if g_title:
                            out.append(f"*{_escape_md_inline(g_title)}*\n")
                        if g_instr:
                            out.append(f"{_escape_md_inline(g_instr)}\n")
                        q_lines, q_num = _render_student_questions(qs, q_num, labels)
                        out.extend(q_lines)
                deep_groups = _iter_exercise_questions(gu.get("deepening_exercises"))
                if deep_groups:
                    out.append(f"**{labels['deepening_exercises']}:**\n")
                    q_num = 1
                    for g_title, g_instr, qs in deep_groups:
                        if g_title:
                            out.append(f"*{_escape_md_inline(g_title)}*\n")
                        if g_instr:
                            out.append(f"{_escape_md_inline(g_instr)}\n")
                        q_lines, q_num = _render_student_questions(qs, q_num, labels)
                        out.extend(q_lines)

    grammar_units = level_data.get("grammar_units") or []
    if grammar_units:
        _append_grammar_section(grammar_units, labels["part3_grammar"])

    enrichment_units = level_data.get("grammar_enrichment_units") or []
    if enrichment_units:
        _append_grammar_section(enrichment_units, labels["part3b_enrichment"])

    # Part 4 — ERK Skills Training (NEVER erk_subtests or listening dialogue!)
    erk_units = level_data.get("erk_units") or []
    if erk_units:
        out.append('<div class="page-break"></div>\n')
        out.append(f"## {labels['part4_erk']}\n")
        for eu in erk_units:
            out.append(
                f"### Unit {eu.get('unit_number', '')}: {_escape_md_inline(eu.get('title', ''))} "
                f"*({_escape_md_inline(eu.get('theme', ''))})*\n"
            )
            out.append(f"> **{labels['can_do_goal']}:** {_escape_md_inline(eu.get('can_do_goal', ''))}\n")

            # Reading
            rd = eu.get("reading") or {}
            if rd:
                out.append(
                    f"#### {labels['reading']} — {_escape_md_inline(rd.get('title', ''))} "
                    f"*({_escape_md_inline(rd.get('source_type', ''))})*\n"
                )
                if rd.get("text"):
                    out.append(_format_blockquote(_escape_md_inline(str(rd["text"]))))
                q_lines, _ = _render_student_questions(rd.get("questions") or [], 1, labels)
                out.extend(q_lines)

            # Listening (title + filename + instructions + student questions ONLY — NEVER dialogue!)
            ls_sec = eu.get("listening") or {}
            if ls_sec:
                tid = ls_sec.get("audio_track_id", "")
                tr = tracks_by_id.get(tid) or {}
                tr_title = _escape_md_inline(tr.get("title") or tid)
                tr_file = tr.get("audio_filename")
                file_suffix = f" (`{tr_file}`)" if tr_file else ""
                out.append(f"#### {labels['listening']} — {tr_title}{file_suffix}\n")
                if ls_sec.get("instructions"):
                    out.append(f"{_escape_md_inline(ls_sec['instructions'])}\n")
                q_lines, _ = _render_student_questions(ls_sec.get("questions") or [], 1, labels)
                out.extend(q_lines)

            # Speaking
            sp = eu.get("speaking") or {}
            if sp:
                out.append(
                    f"#### {labels['speaking']} *({_escape_md_inline(sp.get('task_format', ''))})*\n"
                )
                if sp.get("prompt_md"):
                    out.append(f"{str(sp['prompt_md']).strip()}\n")
                phrases = sp.get("useful_phrases") or []
                if phrases:
                    out.append(f"**{labels['useful_phrases']}:**\n")
                    for ph in phrases:
                        out.append(f"- {_escape_md_inline(ph)}")
                    out.append("")

            # Writing
            wr = eu.get("writing") or {}
            if wr:
                out.append(
                    f"#### {labels['writing']} *({_escape_md_inline(wr.get('word_range', ''))})*\n"
                )
                if wr.get("prompt_md"):
                    out.append(f"{str(wr['prompt_md']).strip()}\n")
                checklist = wr.get("model_checklist") or []
                if checklist:
                    out.append(f"**{labels['self_check']}:**\n")
                    for chk in checklist:
                        out.append(f"- [ ] {_escape_md_inline(chk)}")
                    out.append("")

    # Part 5 — Free Reading List & Book Assignments (NEVER teacher_guide_md or universal_questions!)
    reading_list = level_data.get("reading_list") or []
    book_assignments = level_data.get("book_assignments") or []
    if reading_list or book_assignments:
        out.append('<div class="page-break"></div>\n')
        out.append(f"## {labels['part5_books']}\n")

        if reading_list:
            out.append(f"### {labels['reading_list_hdr']}\n")
            out.append(
                f"| {labels['title_col']} | {labels['author_col']} | {labels['pages_col']} | "
                f"{labels['genre_col']} | {labels['avail_col']} |"
            )
            out.append("|---|---|---:|---|---|")
            has_eu_only_pd = False
            for bk in reading_list:
                pd_eu = bool(bk.get("public_domain_eu"))
                pd_global = bool(bk.get("public_domain_global"))
                if pd_global:
                    pd_tag = "<br/>*[Public Domain]*" if labels["is_en_student"] else "<br/>*[Publiek domein]*"
                elif pd_eu:
                    has_eu_only_pd = True
                    pd_tag = (
                        "<br/>*[Public Domain EU]*"
                        if labels["is_en_student"]
                        else "<br/>*[Publiek domein EU]*"
                    )
                else:
                    pd_tag = ""
                title_cell = _escape_table_cell(bk.get("title", ""))
                if len(title_cell) <= 22:
                    title_cell = title_cell.replace(" ", "\u00a0")
                out.append(
                    f"| **{title_cell}**{pd_tag} | "
                    f"{_escape_table_cell(bk.get('author', ''))} | "
                    f"{_escape_table_cell(bk.get('approx_pages', ''))} | "
                    f"{_escape_table_cell(bk.get('genre', ''))} | "
                    f"{_escape_table_cell(bk.get('availability_note', ''))} |"
                )
            out.append("")
            if has_eu_only_pd:
                out.append(f"> {labels['eu_pd_note']}\n")

        if book_assignments:
            out.append(f"### {labels['book_assignments_hdr']}\n")
            for ba in book_assignments:
                out.append(f"#### {_escape_md_inline(ba.get('title', ''))}\n")
                meta_bits = [
                    f"**{labels['ai_proof_policy']}:** {_escape_md_inline(ba.get('ai_policy', ''))}"
                ]
                if ba.get("weights"):
                    w_str = _format_weights_summary(ba["weights"], is_en=labels["is_en_student"])
                    meta_bits.append(f"**{labels['weights']}:** {w_str}")
                if ba.get("requires_oral_defence"):
                    meta_bits.append(f"**{labels['oral_defence_note']}**")
                out.append("> " + "  \n> ".join(meta_bits) + "\n")
                if ba.get("student_instructions_md"):
                    out.append(f"{str(ba['student_instructions_md']).strip()}\n")

    return "\n".join(out)


def level_assessment_booklet_markdown(
    level_data: dict[str, Any],
    meta_level: dict[str, Any],
    global_rules: dict[str, Any],
) -> str:
    """Deliverable 3: ``{CEFR}_03_Beoordelingsboekje``.

    Includes 10-week tracker, complete dynamically generated Afvinkformulier for
    all portfolio items (covering all 32 items across A2–C1), Attempts 1–4,
    Final Exam 4-skill summary, Student/Teacher/SLB signatures, and ALL 100p rubrics.
    """
    mode = level_data.get("instruction_language_mode", "en_with_nl_grammar")
    labels = _get_labels(mode)
    is_en = labels["is_en_curriculum"]
    cefr = level_data.get("cefr_code", meta_level.get("code", ""))
    name = level_data.get("name", meta_level.get("name", ""))
    prog = level_data.get("progression_label", meta_level.get("progression_label", ""))

    min_w = int(global_rules.get("min_weeks_on_level", 10))
    port_pct = int(global_rules.get("portfolio_pass_pct", 70))
    max_att = int(global_rules.get("max_test_attempts", 4))
    avg_pct = int(global_rules.get("final_test_avg_pass_pct", 70))
    min_sk = int(global_rules.get("final_test_min_skill_pct", 40))
    a1, a2, a3, a4 = labels["att_cols"]

    out: list[str] = []
    out.append(
        f"# {labels['assessment_title']} — {_escape_md_inline(cefr)} ({_escape_md_inline(name)})\n"
    )

    # Student & Level Metadata Table
    cefr_cell = _escape_table_cell(cefr)
    name_cell = _escape_table_cell(name)
    prog_cell = _escape_table_cell(prog)
    out.append(
        f"| {labels['student_name']} | | {labels['student_id']} | |\n"
        "|---|---|---|---|\n"
        f"| **{labels['class_prog']}** | | **{labels['teacher']}** | |\n"
        f"| **{labels['slb']}** | | **{labels['start_date']}** | |\n"
        f"| **{labels['target_level']}** | **{cefr_cell} — {name_cell} ({prog_cell})** | **{labels['progression']}** | {prog_cell} |\n"
    )

    # Core Rules Callout
    if is_en:
        out.append(
            f"> **{labels['rules_callout_title']}**  \n"
            f"> • Minimum **{min_w} weeks** on level before Final Exam eligibility.  \n"
            f"> • Every portfolio item requires **≥ {port_pct}%** (maximum **{max_att} attempts** per item).  \n"
            f"> • Final Exam (4 skills): **≥ {avg_pct}%** average AND **≥ {min_sk}%** inclusive floor per skill.\n"
        )
    else:
        out.append(
            f"> **{labels['rules_callout_title']}**  \n"
            f"> • Minimaal **{min_w} weken** op niveau voordat de Afsluitende Toets mag worden aangevraagd.  \n"
            f"> • Elk portfolio-onderdeel vereist **≥ {port_pct}%** (maximaal **{max_att} pogingen** per onderdeel).  \n"
            f"> • Afsluitende Toets (4 vaardigheden): gemiddeld **≥ {avg_pct}%** én minimaal **≥ {min_sk}%** per vaardigheid.\n"
        )

    # 1. 10-Week Minimum Duration Tracker
    out.append(f"## {labels['tracker_hdr']}\n")
    out.append(
        f"| {labels['week']} | {labels['date']} | {labels['portfolio_focus']} | {labels['initials']} |\n"
        "|---|---|---|---|"
    )
    for wk in range(1, min_w + 1):
        out.append(f"| **{labels['week']} {wk}** | | | |")
    out.append("")

    # 2. Master Portfolio Afvinkformulier
    portfolio_items = meta_level.get("portfolio_items") or []
    out.append(f"## {labels['afvink_hdr']}\n")
    out.append(
        f"| {labels['num_col']} | {labels['portfolio_item']} | {labels['pass_rule']} | "
        f"{a1} | {a2} | {a3} | {a4} | {labels['passed_col']} | {labels['date_init_col']} |"
    )
    out.append("|---:|---|---|---|---|---|---|---|---|")
    for idx, item in enumerate(portfolio_items, 1):
        rule = _format_portfolio_rule(item, labels)
        out.append(
            f"| {idx} | **{_escape_table_cell(item.get('title', item['id']))}** | "
            f"{_escape_table_cell(rule)} | | | | | [ ] | |"
        )
    out.append("")

    # 3. Dynamic Sub-Checklists & Assessment Detail Tables for every complex item
    sub_blocks: list[str] = []
    for item in portfolio_items:
        atype = item.get("assessment_type", "")
        title = item.get("title", item["id"])
        pct = item.get("pass_pct", port_pct)
        item_lines: list[str] = []

        if item.get("required_units"):
            n_units = int(item["required_units"])
            boxes = "  ".join(f"[ ] U{u}" for u in range(1, n_units + 1))
            unit_lbl = "Units completed" if is_en else "Afgeronde units"
            item_lines.append(f"- **{unit_lbl} ({n_units}):** {boxes}")

        if item.get("lessons"):
            n_less = int(item["lessons"])
            l_word = "Lesson" if is_en else "Les"
            l_plural = "Lessons" if is_en else "Lessen"
            boxes = "  ".join(f"[ ] {l_word} {n}" for n in range(1, n_less + 1))
            item_lines.append(f"- **{l_plural} ({n_less}):** {boxes}")
            final_lbl = (
                "Final Supervised Writing Test" if is_en else "Afsluitende gecontroleerde schrijftoets"
            )
            item_lines.append("")
            item_lines.append(f"| {labels['portfolio_item']} | {a1} | {a2} | {a3} | {a4} | {labels['passed_col']} |")
            item_lines.append("|---|---|---|---|---|---|")
            item_lines.append(f"| **{final_lbl} (≥ {pct}%)** | | | | | [ ] |")

        if atype == "multi_test":
            tot = int(item.get("total_tests", 2))
            req = int(item.get("required_tests_passed", tot))
            rule_note = (
                f"Pass rule: ≥ {req} of {tot} tests ≥ {pct}%"
                if is_en
                else f"Slaagregel: minimaal {req} van {tot} toetsen ≥ {pct}%"
            )
            item_lines.append(f"- *{rule_note}*")
            item_lines.append("")
            t_lbl = "Test" if is_en else "Toets"
            item_lines.append(f"| {t_lbl} | {a1} | {a2} | {a3} | {a4} | {labels['passed_col']} |")
            item_lines.append("|---|---|---|---|---|---|")
            for t_idx in range(1, tot + 1):
                item_lines.append(f"| **{t_lbl} {t_idx}** | | | | | [ ] |")

        elif atype == "checklist_and_test":
            topics = item.get("topics") or []
            if topics:
                t_hdr = "Grammar Topic" if is_en else "Grammatica-onderwerp"
                p_hdr = "Practised" if is_en else "Geoefend"
                item_lines.append("")
                item_lines.append(f"| {labels['num_col']} | {t_hdr} | {p_hdr} |")
                item_lines.append("|---:|---|---|")
                for t_i, topic in enumerate(topics, 1):
                    item_lines.append(f"| {t_i} | {_escape_table_cell(topic)} | [ ] |")
            final_g = "Final Grammar Test" if is_en else "Afsluitende grammaticatoets"
            item_lines.append("")
            item_lines.append(f"| {final_g} | {a1} | {a2} | {a3} | {a4} | {labels['passed_col']} |")
            item_lines.append("|---|---|---|---|---|---|")
            item_lines.append(f"| **{final_g} (≥ {pct}%)** | | | | | [ ] |")

        elif atype == "five_micro_tests":
            topics = item.get("topics") or []
            mt_note = (
                f"All 5 micro-tests must achieve ≥ {pct}%."
                if is_en
                else f"Alle 5 deeltoetsen moeten ≥ {pct}% zijn."
            )
            item_lines.append(f"- *{mt_note}*")
            item_lines.append("")
            mt_hdr = "Micro-Test Topic" if is_en else "Deeltoets-onderwerp"
            item_lines.append(
                f"| {labels['num_col']} | {mt_hdr} | {a1} | {a2} | {a3} | {a4} | {labels['passed_col']} |"
            )
            item_lines.append("|---:|---|---|---|---|---|---|")
            for t_i, topic in enumerate(topics, 1):
                item_lines.append(f"| {t_i} | **{_escape_table_cell(topic)}** | | | | | [ ] |")

        elif atype == "two_module_tests":
            st_hdr = "Module Subtest" if is_en else "Module-deeltoets"
            item_lines.append("")
            item_lines.append(f"| {st_hdr} | {a1} | {a2} | {a3} | {a4} | {labels['passed_col']} |")
            item_lines.append("|---|---|---|---|---|---|")
            item_lines.append(f"| **Subtest 1 — Units 1–5 (≥ {pct}%)** | | | | | [ ] |")
            item_lines.append(f"| **Subtest 2 — Units 6–10 (≥ {pct}%)** | | | | | [ ] |")

        elif atype == "three_module_tests":
            st_hdr = "Module Subtest" if is_en else "Module-deeltoets"
            item_lines.append("")
            item_lines.append(f"| {st_hdr} | {a1} | {a2} | {a3} | {a4} | {labels['passed_col']} |")
            item_lines.append("|---|---|---|---|---|---|")
            item_lines.append(f"| **Subtest 1 — Units 1–4 (≥ {pct}%)** | | | | | [ ] |")
            item_lines.append(f"| **Subtest 2 — Units 5–9 (≥ {pct}%)** | | | | | [ ] |")
            item_lines.append(f"| **Subtest 3 — Units 10–14 (≥ {pct}%)** | | | | | [ ] |")

        elif atype == "written_plus_oral_defence":
            gate_hdr = "Assessment Gate" if is_en else "Beoordelingsonderdeel"
            res_hdr = "Result / Status" if is_en else "Resultaat / Status"
            item_lines.append("")
            item_lines.append(f"| {gate_hdr} | {res_hdr} | {labels['date_init_col']} |")
            item_lines.append("|---|---|---|")
            if is_en:
                item_lines.append(
                    f"| **Gate 1 — Written Analytical Report (≥ {pct}%)** | ___ % | |"
                )
                item_lines.append(
                    "| **Gate 2 — Mandatory 5-minute Oral Defence** *(required for validity)* | [ ] Passed   [ ] Resit | |"
                )
            else:
                item_lines.append(
                    f"| **Deel 1 — Schriftelijke analyse (≥ {pct}%)** | ___ % | |"
                )
                item_lines.append(
                    "| **Deel 2 — Verplichte 5-minuten mondelinge verdediging** *(vereist voor geldigheid)* | [ ] Behaald   [ ] Herkansing | |"
                )

        if isinstance(item.get("weights"), dict) and item["weights"]:
            comp_hdr = "Weighted Component" if is_en else "Gewogen onderdeel"
            w_hdr = "Weight" if is_en else "Weging"
            s_hdr = "Score (%)"
            item_lines.append("")
            item_lines.append(f"| {comp_hdr} | {w_hdr} | {s_hdr} |")
            item_lines.append("|---|---:|---|")
            for wk_key, wk_val in item["weights"].items():
                item_lines.append(
                    f"| **{_escape_table_cell(_format_weight_label(wk_key, is_en=is_en))}** | {wk_val}% | ___ % |"
                )
            tot_lbl = "Weighted Total (≥ 70%)" if is_en else "Gewogen totaal (≥ 70%)"
            item_lines.append(f"| **{tot_lbl}** | **100%** | **___ %** |")

        if item_lines:
            sub_blocks.append(f"### {_escape_md_inline(title)}\n")
            sub_blocks.extend(item_lines)
            sub_blocks.append("")

    if sub_blocks:
        out.append(f"## {labels['subcheck_hdr']}\n")
        out.extend(sub_blocks)

    # 4. Final Exam Summary & Signatures
    out.append('<div class="page-break"></div>\n')
    out.append(f"## {labels['final_summary_hdr']}\n")
    out.append(f"**{labels['eligibility']}:**\n")
    out.append(f"- [ ] {labels['elig_weeks']}")
    out.append(f"- [ ] {labels['elig_portfolio']}\n")

    final_skill_rows = _get_final_exam_skill_rows(level_data, meta_level, labels, cefr)
    out.append(
        f"| {labels['skill']} | {labels['format']} | {a1} | {a2} | {a3} | {a4} | {labels['final_pct_col']} |"
    )
    out.append("|---|---|---|---|---|---|---|")
    for sk_name, sk_fmt in final_skill_rows:
        out.append(
            f"| **{_escape_table_cell(sk_name)}** | "
            f"{_escape_table_cell(sk_fmt)} | | | | | ___ % |"
        )
    out.append(f"| **{labels['average_row']}** | | | | | | **___ %** |")
    out.append(f"| **{labels['lowest_row']}** | | | | | | **___ %** |")
    out.append(f"| **{labels['decision_row']}** | {labels['decision_opts']} | | | | | |\n")

    out.append(f"### {labels['signatures_hdr']}\n")
    out.append(f"| {labels['role_col']} | {labels['name_sig_col']} | {labels['date']} |")
    out.append("|---|---|---|")
    out.append(f"| **{labels['sig_student']}** | | |")
    out.append(f"| **{labels['sig_teacher']}** | | |")
    out.append(f"| **{labels['sig_slb']}** | | |\n")

    # 5. Complete 100-Point Assessment Rubrics
    rubrics = level_data.get("rubrics") or []
    if rubrics:
        out.append('<div class="page-break"></div>\n')
        out.append(f"## {labels['rubrics_hdr']}\n")
        for r_idx, rubric in enumerate(rubrics):
            if r_idx > 0:
                out.append("---\n")
            out.extend(_render_rubric_markdown(rubric, labels, heading_level=3))

    return "\n".join(out)


def _render_transcript_markdown(
    track: dict[str, Any],
    level_id: str,
    heading_level: int = 4,
) -> list[str]:
    """Render full audio transcript (used EXCLUSIVELY in 04_Docenten_en_Toetsmap)."""
    hashes = "#" * heading_level
    out: list[str] = []
    fname = track.get("audio_filename", "")
    title = _escape_md_inline(track.get("title", track.get("id", "Audio")))
    out.append(f"{hashes} Luistertranscript: {title} (`dist/audio/{level_id}/{fname}`)\n")
    out.append(
        f"*Type:* `{track.get('track_type', 'exam_listening')}` · "
        f"*2× afspelen:* {'Ja' if track.get('play_twice', True) else 'Nee'} · "
        f"*Tempo:* `{track.get('speech_rate', '-2%')}`\n"
    )
    if track.get("intro_text"):
        out.append(f"**Intro:** *{_escape_md_inline(track['intro_text'])}*\n")
    for line in track.get("dialogue") or []:
        out.append(
            f"- **{_escape_md_inline(line.get('speaker', ''))}:** "
            f"{_escape_md_inline(line.get('text', ''))}"
        )
    out.append("")
    return out


def level_teacher_pack_markdown(
    level_data: dict[str, Any],
    meta_level: dict[str, Any],
    global_rules: dict[str, Any],
) -> str:
    """Deliverable 4: ``{CEFR}_04_Docenten_en_Toetsmap`` (CONFIDENTIAL, theme ``docent``, ``lang='nl'``)."""
    level_id = level_data.get("level_id", meta_level.get("id", ""))
    cefr = level_data.get("cefr_code", meta_level.get("code", ""))
    name = level_data.get("name", meta_level.get("name", ""))
    tracks_by_id = _index_tracks(level_data)
    rubrics_by_id = _index_rubrics(level_data)
    nl_labels = _get_labels("en_with_nl_grammar")  # Dutch teacher administrative headers

    out: list[str] = []
    out.append(
        f"# Docenten- & Toetsmap — Niveau {_escape_md_inline(cefr)} ({_escape_md_inline(name)})\n"
    )
    out.append(
        "> **VERTROUWELIJK — ALLEEN VOOR DOCENTEN**  \n"
        "> Bevat docentenhandleidingen, antwoordsleutels, summatieve toetsen, volledige "
        "luistertranscripten, boekvragenbanken en 100-puntenrubrics. Deel dit document nooit met studenten.\n"
    )

    # 1. Docentenoverzicht & Audio-index
    out.append("## 1. Docentenoverzicht & Audio-index\n")
    out.append(
        f"- **Niveau:** {_escape_md_inline(cefr)} — *{_escape_md_inline(name)}* ({_escape_md_inline(level_data.get('progression_label', ''))})\n"
        f"- **Instructietaal:** {_escape_md_inline(level_data.get('instruction_language_note', ''))}\n"
        f"- **Cesuur:** Portfolio ≥ {global_rules.get('portfolio_pass_pct', 70)}% (max. "
        f"{global_rules.get('max_test_attempts', 4)} pogingen) · Eindtoets gemiddeld ≥ "
        f"{global_rules.get('final_test_avg_pass_pct', 70)}% (ondergrens ≥ "
        f"{global_rules.get('final_test_min_skill_pct', 40)}% per vaardigheid).\n"
    )

    all_tracks = level_data.get("listening_tracks") or []
    if all_tracks:
        out.append("### Audio-index (alle MP3-fragmenten)\n")
        out.append("| ID | Doel | Zelfstudie | Bestand | 2× | Tempo | Sprekers |")
        out.append("|---|---|---|---|---|---|---|")
        for tr in all_tracks:
            spks = ", ".join(f"{k} (`{v}`)" for k, v in (tr.get("speakers") or {}).items())
            out.append(
                f"| `{tr.get('id', '')}` | `{tr.get('purpose', '')}` | "
                f"{'Ja' if tr.get('student_self_study') else 'Nee (Docent)'} | "
                f"`{tr.get('audio_filename', '')}` | "
                f"{'Ja' if tr.get('play_twice') else 'Nee'} | "
                f"`{tr.get('speech_rate', '-2%')}` | {_escape_table_cell(spks)} |"
            )
        out.append("")

    # 2. Basis-, Schrijf- & Spreekmodules
    modules = level_data.get("modules") or []
    if modules:
        out.append('<div class="page-break"></div>\n')
        out.append("## 2. Basis-, Schrijf- & Spreekmodules — Docentengids & Antwoordsleutels\n")
        for mod in modules:
            out.append(f"### {_escape_md_inline(mod.get('name', ''))} (`{mod.get('id', '')}`)\n")
            out.append(f"> **AI-beleid:** {_escape_md_inline(mod.get('ai_policy', ''))}\n")

            for lesson in mod.get("lessons") or []:
                ex_groups = _iter_exercise_questions(lesson.get("exercises"))
                if ex_groups:
                    out.append(
                        f"#### Antwoordsleutel — Les {lesson.get('lesson_number', '')}: "
                        f"{_escape_md_inline(lesson.get('title', ''))}\n"
                    )
                    q_num = 1
                    for _gt, _gi, qs in ex_groups:
                        k_lines, q_num = _render_answer_key_table(qs, start_num=q_num)
                        out.extend(k_lines)

            assess = mod.get("assessment")
            if isinstance(assess, dict):
                out.append(f"#### Toets & Docenteninstructie: {_escape_md_inline(assess.get('title', ''))}\n")
                out.append(f"- **Rubric-ID:** `{assess.get('rubric_id', '')}` · **Duur:** {assess.get('duration_minutes', '')} min\n")
                if assess.get("teacher_instructions_md"):
                    out.append(f"{str(assess['teacher_instructions_md']).strip()}\n")
                tid = assess.get("audio_track_id")
                if tid and tid in tracks_by_id:
                    out.extend(_render_transcript_markdown(tracks_by_id[tid], level_id, heading_level=4))
                a_qs = assess.get("questions") or []
                if a_qs:
                    out.append("**Summatieve toetsvragen & Antwoordsleutel:**\n")
                    q_lines, _ = _render_student_questions(a_qs, 1, nl_labels)
                    out.extend(q_lines)
                    k_lines, _ = _render_answer_key_table(a_qs, start_num=1)
                    out.extend(k_lines)

    # 3. Vocabulaire — Oefensleutels & Summatieve Woordenschattoetsen
    vocab_units = level_data.get("vocabulary_units") or []
    vocab_tests = level_data.get("vocabulary_tests") or []
    if vocab_units or vocab_tests:
        out.append('<div class="page-break"></div>\n')
        out.append("## 3. Vocabulaire — Oefensleutels & Summatieve Woordenschattoetsen\n")
        if vocab_units:
            out.append("### Antwoordsleutels Oefeningen per Unit\n")
            for vu in vocab_units:
                ex_groups = _iter_exercise_questions(vu.get("exercises"))
                if ex_groups:
                    out.append(
                        f"#### Unit {vu.get('unit_number', '')}: "
                        f"{_escape_md_inline(vu.get('theme', ''))} ({_escape_md_inline(vu.get('part', ''))})\n"
                    )
                    q_num = 1
                    for _gt, _gi, qs in ex_groups:
                        k_lines, q_num = _render_answer_key_table(qs, start_num=q_num)
                        out.extend(k_lines)
        if vocab_tests:
            out.append("### Summatieve Woordenschattoetsen (Alleen Docent)\n")
            for vt in vocab_tests:
                out.append(
                    f"#### {_escape_md_inline(vt.get('title', ''))} "
                    f"(`{vt.get('id', '')}` · {_escape_md_inline(vt.get('part', ''))})\n"
                )
                out.append(
                    f"> **Duur:** {vt.get('duration_minutes', '')} min · "
                    f"**Cesuur:** ≥ {vt.get('pass_pct', 70)}% · "
                    f"**AI-beleid:** {_escape_md_inline(vt.get('ai_policy', ''))}\n"
                )
                qs = vt.get("questions") or []
                q_lines, _ = _render_student_questions(qs, 1, nl_labels)
                out.extend(q_lines)
                out.append("**Antwoordsleutel:**\n")
                k_lines, _ = _render_answer_key_table(qs, start_num=1)
                out.extend(k_lines)

    # 4. Collocations (C1)
    colloc_mods = level_data.get("collocation_modules") or []
    if colloc_mods:
        out.append('<div class="page-break"></div>\n')
        out.append("## 4. Collocations — Oefensleutels & Summatieve Toetsen\n")
        for cmod in colloc_mods:
            out.append(
                f"### {_escape_md_inline(cmod.get('title', ''))} "
                f"({_escape_md_inline(cmod.get('track', ''))})\n"
            )
            for cl in cmod.get("lessons") or []:
                ex_groups = _iter_exercise_questions(cl.get("exercises"))
                if ex_groups:
                    out.append(
                        f"#### Antwoordsleutel Les {cl.get('lesson_number', '')}: "
                        f"{_escape_md_inline(cl.get('title', ''))}\n"
                    )
                    q_num = 1
                    for _gt, _gi, qs in ex_groups:
                        k_lines, q_num = _render_answer_key_table(qs, start_num=q_num)
                        out.extend(k_lines)
            ctest = cmod.get("test")
            if isinstance(ctest, dict):
                out.append(
                    f"#### Summatieve Toets: {_escape_md_inline(ctest.get('title', ''))} "
                    f"(`{ctest.get('id', '')}`)\n"
                )
                out.append(
                    f"> **Duur:** {ctest.get('duration_minutes', '')} min · "
                    f"**Cesuur:** ≥ {ctest.get('pass_pct', 70)}% · "
                    f"**AI-beleid:** {_escape_md_inline(ctest.get('ai_policy', ''))}\n"
                )
                qs = ctest.get("questions") or []
                q_lines, _ = _render_student_questions(qs, 1, nl_labels)
                out.extend(q_lines)
                out.append("**Antwoordsleutel:**\n")
                k_lines, _ = _render_answer_key_table(qs, start_num=1)
                out.extend(k_lines)

    # 5. Grammatica — Oefensleutels, Verdieping & Summatieve Grammaticatoetsen
    grammar_units = level_data.get("grammar_units") or []
    enrichment_units = level_data.get("grammar_enrichment_units") or []
    grammar_tests = level_data.get("grammar_tests") or []
    if grammar_units or enrichment_units or grammar_tests:
        out.append('<div class="page-break"></div>\n')
        out.append("## 5. Grammatica — Oefensleutels & Summatieve Grammaticatoetsen\n")
        for gu in grammar_units:
            out.append(
                f"### Antwoordsleutel: {_escape_md_inline(gu.get('topic', ''))} "
                f"({_escape_md_inline(gu.get('part', ''))})\n"
            )
            ex_groups = _iter_exercise_questions(gu.get("exercises"))
            q_num = 1
            for _gt, _gi, qs in ex_groups:
                k_lines, q_num = _render_answer_key_table(qs, start_num=q_num)
                out.extend(k_lines)
            deep_groups = _iter_exercise_questions(gu.get("deepening_exercises"))
            if deep_groups:
                out.append("#### Antwoordsleutel Verdiepingsoefeningen\n")
                dq_num = 1
                for _gt, _gi, qs in deep_groups:
                    k_lines, dq_num = _render_answer_key_table(qs, start_num=dq_num)
                    out.extend(k_lines)

        if enrichment_units:
            out.append("### Grammatica Verdieping (Enrichment) — Antwoordsleutels\n")
            for eu in enrichment_units:
                out.append(
                    f"#### {_escape_md_inline(eu.get('topic', ''))} "
                    f"({_escape_md_inline(eu.get('part', ''))})\n"
                )
                ex_groups = _iter_exercise_questions(eu.get("exercises"))
                q_num = 1
                for _gt, _gi, qs in ex_groups:
                    k_lines, q_num = _render_answer_key_table(qs, start_num=q_num)
                    out.extend(k_lines)
                deep_groups = _iter_exercise_questions(eu.get("deepening_exercises"))
                if deep_groups:
                    dq_num = 1
                    for _gt, _gi, qs in deep_groups:
                        k_lines, dq_num = _render_answer_key_table(qs, start_num=dq_num)
                        out.extend(k_lines)

        if grammar_tests:
            out.append("### Summatieve Grammaticatoetsen (Alleen Docent)\n")
            for gt in grammar_tests:
                topics_str = ", ".join(gt.get("topics_covered") or [])
                out.append(
                    f"#### {_escape_md_inline(gt.get('title', ''))} (`{gt.get('id', '')}` · "
                    f"Portfolio `{gt.get('portfolio_item_id', '')}` · Deeltoets #{gt.get('subtest_index', 1)})\n"
                )
                out.append(
                    f"> **Onderwerpen:** {_escape_md_inline(topics_str)}  \n"
                    f"> **Duur:** {gt.get('duration_minutes', '')} min · "
                    f"**Cesuur:** ≥ {gt.get('pass_pct', 70)}% · "
                    f"**AI-beleid:** {_escape_md_inline(gt.get('ai_policy', ''))}\n"
                )
                qs = gt.get("questions") or []
                q_lines, _ = _render_student_questions(qs, 1, nl_labels)
                out.extend(q_lines)
                out.append("**Antwoordsleutel:**\n")
                k_lines, _ = _render_answer_key_table(qs, start_num=1)
                out.extend(k_lines)

    # 6. ERK Vaardigheden — Luistertranscripten, Oefensleutels & Deeltoetsen
    erk_units = level_data.get("erk_units") or []
    erk_subtests = level_data.get("erk_subtests") or []
    if erk_units or erk_subtests:
        out.append('<div class="page-break"></div>\n')
        out.append("## 6. ERK Vaardigheden — Luistertranscripten, Oefensleutels & Deeltoetsen\n")
        for eu in erk_units:
            out.append(
                f"### Unit {eu.get('unit_number', '')}: {_escape_md_inline(eu.get('title', ''))}\n"
            )
            rd = eu.get("reading") or {}
            if rd.get("questions"):
                out.append(f"#### Antwoordsleutel Lezen — {_escape_md_inline(rd.get('title', ''))}\n")
                k_lines, _ = _render_answer_key_table(rd["questions"], start_num=1)
                out.extend(k_lines)
            ls_sec = eu.get("listening") or {}
            if ls_sec:
                tid = ls_sec.get("audio_track_id", "")
                if tid in tracks_by_id:
                    out.extend(_render_transcript_markdown(tracks_by_id[tid], level_id, heading_level=4))
                if ls_sec.get("questions"):
                    out.append("#### Antwoordsleutel Luisteren\n")
                    k_lines, _ = _render_answer_key_table(ls_sec["questions"], start_num=1)
                    out.extend(k_lines)
            sp = eu.get("speaking") or {}
            wr = eu.get("writing") or {}
            if sp or wr:
                out.append(
                    f"- **Spreken ({_escape_md_inline(sp.get('task_format', ''))}):** "
                    "Let op actieve toepassing van de nuttige zinnen.\n"
                    f"- **Schrijven ({_escape_md_inline(wr.get('word_range', ''))}):** "
                    "Controleer op alle checklistpunten uit de studentenbundel.\n"
                )

        if erk_subtests:
            out.append("### ERK Module-deeltoetsen (Alleen Docent)\n")
            for st in erk_subtests:
                out.append(
                    f"#### {_escape_md_inline(st.get('title', ''))} "
                    f"(`{st.get('id', '')}` · {_escape_md_inline(st.get('units_range', ''))})\n"
                )
                out.append(
                    f"> **Duur:** {st.get('duration_minutes', '')} min · "
                    f"**Cesuur:** ≥ {st.get('pass_pct', 70)}% · "
                    f"**AI-beleid:** {_escape_md_inline(st.get('ai_policy', ''))}\n"
                )
                st_rd = st.get("reading") or {}
                q_num = 1
                for p in st_rd.get("passages") or []:
                    out.append(
                        f"**Leestekst: {_escape_md_inline(p.get('title', ''))}** "
                        f"*({_escape_md_inline(p.get('source_type', ''))})*\n"
                    )
                    out.append(_format_blockquote(_escape_md_inline(str(p.get("text", "")))))
                    p_qs = p.get("questions") or []
                    q_lines, q_num_next = _render_student_questions(p_qs, q_num, nl_labels)
                    out.extend(q_lines)
                    k_lines, _ = _render_answer_key_table(p_qs, start_num=q_num)
                    out.extend(k_lines)
                    q_num = q_num_next

                st_ls = st.get("listening") or {}
                for tid in st_ls.get("audio_track_ids") or []:
                    if tid in tracks_by_id:
                        out.extend(_render_transcript_markdown(tracks_by_id[tid], level_id, heading_level=4))
                st_lqs = st_ls.get("questions") or []
                if st_lqs:
                    q_lines, _ = _render_student_questions(st_lqs, 1, nl_labels)
                    out.extend(q_lines)
                    out.append("**Antwoordsleutel Luisteren:**\n")
                    k_lines, _ = _render_answer_key_table(st_lqs, start_num=1)
                    out.extend(k_lines)

                uoe = st.get("use_of_english_questions") or []
                if uoe:
                    out.append("**Use of English — Vragen & Antwoordsleutel:**\n")
                    q_lines, _ = _render_student_questions(uoe, 1, nl_labels)
                    out.extend(q_lines)
                    k_lines, _ = _render_answer_key_table(uoe, start_num=1)
                    out.extend(k_lines)

    # 7. Boekopdrachten — Docentenhandleiding, Vragenbank & Interviewgids
    book_assignments = level_data.get("book_assignments") or []
    if book_assignments:
        out.append('<div class="page-break"></div>\n')
        out.append("## 7. Boekopdrachten — Docentenhandleiding, Vragenbank & Interviewgids\n")
        for ba in book_assignments:
            out.append(f"### {_escape_md_inline(ba.get('title', ''))} (`{ba.get('id', '')}`)\n")
            meta_parts = [
                f"**Type:** `{ba.get('assessment_type', '')}`",
                f"**Rubric:** `{ba.get('rubric_id', '')}`",
                f"**AI-beleid:** {_escape_md_inline(ba.get('ai_policy', ''))}",
            ]
            if ba.get("weights"):
                meta_parts.append(
                    f"**Weging:** {_format_weights_summary(ba['weights'], is_en=False)}"
                )
            if ba.get("requires_oral_defence"):
                meta_parts.append("**Verplichte 5-min mondelinge verdediging: JA**")
            out.append("> " + " · ".join(meta_parts) + "\n")
            if ba.get("teacher_guide_md"):
                out.append(f"{str(ba['teacher_guide_md']).strip()}\n")

            uqs = ba.get("universal_questions") or []
            if uqs:
                out.append("#### Universele Boekvragenbank & Assessorrichtlijnen\n")
                out.append("| ID | Focus | Doorvraag | Ptn | Vraag | Assessorrichtlijn |")
                out.append("|---|---|---|---:|---|---|")
                for uq in uqs:
                    probing = "Onvoorbereid" if uq.get("is_unprepared_probing") else "Kernvraag"
                    pts = uq.get("points", "-")
                    out.append(
                        f"| `{uq.get('id', '')}` | {_escape_table_cell(uq.get('focus', ''))} | "
                        f"{probing} | {pts} | {_escape_table_cell(uq.get('prompt', ''))} | "
                        f"{_escape_table_cell(uq.get('assessor_guidance', ''))} |"
                    )
                out.append("")

    # 8. Afsluitende Toets — Sleutels, Transcripten, Assessorinstructies & Eindrubrics
    ft = level_data.get("final_test") or {}
    if ft:
        out.append('<div class="page-break"></div>\n')
        out.append(
            f"## 8. Afsluitende Toets ({cefr}) — Antwoordsleutels, Luistertranscripten & Eindrubrics\n"
        )
        out.append(
            f"> **Slaagregel Afsluitende Toets:** Gemiddeld **≥ {ft.get('pass_avg_pct', 70)}%** "
            f"over de 4 vaardigheden én **geen enkele vaardigheid < {ft.get('min_skill_pct', 40)}%** "
            "(ondergrens inclusief ≥ 40%).\n"
        )

        # Reading key
        ft_r = ft.get("reading") or {}
        passages = ft_r.get("passages") or []
        total_r = sum(int(q.get("points", 1)) for p in passages for q in (p.get("questions") or []))
        out.append(f"### 8.1 Antwoordsleutel — Reading ({cefr})\n")
        out.append(
            f"*Totaal: {total_r} punten. Percentage = (behaalde punten / {max(total_r, 1)}) × 100%.*\n"
        )
        all_r_rows: list[tuple[str, dict[str, Any]]] = [
            (str(p.get("id", f"T{idx}")).upper(), q)
            for idx, p in enumerate(passages, 1)
            for q in (p.get("questions") or [])
        ]
        if all_r_rows:
            src_map = {id(q): src for src, q in all_r_rows}
            k_lines, _ = _render_answer_key_table(
                [q for _, q in all_r_rows],
                start_num=1,
                source_label_fn=lambda q: src_map[id(q)],
            )
            out.extend(k_lines)

        # Listening transcripts & key
        ft_l = ft.get("listening") or {}
        ft_l_qs = ft_l.get("questions") or []
        total_l = sum(int(q.get("points", 1)) for q in ft_l_qs)
        out.append(f"### 8.2 Luistertranscripten & Antwoordsleutel — Listening ({cefr})\n")
        out.append(
            f"*Totaal: {total_l} punten. Percentage = (behaalde punten / {max(total_l, 1)}) × 100%.*\n"
        )
        for tid in ft_l.get("audio_track_ids") or []:
            if tid in tracks_by_id:
                out.extend(_render_transcript_markdown(tracks_by_id[tid], level_id, heading_level=4))
        if ft_l_qs:
            out.append("#### Antwoordsleutel Listening\n")
            k_lines, _ = _render_answer_key_table(
                ft_l_qs,
                start_num=1,
                source_label_fn=(
                    (lambda q: str(q.get("audio_track_id") or "-"))
                    if any(q.get("audio_track_id") for q in ft_l_qs)
                    else None
                ),
            )
            out.extend(k_lines)

        # Writing prompt summary & rubric
        ft_w = ft.get("writing") or {}
        if ft_w:
            out.append('<div class="page-break"></div>\n')
            out.append(f"### 8.3 Schrijfopdracht & Beoordelingsrubric — Writing ({cefr})\n")
            out.append(
                f"> **Opdracht:** {_escape_md_inline(ft_w.get('prompt_title', ''))} "
                f"({_escape_md_inline(ft_w.get('word_range', ''))} · "
                f"{ft_w.get('duration_minutes', '')} min)  \n"
                f"> **AI-beleid:** {_escape_md_inline(ft_w.get('ai_policy', ''))}\n"
            )
            w_rubric = rubrics_by_id.get(ft_w.get("rubric_id", ""))
            if w_rubric:
                out.extend(_render_rubric_markdown(w_rubric, nl_labels, heading_level=4))

        # Speaking assessor guide & rubric
        ft_s = ft.get("speaking") or {}
        if ft_s:
            out.append('<div class="page-break"></div>\n')
            out.append(f"### 8.4 Assessorinstructie & Rubric — Speaking ({cefr})\n")
            out.append(f"> **Assessornotitie:** {_escape_md_inline(ft_s.get('assessor_notes', ''))}\n")
            out.append("**Voorbeeld-vervolgvragen (Part 2):**\n")
            for fq in ft_s.get("part2_questions") or []:
                out.append(f"- {_escape_md_inline(fq)}")
            out.append("")
            s_rubric = rubrics_by_id.get(ft_s.get("rubric_id", ""))
            if s_rubric:
                out.extend(_render_rubric_markdown(s_rubric, nl_labels, heading_level=4))

    return "\n".join(out)


def level_final_exam_student_markdown(
    level_data: dict[str, Any],
    meta_level: dict[str, Any],
    global_rules: dict[str, Any],
) -> str:
    """Deliverable 5: ``{CEFR}_05_Afsluitende_Toets_Student``.

    Clean printable 4-skill student exam booklet with page breaks between
    Reading, Listening, Writing, and Speaking. STRICTLY ZERO answer keys,
    explanations, listening transcripts, ``part2_questions``, or ``assessor_notes``.
    """
    mode = level_data.get("instruction_language_mode", "en_with_nl_grammar")
    labels = _get_labels(mode)
    cefr = level_data.get("cefr_code", meta_level.get("code", ""))
    name = level_data.get("name", meta_level.get("name", ""))
    ft = level_data.get("final_test") or {}
    tracks_by_id = _index_tracks(level_data)

    ft_r = ft.get("reading") or {}
    ft_l = ft.get("listening") or {}
    ft_w = ft.get("writing") or {}
    ft_s = ft.get("speaking") or {}

    avg_pct = ft.get("pass_avg_pct", global_rules.get("final_test_avg_pass_pct", 70))
    min_sk = ft.get("min_skill_pct", global_rules.get("final_test_min_skill_pct", 40))

    out: list[str] = []
    out.append(
        f"# {labels['exam_title']} — {_escape_md_inline(cefr)} ({_escape_md_inline(name)})\n"
    )

    if labels["is_en_student"]:
        out.append(
            f"> **Components:** Reading ({ft_r.get('duration_minutes', '')} min), "
            f"Listening ({ft_l.get('duration_minutes', '')} min), "
            f"Writing ({ft_w.get('duration_minutes', '')} min) & "
            f"Speaking ({ft_s.get('duration_minutes', '')} min).  \n"
            f"> **Pass rule:** Average ≥ {avg_pct}% across all four skills, with no individual "
            f"skill below {min_sk}%.\n"
        )
    else:
        out.append(
            f"> **Onderdelen:** Lezen ({ft_r.get('duration_minutes', '')} min), "
            f"Luisteren ({ft_l.get('duration_minutes', '')} min), "
            f"Schrijven ({ft_w.get('duration_minutes', '')} min) & "
            f"Spreken ({ft_s.get('duration_minutes', '')} min).  \n"
            f"> **Slaagregel:** Gemiddeld ≥ {avg_pct}% over de vier vaardigheden, met geen "
            f"enkele vaardigheid lager dan {min_sk}%.\n"
        )

    out.append(
        f"| {labels['student_name']} | |\n|---|---|\n"
        f"| **{labels['student_id']} / {labels['class_prog']}** | |\n"
        f"| **{labels['date']}** | |\n"
        f"| **{labels['attempt']}** | [ ] 1   [ ] 2   [ ] 3   [ ] 4 |\n"
    )

    # Part 1 — Reading
    out.append(
        f"## {labels['exam_cover_part1']} ({cefr}) · {ft_r.get('duration_minutes', '')} min\n"
    )
    if ft_r.get("instructions_student"):
        out.append(f"{_escape_md_inline(ft_r['instructions_student'])}\n")
    q_num = 1
    for p in ft_r.get("passages") or []:
        p_title = _escape_md_inline(p.get("title", ""))
        out.append(f"### {p_title} *({_escape_md_inline(p.get('source_type', ''))})*\n")
        if p.get("text"):
            out.append(_format_blockquote(_escape_md_inline(str(p["text"]))))
        out.append(f"#### Questions — {p_title}\n")
        q_lines, q_num = _render_student_questions(p.get("questions") or [], q_num, labels)
        out.extend(q_lines)

    # Part 2 — Listening (NEVER dialogue or intro_text!)
    out.append('<div class="page-break"></div>\n')
    out.append(
        f"## {labels['exam_cover_part2']} ({cefr}) · {ft_l.get('duration_minutes', '')} min\n"
    )
    if ft_l.get("instructions_student"):
        out.append(f"{_escape_md_inline(ft_l['instructions_student'])}\n")

    l_track_ids = ft_l.get("audio_track_ids") or []
    l_questions = ft_l.get("questions") or []
    has_per_q_track = any(q.get("audio_track_id") or q.get("track_id") for q in l_questions)

    if has_per_q_track:
        grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
        unassigned: list[dict[str, Any]] = []
        for q in l_questions:
            qid_tid = q.get("audio_track_id") or q.get("track_id")
            if qid_tid:
                grouped[str(qid_tid)].append(q)
            else:
                unassigned.append(q)

        lq_num = 1
        ordered_tids = list(l_track_ids) + [tid for tid in grouped if tid not in l_track_ids]
        for tid in ordered_tids:
            t_qs = grouped.get(tid) or []
            if not t_qs and tid not in l_track_ids:
                continue
            tr_title = _escape_md_inline((tracks_by_id.get(tid) or {}).get("title") or tid)
            out.append(f"### {tr_title}\n")
            if t_qs:
                q_lines, lq_num = _render_student_questions(t_qs, lq_num, labels)
                out.extend(q_lines)
        if unassigned:
            q_lines, lq_num = _render_student_questions(unassigned, lq_num, labels)
            out.extend(q_lines)
    else:
        if l_track_ids:
            out.append(f"**{labels['tracks_header']}:**\n")
            for tid in l_track_ids:
                tr_title = _escape_md_inline((tracks_by_id.get(tid) or {}).get("title") or tid)
                out.append(f"- {tr_title}")
            out.append("")
        q_lines, _ = _render_student_questions(l_questions, 1, labels)
        out.extend(q_lines)

    # Part 3 — Writing
    out.append('<div class="page-break"></div>\n')
    out.append(
        f"## {labels['exam_cover_part3']} ({cefr}) · {ft_w.get('duration_minutes', '')} min\n"
    )
    if ft_w.get("ai_policy"):
        out.append(f"> **{labels['ai_proof_policy']}:** {_escape_md_inline(ft_w['ai_policy'])}\n")
    out.append(
        f"### {_escape_md_inline(ft_w.get('prompt_title', ''))} "
        f"({_escape_md_inline(ft_w.get('word_range', ''))})\n"
    )
    if ft_w.get("scenario"):
        out.append(f"{_escape_md_inline(ft_w['scenario'])}\n")
    reqs = ft_w.get("requirements") or []
    if reqs:
        out.append(f"**{labels['exam_include_all']}**\n")
        for req in reqs:
            out.append(f"- {_escape_md_inline(req)}")
        out.append("")
    out.append(f"*{labels['exam_write_reminder']}*\n")

    # Part 4 — Speaking (NEVER part2_questions or assessor_notes!)
    out.append('<div class="page-break"></div>\n')
    out.append(
        f"## {labels['exam_cover_part4']} ({cefr}) · {ft_s.get('duration_minutes', '')} min\n"
    )
    out.append(
        f"**{labels['format']}:** {_escape_md_inline(ft_s.get('format', ''))} "
        f"*({labels['exam_prep_time']}: {ft_s.get('preparation_minutes', 0)} min)*\n"
    )
    p1 = ft_s.get("part1_pitch") or {}
    out.append(f"### {labels['exam_part1_pitch']}\n")
    if p1.get("instructions"):
        out.append(f"{_escape_md_inline(p1['instructions'])}\n")
    for card in p1.get("cards") or []:
        out.append(f"- {_escape_md_inline(card)}")
    out.append("")
    out.append(f"### {labels['exam_part2_qa']}\n")
    out.append(f"{labels['exam_part2_notice']}\n")

    return "\n".join(out)


# ---------------------------------------------------------------------------
# Milestone 1 Builders (Preserved 100% Backward Compatible + Injectable out_dir)
# ---------------------------------------------------------------------------


def build_general_docs(
    out_dir: Path | None = None,
    content_dir: Path | None = None,
) -> list[Path]:
    print("Building general documents (Deel 0)...")
    cdir = Path(content_dir) if content_dir is not None else CONTENT
    target_dir = Path(out_dir) if out_dir is not None else (DOCS_OUT / "algemeen")
    written: list[Path] = []

    items = [
        (
            cdir / "algemeen" / "studiehandleiding.md",
            target_dir / "01_Studiehandleiding_Engels_op_Niveau",
            "Studiehandleiding — Engels op Niveau",
            "MBO-breed Niveaugroepenpakket (ERK A2, B1, B2 & C1)",
            "Student & Team · Algemeen",
            "algemeen",
        ),
        (
            cdir / "algemeen" / "docentenhandleiding.md",
            target_dir / "02_Docentenhandleiding_Niveaugroepen",
            "Docentenhandleiding — Niveaugroepen in de Praktijk",
            "Organisatie, 4-weekse Niveaumeting, Portfolioregie & AI-proof Toetsen",
            "Docentenhandleiding",
            "algemeen",
        ),
        (
            cdir / "algemeen" / "sjabloon_beroepsspecifiek.md",
            target_dir / "03_Sjabloon_Beroepsspecifiek_Engels",
            "Sjabloon Beroepsspecifiek Engels & Examentraining",
            "Invulbaar koppelingsdocument voor MBO-opleidingsteams",
            "Sjabloon · Opleidingsteam",
            "algemeen",
        ),
    ]
    for src, stem, title, subtitle, badge, theme in items:
        md_text = src.read_text(encoding="utf-8")
        md_body = re.sub(r"^# .+\n+", "", md_text, count=1)
        body_html = md_to_html(md_body)
        pdf_path = stem.with_suffix(".pdf")
        docx_path = stem.with_suffix(".docx")
        render_pdf(body_html, pdf_path, title, subtitle, badge, theme, lang="nl")
        render_docx_from_markdown(md_text, docx_path, title, subtitle, badge, theme, lang="nl")
        written.extend([pdf_path, docx_path])
        print(f"  [done] {stem.name}.pdf & .docx")

    return written


def placement_student_markdown(track: dict[str, Any]) -> str:
    cefr = track["cefr_level"]
    out: list[str] = []
    out.append(f"# Niveaumeting Engels — {_escape_md_inline(track['name'])} (Studentenboekje)\n")
    out.append(
        f"> **Doelgroep:** {_escape_md_inline(track['target_group'])}  \n"
        f"> **Onderdelen:** Lezen ({track['reading']['duration_minutes']} min), "
        f"Luisteren ({track['listening']['duration_minutes']} min), "
        f"Schrijven ({track['writing']['duration_minutes']} min) & "
        f"Spreken ({track['speaking']['duration_minutes']} min).\n"
    )
    out.append(
        "| Gegevens student | Invullen |\n|---|---|\n"
        "| **Naam student** | |\n"
        "| **Studentnummer / Klas** | |\n"
        "| **Datum** | |\n"
    )

    # Part 1: Reading
    out.append(f"## Onderdeel 1 — Reading ({cefr}) · {track['reading']['duration_minutes']} minuten\n")
    out.append(f"{_escape_md_inline(track['reading']['instructions_student'])}\n")
    q_num = 1
    for p in track["reading"]["passages"]:
        p_title = _escape_md_inline(p["title"])
        out.append(f"### {p_title} *({_escape_md_inline(p['source_type'])})*\n")
        out.append(_format_blockquote(_escape_md_inline(p["text"])))
        out.append(f"### Questions — {p_title}\n")
        for q in p["questions"]:
            out.append(f"**{q_num}. {_escape_md_inline(q['prompt'])}** *({q['points']} pt)*\n")
            if q.get("options"):
                for opt in q["options"]:
                    out.append(f"- {_escape_md_inline(opt)}")
            else:
                out.append("- *Answer:* __________________________________________________")
            out.append("")
            q_num += 1

    # Part 2: Listening (clean page break for Week 2 handout)
    out.append('<div class="page-break"></div>\n')
    out.append(f"## Onderdeel 2 — Listening ({cefr}) · {track['listening']['duration_minutes']} minuten\n")
    out.append(f"{_escape_md_inline(track['listening']['instructions_student'])}\n")
    lq_num = 1
    for lt in track["listening"]["tracks"]:
        out.append(f"### {_escape_md_inline(lt['title'])}\n")
        for q in lt["questions"]:
            out.append(f"**{lq_num}. {_escape_md_inline(q['prompt'])}** *({q['points']} pt)*\n")
            if q.get("options"):
                for opt in q["options"]:
                    out.append(f"- {_escape_md_inline(opt)}")
            else:
                out.append("- *Answer:* __________________________________________________")
            out.append("")
            lq_num += 1

    # Part 3: Writing (clean page break for Week 3 handout)
    w = track["writing"]
    out.append('<div class="page-break"></div>\n')
    out.append(f"## Onderdeel 3 — Writing ({cefr}) · {w['duration_minutes']} minuten\n")
    out.append(f"> **AI- & Hulpmiddelenbeleid:** {_escape_md_inline(w['ai_policy'])}\n")
    out.append(f"### Task: {_escape_md_inline(w['prompt_title'])} ({_escape_md_inline(w['word_range'])})\n")
    out.append(f"{_escape_md_inline(w['scenario'])}\n")
    out.append("**Make sure your text includes all of the following:**\n")
    for req in w["requirements"]:
        out.append(f"- {_escape_md_inline(req)}")
    out.append("\n*Schrijf je tekst uit op het verstrekte schrijfblad of in de afgeschermde toetsomgeving.*\n")

    # Part 4: Speaking (clean page break for Week 4 handout)
    s = track["speaking"]
    out.append('<div class="page-break"></div>\n')
    out.append(f"## Onderdeel 4 — Speaking ({cefr}) · {s['duration_minutes']} minuten\n")
    out.append(
        f"**Format:** {_escape_md_inline(s['format'])} "
        f"*(Voorbereidingstijd: {s['preparation_minutes']} min op papier)*\n"
    )
    out.append("### Part 1 — Prepared Pitch / Standpoint\n")
    out.append(f"{_escape_md_inline(s['part1_pitch']['instructions'])}\n")
    for card in s["part1_pitch"]["cards"]:
        out.append(f"- {_escape_md_inline(card)}")
    out.append("\n### Part 2 — Spontaneous Follow-up Conversation\n")
    out.append("Na jouw pitch stelt de docent 3 tot 4 vervolgvragen over jouw onderwerp en aanverwante thema's.\n")
    return "\n".join(out)


def placement_teacher_markdown(
    track: dict[str, Any],
    rules: dict[str, Any],
    for_docx: bool = False,
) -> str:
    """Build placement teacher booklet Markdown.

    Note: ``for_docx`` is retained in the signature for backward compatibility;
    real DOCX page breaks are now always emitted cleanly.
    """
    _ = for_docx
    cefr = track["cefr_level"]
    oc = track["outcomes"]
    band_sep = "<br/>"
    out: list[str] = []
    out.append(f"# Docenten- & Antwoordenmap — {_escape_md_inline(track['name'])}\n")
    out.append(
        "> **VERTROUWELIJK — ALLEEN VOOR DOCENTEN**  \n"
        "> Bevat antwoordsleutels, luistertranscripten, 100-puntenrubrics en het plaatsingsformulier.\n"
    )
    out.append("## 1. Beslismodel & Plaatsingsregels\n")
    out.append("| Gemiddelde score (4 vaardigheden) | Plaatsingsadvies |\n|---|---|")
    out.append(
        f"| **≥ {rules['promote_min_pct']}%** | Doorplaatsen naar **{_escape_table_cell(oc['promote'])}** |"
    )
    out.append(
        f"| **{rules['keep_min_pct']}% – {rules['promote_min_pct'] - 1}%** | Plaatsen op **{_escape_table_cell(oc['keep'])}** |"
    )
    out.append(
        f"| **< {rules['demote_below_pct']}%** | Plaatsen op **{_escape_table_cell(oc['demote'])}** |\n"
    )

    # Reading answer key
    out.append(f"## 2. Antwoordsleutel — Reading ({cefr})\n")
    total_r = sum(q["points"] for p in track["reading"]["passages"] for q in p["questions"])
    out.append(f"*Totaal: {total_r} punten. Percentage = (behaalde punten / {total_r}) × 100%.*\n")
    out.append("| Nr. | Tekst | Antwoord | Ptn | Toelichting |\n|---|---|---|---:|---|")
    q_num = 1
    for p in track["reading"]["passages"]:
        for q in p["questions"]:
            out.append(
                f"| {q_num} | {_escape_table_cell(str(p['id']).upper())} | **{_escape_table_cell(q['answer'])}** | "
                f"{q['points']} | {_escape_table_cell(q.get('explanation', ''))} |"
            )
            q_num += 1
    out.append("")

    # Listening transcripts & answer key
    out.append(f"## 3. Luistertranscripten & Antwoordsleutel — Listening ({cefr})\n")
    total_l = sum(q["points"] for lt in track["listening"]["tracks"] for q in lt["questions"])
    out.append(f"*Totaal: {total_l} punten. Percentage = (behaalde punten / {total_l}) × 100%.*\n")
    lq_num = 1
    for lt in track["listening"]["tracks"]:
        out.append(
            f"### {_escape_md_inline(lt['title'])} (`dist/audio/niveaumeting/{lt['audio_filename']}`)\n"
        )
        out.append(f"**Intro:** *{_escape_md_inline(lt['intro_text'])}*\n")
        for line in lt["dialogue"]:
            out.append(
                f"- **{_escape_md_inline(line['speaker'])}:** {_escape_md_inline(line['text'])}"
            )
        out.append("\n| Nr. | Antwoord | Ptn | Toelichting |\n|---|---|---:|---|")
        for q in lt["questions"]:
            out.append(
                f"| {lq_num} | **{_escape_table_cell(q['answer'])}** | {q['points']} | "
                f"{_escape_table_cell(q.get('explanation', ''))} |"
            )
            lq_num += 1
        out.append("")

    # Writing Rubric
    out.append('<div class="page-break"></div>\n')
    out.append(f"## 4. Beoordelingsrubric — Writing ({cefr}) · 100 punten (= %)\n")
    out.append("| Criterium | Max | Niveaubeschrijvingen |\n|---|---:|---|")
    for c in track["writing"]["rubric"]["criteria"]:
        desc = band_sep.join(
            f"**{b['points']}p ({_escape_table_cell(b['label'])}):** {_escape_table_cell(b['description'])}"
            for b in c["bands"]
        )
        out.append(f"| **{_escape_table_cell(c['name'])}** | {c['max_points']} | {desc} |")
    out.append("")

    # Speaking guide & rubric
    s = track["speaking"]
    out.append('<div class="page-break"></div>\n')
    out.append(f"## 5. Assessorinstructie & Rubric — Speaking ({cefr}) · 100 punten (= %)\n")
    out.append(f"> **Assessornotitie:** {_escape_md_inline(s['assessor_notes'])}\n")
    out.append("**Voorbeeld-vervolgvragen (Part 2):**\n")
    for fq in s["part2_questions"]:
        out.append(f"- {_escape_md_inline(fq)}")
    out.append("\n| Criterium | Max | Niveaubeschrijvingen |\n|---|---:|---|")
    for c in s["rubric"]["criteria"]:
        desc = band_sep.join(
            f"**{b['points']}p ({_escape_table_cell(b['label'])}):** {_escape_table_cell(b['description'])}"
            for b in c["bands"]
        )
        out.append(f"| **{_escape_table_cell(c['name'])}** | {c['max_points']} | {desc} |")
    out.append("")

    # Placement score sheet on its own clean page
    out.append('<div class="page-break"></div>\n')
    out.append("## 6. Score- & Plaatsingsformulier (per student)\n")
    out.append(
        "| Gegevens | Invullen |\n|---|---|\n"
        "| **Naam student** | |\n"
        "| **Studentnummer / Klas** | |\n"
        "| **Datum / Assessor** | |\n"
    )
    out.append(
        "| Vaardigheid | Ruwe score | Percentage (%) |\n|---|---|---|\n"
        f"| Lezen ({cefr}) | ___ / {total_r} | ___ % |\n"
        f"| Luisteren ({cefr}) | ___ / {total_l} | ___ % |\n"
        f"| Schrijven ({cefr}) | ___ / 100 | ___ % |\n"
        f"| Spreken ({cefr}) | ___ / 100 | ___ % |\n"
        "| **Gemiddelde Niveaumeting** | | **___ %** |\n"
        f"| **Definitieve plaatsing** | `{oc['demote']}` / `{oc['keep']}` / `{oc['promote']}` | Paraaf docent: |\n"
    )
    return "\n".join(out)


def build_placement_docs(
    out_dir: Path | None = None,
    content_dir: Path | None = None,
) -> list[Path]:
    print("Building placement test documents (Niveaumeting B1 & B2)...")
    cdir = Path(content_dir) if content_dir is not None else CONTENT
    target_dir = Path(out_dir) if out_dir is not None else (DOCS_OUT / "niveaumeting")
    placement = json.loads(
        (cdir / "niveaumeting" / "niveaumeting_config.json").read_text(encoding="utf-8")
    )
    rules = placement["scoring_rules"]
    written: list[Path] = []

    for track in placement["tracks"]:
        cefr = track["cefr_level"]
        slug = "B1_Regulier" if track["id"] == "regulier_b1" else "B2_Hoog"

        # Student booklet
        s_md = placement_student_markdown(track)
        s_body = md_to_html(re.sub(r"^# .+\n+", "", s_md, count=1))
        s_stem = target_dir / f"Niveaumeting_{slug}_Student"
        render_pdf(
            s_body,
            s_stem.with_suffix(".pdf"),
            f"Niveaumeting Engels — {cefr}",
            f"{track['name']} · Studentenboekje (Lezen, Luisteren, Schrijven & Spreken)",
            f"Studentenversie · ERK {cefr}",
            cefr,
            lang="nl",
        )
        render_docx_from_markdown(
            s_md,
            s_stem.with_suffix(".docx"),
            f"Niveaumeting Engels — {cefr}",
            f"{track['name']} · Studentenboekje",
            f"Studentenversie · ERK {cefr}",
            cefr,
            lang="nl",
        )
        written.extend([s_stem.with_suffix(".pdf"), s_stem.with_suffix(".docx")])
        print(f"  [done] {s_stem.name}.pdf & .docx")

        # Teacher & Answer key booklet
        t_md = placement_teacher_markdown(track, rules)
        t_body = md_to_html(re.sub(r"^# .+\n+", "", t_md, count=1))
        t_stem = target_dir / f"Niveaumeting_{slug}_Docent_Antwoorden"
        render_pdf(
            t_body,
            t_stem.with_suffix(".pdf"),
            f"Niveaumeting {cefr} — Docenten- & Antwoordenmap",
            f"Antwoordsleutels, Transcripten, Rubrics & Plaatsingsformulier ({track['name']})",
            f"Docentenmap · Vertrouwelijk · ERK {cefr}",
            "docent",
            lang="nl",
        )
        render_docx_from_markdown(
            t_md,
            t_stem.with_suffix(".docx"),
            f"Niveaumeting {cefr} — Docenten- & Antwoordenmap",
            "Antwoordsleutels, Transcripten, Rubrics & Plaatsingsformulier",
            f"Docentenmap · Vertrouwelijk · ERK {cefr}",
            "docent",
            lang="nl",
        )
        written.extend([t_stem.with_suffix(".pdf"), t_stem.with_suffix(".docx")])
        print(f"  [done] {t_stem.name}.pdf & .docx")

    return written


# ---------------------------------------------------------------------------
# 5-Deliverable Level Builder
# ---------------------------------------------------------------------------


def build_level_docs(
    level_id: str,
    out_dir: Path | None = None,
    level_data: dict[str, Any] | None = None,
    curriculum_meta: dict[str, Any] | None = None,
    content_dir: Path | None = None,
) -> list[Path]:
    """Emit all 5 PDF + 5 DOCX deliverables (10 files) for one level package."""
    cdir = Path(content_dir) if content_dir is not None else CONTENT
    data = level_data if level_data is not None else load_level(level_id, content_dir=cdir)
    meta = (
        curriculum_meta
        if curriculum_meta is not None
        else json.loads((cdir / "curriculum_meta.json").read_text(encoding="utf-8"))
    )

    meta_levels = {lvl["id"]: lvl for lvl in meta.get("levels", [])}
    if level_id not in meta_levels:
        raise ValueError(f"Level '{level_id}' not found in curriculum_meta.json.")
    meta_level = meta_levels[level_id]
    global_rules = meta.get("rules", {})

    cefr = meta_level["code"]
    name = data.get("name", meta_level.get("name", ""))
    prog = data.get("progression_label", meta_level.get("progression_label", ""))
    mode = data.get("instruction_language_mode", "en_with_nl_grammar")
    labels = _get_labels(mode)

    target_dir = Path(out_dir) if out_dir is not None else (DOCS_OUT / level_id)
    target_dir.mkdir(parents=True, exist_ok=True)
    print(f"Building level documents for {cefr} ({name}) into {target_dir}...")

    cefr_tag = "CEFR" if labels["is_en_curriculum"] else "ERK"
    student_tag = "CEFR" if labels["is_en_student"] else "ERK"

    deliverables: list[tuple[str, str, str, str, str, str, str]] = [
        (
            f"{cefr}_01_Curriculum_Overzicht",
            level_curriculum_markdown(data, meta_level, global_rules),
            f"{labels['curriculum_title']} — {cefr} ({name})",
            f"{prog} · Engels op Niveau",
            f"{labels['curriculum_badge']} · {cefr_tag} {cefr}",
            cefr,
            labels["curriculum_lang"],
        ),
        (
            f"{cefr}_02_Studentenbundel",
            level_student_workbook_markdown(data, meta_level),
            f"{labels['student_title']} — {cefr} ({name})",
            f"{prog} · Engels op Niveau",
            f"{labels['student_badge']} · {student_tag} {cefr}",
            cefr,
            labels["student_lang"],
        ),
        (
            f"{cefr}_03_Beoordelingsboekje",
            level_assessment_booklet_markdown(data, meta_level, global_rules),
            f"{labels['assessment_title']} — {cefr} ({name})",
            f"{prog} · Portfolio & 100p Rubrics",
            f"{labels['assessment_badge']} · {cefr_tag} {cefr}",
            cefr,
            labels["assessment_lang"],
        ),
        (
            f"{cefr}_04_Docenten_en_Toetsmap",
            level_teacher_pack_markdown(data, meta_level, global_rules),
            f"Docenten- & Toetsmap — Niveau {cefr} ({name})",
            f"Antwoordsleutels, Toetsen, Luistertranscripten & Rubrics ({prog})",
            f"Docentenmap · Vertrouwelijk · ERK {cefr}",
            "docent",
            "nl",
        ),
        (
            f"{cefr}_05_Afsluitende_Toets_Student",
            level_final_exam_student_markdown(data, meta_level, global_rules),
            f"{labels['exam_title']} — {cefr} ({name})",
            f"{prog} · Reading, Listening, Writing & Speaking",
            f"{labels['exam_badge']} · {student_tag} {cefr}",
            cefr,
            labels["exam_lang"],
        ),
    ]

    written: list[Path] = []
    for stem_name, md_text, title, subtitle, badge, theme, lang in deliverables:
        stem = target_dir / stem_name
        md_body = re.sub(r"^# .+\n+", "", md_text, count=1)
        body_html = md_to_html(md_body)
        pdf_path = stem.with_suffix(".pdf")
        docx_path = stem.with_suffix(".docx")
        render_pdf(body_html, pdf_path, title, subtitle, badge, theme, lang=lang)
        render_docx_from_markdown(md_text, docx_path, title, subtitle, badge, theme, lang=lang)
        written.extend([pdf_path, docx_path])
        print(f"  [done] {stem_name}.pdf & .docx")

    return written


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Build PDF and DOCX document bundles for Engels op Niveau."
    )
    parser.add_argument(
        "--only",
        choices=["algemeen", "niveaumeting", "a2", "b1", "b2", "c1"],
        default=None,
        help="Build only the specified target (default: algemeen, niveaumeting, and all discovered levels).",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=None,
        help="Optional base output directory (defaults to dist/docs/).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    base_out: Path | None = Path(args.out_dir) if args.out_dir is not None else None

    try:
        if args.only is None:
            build_general_docs(out_dir=(base_out / "algemeen") if base_out else None)
            build_placement_docs(out_dir=(base_out / "niveaumeting") if base_out else None)
            for lvl in discover_levels():
                build_level_docs(lvl, out_dir=(base_out / lvl) if base_out else None)
        elif args.only == "algemeen":
            build_general_docs(out_dir=(base_out / "algemeen") if base_out else None)
        elif args.only == "niveaumeting":
            build_placement_docs(out_dir=(base_out / "niveaumeting") if base_out else None)
        else:
            lvl = args.only
            if lvl not in discover_levels():
                print(
                    f"Error: Level '{lvl}' content not found in {CONTENT / lvl}.",
                    file=sys.stderr,
                )
                return 1
            build_level_docs(lvl, out_dir=(base_out / lvl) if base_out else None)
    except (LevelLoadError, FileNotFoundError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    dest = base_out if base_out is not None else DOCS_OUT
    print(f"All requested documents built successfully into {dest}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
