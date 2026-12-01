#!/usr/bin/env python3
"""Generate publication-grade PDF and editable DOCX bundles from content/."""

import html
import json
import re
from pathlib import Path

import markdown
from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Pt, RGBColor
from weasyprint import HTML

ROOT = Path(__file__).resolve().parent.parent
CONTENT = ROOT / "content"
DOCS_OUT = ROOT / "dist" / "docs"

THEME_COLORS = {
    "algemeen": ("#1E3A5F", "#EFF6FF"),
    "A2": ("#D97706", "#FEF3C7"),
    "B1": ("#15803D", "#DCFCE7"),
    "B2": ("#1D4ED8", "#DBEAFE"),
    "C1": ("#6D28D9", "#EDE9FE"),
    "docent": ("#991B1B", "#FEE2E2"),
}


def build_css(accent: str, accent_bg: str, doc_title: str, badge_text: str) -> str:
    safe_title = doc_title.replace('"', "'")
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
        content: "CC BY-SA 4.0 · 100% Eigen & Rechtenvrij";
        font-family: "DejaVu Sans", Arial, sans-serif;
        font-size: 8pt;
        color: #94A3B8;
    }}
    @bottom-right {{
        content: "Pagina " counter(page) " van " counter(pages);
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
    border-collapse: collapse;
    margin: 12px 0 16px 0;
    font-size: 9pt;
}}
thead {{ display: table-header-group; }}
tr {{ break-inside: avoid; }}
th {{
    background: {accent};
    color: #FFFFFF;
    text-align: left;
    padding: 7px 9px;
    border: 1px solid {accent};
    font-weight: bold;
}}
td {{
    padding: 6px 9px;
    border: 1px solid #CBD5E1;
    vertical-align: top;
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
    font-size: 9pt;
}}
"""


def render_pdf(body_html: str, out_pdf: Path, title: str, subtitle: str, badge: str, theme_key: str) -> None:
    accent, accent_bg = THEME_COLORS.get(theme_key, THEME_COLORS["algemeen"])
    css = build_css(accent, accent_bg, title, badge)
    full_html = f"""<!DOCTYPE html>
<html lang="nl">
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
    out_pdf.parent.mkdir(parents=True, exist_ok=True)
    HTML(string=full_html).write_pdf(str(out_pdf))


def hex_to_rgb(hex_color: str) -> RGBColor:
    h = hex_color.lstrip("#")
    return RGBColor(int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def set_cell_shading(cell, fill_hex: str) -> None:
    tcPr = cell._tc.get_or_add_tcPr()
    shd = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{fill_hex.lstrip("#")}"/>')
    tcPr.append(shd)


def set_table_borders(table) -> None:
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


def add_inline_formatted(paragraph, text: str) -> None:
    """Render simple **bold**, *italic*, and `code` spans into a python-docx paragraph."""
    tokens = re.split(r"(\*\*.*?\*\*|\*[^*]+?\*|`[^`]+?`)", text)
    for tok in tokens:
        if not tok:
            continue
        if tok.startswith("**") and tok.endswith("**"):
            r = paragraph.add_run(tok[2:-2])
            r.bold = True
        elif tok.startswith("*") and tok.endswith("*"):
            r = paragraph.add_run(tok[1:-1])
            r.italic = True
        elif tok.startswith("`") and tok.endswith("`"):
            r = paragraph.add_run(tok[1:-1])
            r.font.name = "Consolas"
            r.font.size = Pt(9)
        else:
            paragraph.add_run(tok)


def render_docx_from_markdown(md_text: str, out_docx: Path, title: str, subtitle: str, badge: str, theme_key: str) -> None:
    accent_hex, _ = THEME_COLORS.get(theme_key, THEME_COLORS["algemeen"])
    accent_rgb = hex_to_rgb(accent_hex)

    doc = Document()
    for section in doc.sections:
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
        ftr.text = "CC BY-SA 4.0 · 100% Eigen & Rechtenvrij"
        ftr.runs[0].font.size = Pt(8)
        ftr.runs[0].font.color.rgb = RGBColor(148, 163, 184)

    style = doc.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(10.5)
    style.font.color.rgb = RGBColor(30, 41, 59)

    # Banner table at top
    banner = doc.add_table(rows=1, cols=1)
    banner.alignment = WD_TABLE_ALIGNMENT.CENTER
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
    i = 0
    while i < len(lines):
        line = lines[i].rstrip()
        if not line.strip() or line.strip() == "---":
            i += 1
            continue
        # Skip duplicate top-level H1 if identical to banner title
        if line.startswith("# ") and i < 3:
            i += 1
            continue
        if line.startswith("# "):
            p = doc.add_heading(level=1)
            r = p.add_run(line[2:].strip())
            r.font.color.rgb = accent_rgb
            i += 1
        elif line.startswith("## "):
            p = doc.add_heading(level=2)
            r = p.add_run(line[3:].strip())
            r.font.color.rgb = accent_rgb
            i += 1
        elif line.startswith("### "):
            p = doc.add_heading(level=3)
            r = p.add_run(line[4:].strip())
            r.font.color.rgb = RGBColor(15, 23, 42)
            i += 1
        elif line.startswith("> "):
            quote_lines = []
            while i < len(lines) and lines[i].startswith("> "):
                quote_lines.append(lines[i][2:].strip())
                i += 1
            p = doc.add_paragraph()
            p.paragraph_format.left_indent = Cm(0.6)
            add_inline_formatted(p, " ".join(quote_lines))
        elif line.startswith("|"):
            tbl_lines = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                tbl_lines.append(lines[i].strip())
                i += 1
            rows = []
            for tl in tbl_lines:
                parts = [c.strip() for c in tl.strip("|").split("|")]
                if all(re.match(r"^:?-{2,}:?$", c) for c in parts):
                    continue
                rows.append(parts)
            if rows:
                ncols = max(len(r) for r in rows)
                table = doc.add_table(rows=len(rows), cols=ncols)
                table.alignment = WD_TABLE_ALIGNMENT.CENTER
                set_table_borders(table)
                for r_idx, row_vals in enumerate(rows):
                    for c_idx in range(ncols):
                        val = row_vals[c_idx] if c_idx < len(row_vals) else ""
                        c = table.cell(r_idx, c_idx)
                        p = c.paragraphs[0]
                        p.paragraph_format.space_before = Pt(2)
                        p.paragraph_format.space_after = Pt(2)
                        if r_idx == 0:
                            set_cell_shading(c, accent_hex)
                            r = p.add_run(re.sub(r"\*\*(.*?)\*\*", r"\1", val))
                            r.bold = True
                            r.font.size = Pt(9)
                            r.font.color.rgb = RGBColor(255, 255, 255)
                        else:
                            if r_idx % 2 == 0:
                                set_cell_shading(c, "F8FAFC")
                            parts_br = val.split("<br/>")
                            for b_i, sub in enumerate(parts_br):
                                target_p = p if b_i == 0 else c.add_paragraph()
                                target_p.paragraph_format.space_before = Pt(1)
                                target_p.paragraph_format.space_after = Pt(2)
                                add_inline_formatted(target_p, sub.strip())
                                for run in target_p.runs:
                                    run.font.size = Pt(9)
                doc.add_paragraph("")
        elif re.match(r"^[-*] ", line):
            p = doc.add_paragraph(style="List Bullet")
            add_inline_formatted(p, line[2:].strip())
            i += 1
        elif re.match(r"^\d+\.\s+", line):
            text = re.sub(r"^\d+\.\s+", "", line).strip()
            p = doc.add_paragraph(style="List Number")
            add_inline_formatted(p, text)
            i += 1
        else:
            p = doc.add_paragraph()
            add_inline_formatted(p, line)
            i += 1

    out_docx.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out_docx))


def build_general_docs() -> None:
    print("Building general documents (Deel 0)...")
    items = [
        (
            CONTENT / "algemeen" / "studiehandleiding.md",
            DOCS_OUT / "algemeen" / "01_Studiehandleiding_Engels_op_Niveau",
            "Studiehandleiding — Engels op Niveau",
            "MBO-breed Niveaugroepenpakket (ERK A2, B1, B2 & C1)",
            "Student & Team · Algemeen",
            "algemeen",
        ),
        (
            CONTENT / "algemeen" / "docentenhandleiding.md",
            DOCS_OUT / "algemeen" / "02_Docentenhandleiding_Niveaugroepen",
            "Docentenhandleiding — Niveaugroepen in de Praktijk",
            "Organisatie, 4-weekse Niveaumeting, Portfolioregie & AI-proof Toetsen",
            "Docentenhandleiding",
            "algemeen",
        ),
        (
            CONTENT / "algemeen" / "sjabloon_beroepsspecifiek.md",
            DOCS_OUT / "algemeen" / "03_Sjabloon_Beroepsspecifiek_Engels",
            "Sjabloon Beroepsspecifiek Engels & Examentraining",
            "Invulbaar koppelingsdocument voor MBO-opleidingsteams",
            "Sjabloon · Opleidingsteam",
            "algemeen",
        ),
    ]
    for src, stem, title, subtitle, badge, theme in items:
        md_text = src.read_text(encoding="utf-8")
        # Strip leading H1 so cover banner holds the title cleanly
        md_body = re.sub(r"^# .+\n+", "", md_text, count=1)
        body_html = markdown.markdown(md_body, extensions=["tables", "fenced_code"])
        render_pdf(body_html, stem.with_suffix(".pdf"), title, subtitle, badge, theme)
        render_docx_from_markdown(md_text, stem.with_suffix(".docx"), title, subtitle, badge, theme)
        print(f"  [done] {stem.name}.pdf & .docx")


def placement_student_markdown(track: dict) -> str:
    cefr = track["cefr_level"]
    out = []
    out.append(f"# Niveaumeting Engels — {track['name']} (Studentenboekje)\n")
    out.append(
        f"> **Doelgroep:** {track['target_group']}  \n"
        f"> **Onderdelen:** Lezen ({track['reading']['duration_minutes']} min), Luisteren ({track['listening']['duration_minutes']} min), "
        f"Schrijven ({track['writing']['duration_minutes']} min) & Spreken ({track['speaking']['duration_minutes']} min).\n"
    )
    out.append("| Gegevens student | Invullen |\n|---|---|\n| **Naam student** | |\n| **Studentnummer / Klas** | |\n| **Datum** | |\n")

    # Part 1: Reading
    out.append(f"## Onderdeel 1 — Reading ({cefr}) · {track['reading']['duration_minutes']} minuten\n")
    out.append(f"{track['reading']['instructions_student']}\n")
    q_num = 1
    for p in track["reading"]["passages"]:
        out.append(f"### {p['title']} *({p['source_type']})*\n")
        for para in p["text"].split("\n\n"):
            out.append(f"> {para.replace(chr(10), '  ' + chr(10) + '> ')}\n")
        out.append(f"### Questions — {p['title']}\n")
        for q in p["questions"]:
            out.append(f"**{q_num}. {q['prompt']}** *({q['points']} pt)*\n")
            if q.get("options"):
                for opt in q["options"]:
                    out.append(f"- {opt}")
            else:
                out.append("- *Answer:* __________________________________________________")
            out.append("")
            q_num += 1

    # Part 2: Listening (clean page break for Week 2 handout)
    out.append('<div class="page-break"></div>\n')
    out.append(f"## Onderdeel 2 — Listening ({cefr}) · {track['listening']['duration_minutes']} minuten\n")
    out.append(f"{track['listening']['instructions_student']}\n")
    lq_num = 1
    for lt in track["listening"]["tracks"]:
        out.append(f"### {lt['title']}\n")
        for q in lt["questions"]:
            out.append(f"**{lq_num}. {q['prompt']}** *({q['points']} pt)*\n")
            if q.get("options"):
                for opt in q["options"]:
                    out.append(f"- {opt}")
            else:
                out.append("- *Answer:* __________________________________________________")
            out.append("")
            lq_num += 1

    # Part 3: Writing (clean page break for Week 3 handout)
    w = track["writing"]
    out.append('<div class="page-break"></div>\n')
    out.append(f"## Onderdeel 3 — Writing ({cefr}) · {w['duration_minutes']} minuten\n")
    out.append(f"> **AI- & Hulpmiddelenbeleid:** {w['ai_policy']}\n")
    out.append(f"### Task: {w['prompt_title']} ({w['word_range']})\n")
    out.append(f"{w['scenario']}\n")
    out.append("**Make sure your text includes all of the following:**\n")
    for req in w["requirements"]:
        out.append(f"- {req}")
    out.append("\n*Schrijf je tekst uit op het verstrekte schrijfblad of in de afgeschermde toetsomgeving.*\n")

    # Part 4: Speaking (clean page break for Week 4 handout)
    s = track["speaking"]
    out.append('<div class="page-break"></div>\n')
    out.append(f"## Onderdeel 4 — Speaking ({cefr}) · {s['duration_minutes']} minuten\n")
    out.append(f"**Format:** {s['format']} *(Voorbereidingstijd: {s['preparation_minutes']} min op papier)*\n")
    out.append("### Part 1 — Prepared Pitch / Standpoint\n")
    out.append(f"{s['part1_pitch']['instructions']}\n")
    for card in s["part1_pitch"]["cards"]:
        out.append(f"- {card}")
    out.append("\n### Part 2 — Spontaneous Follow-up Conversation\n")
    out.append("Na jouw pitch stelt de docent 3 tot 4 vervolgvragen over jouw onderwerp en aanverwante thema's.\n")
    return "\n".join(out)


def placement_teacher_markdown(track: dict, rules: dict, for_docx: bool = False) -> str:
    cefr = track["cefr_level"]
    oc = track["outcomes"]
    band_sep = "<br/>"
    out = []
    out.append(f"# Docenten- & Antwoordenmap — {track['name']}\n")
    out.append(
        "> **VERTROUWELIJK — ALLEEN VOOR DOCENTEN**  \n"
        "> Bevat antwoordsleutels, luistertranscripten, 100-puntenrubrics en het plaatsingsformulier.\n"
    )
    out.append("## 1. Beslismodel & Plaatsingsregels\n")
    out.append("| Gemiddelde score (4 vaardigheden) | Plaatsingsadvies |\n|---|---|")
    out.append(f"| **≥ {rules['promote_min_pct']}%** | Doorplaatsen naar **{oc['promote']}** |")
    out.append(f"| **{rules['keep_min_pct']}% – {rules['promote_min_pct'] - 1}%** | Plaatsen op **{oc['keep']}** |")
    out.append(f"| **< {rules['demote_below_pct']}%** | Plaatsen op **{oc['demote']}** |\n")

    # Reading answer key
    out.append(f"## 2. Antwoordsleutel — Reading ({cefr})\n")
    total_r = sum(q["points"] for p in track["reading"]["passages"] for q in p["questions"])
    out.append(f"*Totaal: {total_r} punten. Percentage = (behaalde punten / {total_r}) × 100%.*\n")
    out.append("| Nr. | Tekst | Antwoord | Ptn | Toelichting |\n|---|---|---|---:|---|")
    q_num = 1
    for p in track["reading"]["passages"]:
        for q in p["questions"]:
            out.append(f"| {q_num} | {p['id'].upper()} | **{q['answer']}** | {q['points']} | {q.get('explanation', '')} |")
            q_num += 1
    out.append("")

    # Listening transcripts & answer key
    out.append(f"## 3. Luistertranscripten & Antwoordsleutel — Listening ({cefr})\n")
    total_l = sum(q["points"] for lt in track["listening"]["tracks"] for q in lt["questions"])
    out.append(f"*Totaal: {total_l} punten. Percentage = (behaalde punten / {total_l}) × 100%.*\n")
    lq_num = 1
    for lt in track["listening"]["tracks"]:
        out.append(f"### {lt['title']} (`dist/audio/niveaumeting/{lt['audio_filename']}`)\n")
        out.append(f"**Intro:** *{lt['intro_text']}*\n")
        for line in lt["dialogue"]:
            out.append(f"- **{line['speaker']}:** {line['text']}")
        out.append("\n| Nr. | Antwoord | Ptn | Toelichting |\n|---|---|---:|---|")
        for q in lt["questions"]:
            out.append(f"| {lq_num} | **{q['answer']}** | {q['points']} | {q.get('explanation', '')} |")
            lq_num += 1
        out.append("")

    # Writing Rubric
    if not for_docx:
        out.append('<div class="page-break"></div>\n')
    out.append(f"## 4. Beoordelingsrubric — Writing ({cefr}) · 100 punten (= %)\n")
    out.append("| Criterium | Max | Niveaubeschrijvingen |\n|---|---:|---|")
    for c in track["writing"]["rubric"]["criteria"]:
        desc = band_sep.join(f"**{b['points']}p ({b['label']}):** {b['description']}" for b in c["bands"])
        out.append(f"| **{c['name']}** | {c['max_points']} | {desc} |")
    out.append("")

    # Speaking guide & rubric
    s = track["speaking"]
    if not for_docx:
        out.append('<div class="page-break"></div>\n')
    out.append(f"## 5. Assessorinstructie & Rubric — Speaking ({cefr}) · 100 punten (= %)\n")
    out.append(f"> **Assessornotitie:** {s['assessor_notes']}\n")
    out.append("**Voorbeeld-vervolgvragen (Part 2):**\n")
    for fq in s["part2_questions"]:
        out.append(f"- {fq}")
    out.append("\n| Criterium | Max | Niveaubeschrijvingen |\n|---|---:|---|")
    for c in s["rubric"]["criteria"]:
        desc = band_sep.join(f"**{b['points']}p ({b['label']}):** {b['description']}" for b in c["bands"])
        out.append(f"| **{c['name']}** | {c['max_points']} | {desc} |")
    out.append("")

    # Placement score sheet on its own clean page
    if not for_docx:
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


def build_placement_docs() -> None:
    print("Building placement test documents (Niveaumeting B1 & B2)...")
    placement = json.loads((CONTENT / "niveaumeting" / "niveaumeting_config.json").read_text(encoding="utf-8"))
    rules = placement["scoring_rules"]

    for track in placement["tracks"]:
        cefr = track["cefr_level"]
        slug = "B1_Regulier" if track["id"] == "regulier_b1" else "B2_Hoog"

        # Student booklet
        s_md = placement_student_markdown(track)
        s_md_docx = s_md.replace('<div class="page-break"></div>\n', "")
        s_body = markdown.markdown(re.sub(r"^# .+\n+", "", s_md, count=1), extensions=["tables"])
        s_stem = DOCS_OUT / "niveaumeting" / f"Niveaumeting_{slug}_Student"
        render_pdf(
            s_body,
            s_stem.with_suffix(".pdf"),
            f"Niveaumeting Engels — {cefr}",
            f"{track['name']} · Studentenboekje (Lezen, Luisteren, Schrijven & Spreken)",
            f"Studentenversie · ERK {cefr}",
            cefr,
        )
        render_docx_from_markdown(
            s_md_docx,
            s_stem.with_suffix(".docx"),
            f"Niveaumeting Engels — {cefr}",
            f"{track['name']} · Studentenboekje",
            f"Studentenversie · ERK {cefr}",
            cefr,
        )
        print(f"  [done] {s_stem.name}.pdf & .docx")

        # Teacher & Answer key booklet
        t_md_pdf = placement_teacher_markdown(track, rules, for_docx=False)
        t_md_docx = placement_teacher_markdown(track, rules, for_docx=True)
        t_body = markdown.markdown(re.sub(r"^# .+\n+", "", t_md_pdf, count=1), extensions=["tables"])
        t_stem = DOCS_OUT / "niveaumeting" / f"Niveaumeting_{slug}_Docent_Antwoorden"
        render_pdf(
            t_body,
            t_stem.with_suffix(".pdf"),
            f"Niveaumeting {cefr} — Docenten- & Antwoordenmap",
            f"Antwoordsleutels, Transcripten, Rubrics & Plaatsingsformulier ({track['name']})",
            f"Docentenmap · Vertrouwelijk · ERK {cefr}",
            "docent",
        )
        render_docx_from_markdown(
            t_md_docx,
            t_stem.with_suffix(".docx"),
            f"Niveaumeting {cefr} — Docenten- & Antwoordenmap",
            "Antwoordsleutels, Transcripten, Rubrics & Plaatsingsformulier",
            f"Docentenmap · Vertrouwelijk · ERK {cefr}",
            "docent",
        )
        print(f"  [done] {t_stem.name}.pdf & .docx")


def main() -> int:
    build_general_docs()
    build_placement_docs()
    print("All documents built successfully into dist/docs/.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
