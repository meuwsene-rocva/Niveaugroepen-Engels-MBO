#!/usr/bin/env python3
"""Generate Canvas Common Cartridge 1.1 (.imscc) packages with QTI 1.2 quizzes and rubrics.

Supports both the 4-week placement assessment (``00_Niveaumeting_Engels_MBO.imscc``)
and the 7-module level courses (``01_Niveau_A2_Starters.imscc`` through
``04_Niveau_C1_Perfectionist.imscc``).
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
import zipfile
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

import markdown

try:
    from level_loader import LEVEL_ORDER, discover_levels, load_level
except ImportError:
    from scripts.level_loader import LEVEL_ORDER, discover_levels, load_level

ROOT = Path(__file__).resolve().parent.parent
CONTENT = ROOT / "content"
AUDIO_DIR = ROOT / "dist" / "audio"
CANVAS_OUT = ROOT / "dist" / "canvas"

LEVEL_IMSCC_META: dict[str, tuple[str, str, str]] = {
    "a2": ("01_Niveau_A2_Starters.imscc", "ENG-A2-STARTERS", "nl"),
    "b1": ("02_Niveau_B1_Apprentice.imscc", "ENG-B1-APPRENTICE", "nl"),
    "b2": ("03_Niveau_B2_Mastery.imscc", "ENG-B2-MASTERY", "en"),
    "c1": ("04_Niveau_C1_Perfectionist.imscc", "ENG-C1-PERFECTIONIST", "en"),
}

MCQ_PREFIX_RE = re.compile(r"^([A-Za-z])[\.\)]\s+")

MODULE_SUBMISSION_TYPES: dict[str, str] = {
    "speaking_rubric": "none",
    "speaking_writing_test": "on_paper",
    "dictation_and_speaking": "on_paper",
    "writing_rubric": "on_paper",
    "script_and_live_rubric": "online_upload",
}

BOOK_SUBMISSION_TYPES: dict[str, str] = {
    "in_class_book_check": "on_paper",
    "in_class_book_test": "on_paper",
    "interview_rubric": "none",
    "speaking_rubric": "none",
    "written_plus_oral_defence": "online_upload",
}


def xml_escape(text: Any) -> str:
    """Escape text safely for XML/HTML attribute and text contexts."""
    return html.escape(str(text), quote=True)


def sanitize_ident(raw: str) -> str:
    """Sanitize a string into a safe Canvas/IMSCC XML identifier."""
    return re.sub(r"[^a-zA-Z0-9_-]+", "_", str(raw)).strip("_") or "item"


def _display_path(path: Path) -> str:
    try:
        return str(path.relative_to(ROOT))
    except ValueError:
        return str(path)


def _md_to_html(md_text: str) -> str:
    return markdown.markdown(md_text, extensions=["tables", "fenced_code"])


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


def _md_cell(value: Any) -> str:
    """Escape raw HTML, pipes, and newlines safely for Markdown pipe tables."""
    text = str(value if value is not None else "").strip()
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _escape_md_inline(text)
    text = text.replace("|", r"\|")
    text = text.replace("\n", "<br/>")
    return text


def _md_code_cell(value: Any) -> str:
    """Render a code-styled Markdown table cell safely without leaking ``\\|`` backslashes."""
    text = str(value if value is not None else "").strip()
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    escaped = xml_escape(text).replace("|", "&#124;").replace("\n", "<br/>")
    return f"<code>{escaped}</code>"


def _collect_level_ai_policies(level: dict[str, Any], level_id: str) -> dict[str, str]:
    """Collect level-defined English AI-proof policy strings indexed by portfolio item ID."""
    buckets: dict[str, list[str]] = {}

    def _add(item_id: str | None, policy: Any) -> None:
        if not item_id or not policy:
            return
        text = str(policy).strip()
        if not text:
            return
        vals = buckets.setdefault(item_id, [])
        if text not in vals:
            vals.append(text)

    for mod in level.get("modules") or []:
        if isinstance(mod, dict):
            _add(mod.get("id"), mod.get("ai_policy"))
    for vt in level.get("vocabulary_tests") or []:
        if isinstance(vt, dict) and level_id:
            _add(f"{level_id}_vocab", vt.get("ai_policy"))
    for cm in level.get("collocation_modules") or []:
        if isinstance(cm, dict):
            ctest = cm.get("test")
            if isinstance(ctest, dict):
                _add(cm.get("portfolio_item_id"), ctest.get("ai_policy"))
    for gt in level.get("grammar_tests") or []:
        if isinstance(gt, dict):
            _add(gt.get("portfolio_item_id"), gt.get("ai_policy"))
    for st in level.get("erk_subtests") or []:
        if isinstance(st, dict) and level_id:
            _add(f"{level_id}_skills", st.get("ai_policy"))
    for ba in level.get("book_assignments") or []:
        if isinstance(ba, dict):
            _add(ba.get("id"), ba.get("ai_policy"))

    result = {item_id: "; ".join(vals) for item_id, vals in buckets.items() if vals}
    if level_id and f"{level_id}_skills" not in result:
        result[f"{level_id}_skills"] = (
            "Supervised practice and skills assessments preparing for the Final Exam."
        )
    return result


def _paragraphs_html(text: str) -> str:
    paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
    return "".join(f"<p>{xml_escape(par)}</p>" for par in paragraphs)


def make_wiki_html(
    title: str,
    body_html: str,
    ident: str | None = None,
    published: bool = True,
) -> str:
    """Build a Canvas WikiPage/Assignment HTML document with safe metadata headers."""
    safe_ident = sanitize_ident(ident if ident is not None else title.lower())
    workflow_state = "active" if published else "unpublished"
    return f"""<html>
<head>
<meta http-equiv="Content-Type" content="text/html; charset=utf-8"/>
<title>{xml_escape(title)}</title>
<meta name="identifier" content="{safe_ident}"/>
<meta name="editing_roles" content="teachers"/>
<meta name="workflow_state" content="{workflow_state}"/>
</head>
<body>
{body_html}
</body>
</html>
"""


def build_qti_quiz(
    quiz_id: str,
    title: str,
    intro_html: str,
    questions: list[dict[str, Any]],
    time_limit: int | None = None,
    quiz_type: str = "assignment",
    allowed_attempts: int = 1,
    show_correct_answers: bool = False,
    shuffle_answers: bool = False,
    published: bool = False,
    lang: str = "nl",
) -> tuple[str, str]:
    """Return ``(qti_xml, assessment_meta_xml)`` for a Canvas QTI 1.2 quiz.

    Supports ``mcq``, ``true_false``, ``fill_blank`` (Canvas ``short_answer_question``),
    and ``short_answer`` (Canvas ``essay_question``). Raises ``ValueError`` on empty
    question lists, unknown question types, duplicate option keys, unresolved answer
    keys, or empty fill-in-the-blank / model answers.
    """
    if not questions:
        raise ValueError(f"Quiz '{quiz_id}' cannot be built with an empty questions list.")

    if lang == "nl":
        q_label, model_label, expl_label = "Vraag", "Modelantwoord", "Toelichting"
    elif lang == "en":
        q_label, model_label, expl_label = "Question", "Model answer", "Explanation"
    else:
        raise ValueError(f"Unsupported quiz language '{lang}'; expected 'nl' or 'en'.")

    safe_quiz_id = sanitize_ident(quiz_id)
    items_xml: list[str] = []
    seen_qids: set[str] = set()
    total_pts = 0.0

    for idx, q in enumerate(questions, 1):
        raw_qid = str(q.get("id", "")).strip()
        if not raw_qid:
            raise ValueError(f"Quiz '{quiz_id}' question #{idx} is missing a non-empty 'id'.")
        safe_qid = sanitize_ident(raw_qid)
        if safe_qid in seen_qids:
            raise ValueError(f"Quiz '{quiz_id}' has duplicate sanitized question id '{safe_qid}'.")
        seen_qids.add(safe_qid)

        pts = float(q.get("points", 1))
        pts_str = f"{pts:.1f}"
        total_pts += pts
        qtype = q.get("type")

        section_prefix = ""
        section_label = str(q.get("section_label") or "").strip()
        if section_label:
            section_prefix = f"<p><em>{html.escape(section_label)}</em></p>"
        prompt_inner = (
            f"{section_prefix}<p><strong>{q_label} {idx}.</strong> "
            f"{html.escape(str(q['prompt']))}</p>"
        )
        prompt_html = xml_escape(prompt_inner)
        explanation = str(q.get("explanation") or "").strip()

        fb_xml = ""
        if show_correct_answers and explanation:
            expl_html = xml_escape(
                f"<p><strong>{expl_label}:</strong> {html.escape(explanation)}</p>"
            )
            fb_xml = (
                "\n        <itemfeedback ident=\"general_fb\">\n"
                f"          <flow_mat><material><mattext texttype=\"text/html\">{expl_html}</mattext></material></flow_mat>\n"
                "        </itemfeedback>"
            )

        if qtype == "mcq":
            opts = q.get("options") or []
            if not opts:
                raise ValueError(f"MCQ question '{raw_qid}' in quiz '{quiz_id}' has no options.")
            ans = str(q.get("answer", "")).strip()
            resp_labels: list[str] = []
            seen_opt_keys: set[str] = set()
            correct_ident = ""

            for o_idx, raw_opt in enumerate(opts, 1):
                opt = str(raw_opt)
                ident = f"opt_{o_idx}"
                match = MCQ_PREFIX_RE.match(opt)
                opt_key = match.group(1).strip() if match else opt.split(".")[0].strip()
                norm_key = opt_key.upper()
                if not norm_key or norm_key in seen_opt_keys:
                    raise ValueError(
                        f"MCQ question '{raw_qid}' in quiz '{quiz_id}' has duplicate or empty option key '{opt_key}'."
                    )
                seen_opt_keys.add(norm_key)
                if norm_key == ans.upper():
                    correct_ident = ident
                resp_labels.append(
                    f"""            <response_label ident="{ident}">
              <material><mattext texttype="text/plain">{xml_escape(opt)}</mattext></material>
            </response_label>"""
                )

            if not correct_ident:
                raise ValueError(
                    f"MCQ question '{raw_qid}' in quiz '{quiz_id}': answer '{ans}' did not match any option key."
                )

            resp_str = "\n".join(resp_labels)
            items_xml.append(
                f"""      <item ident="{safe_qid}" title="{q_label} {idx}">
        <itemmetadata>
          <qtimetadata>
            <qtimetadatafield><fieldlabel>question_type</fieldlabel><fieldentry>multiple_choice_question</fieldentry></qtimetadatafield>
            <qtimetadatafield><fieldlabel>points_possible</fieldlabel><fieldentry>{pts_str}</fieldentry></qtimetadatafield>
          </qtimetadata>
        </itemmetadata>
        <presentation>
          <material><mattext texttype="text/html">{prompt_html}</mattext></material>
          <response_lid ident="response1" rcardinality="Single">
            <render_choice>
{resp_str}
            </render_choice>
          </response_lid>
        </presentation>
        <resprocessing>
          <outcomes><decvar maxvalue="100" minvalue="0" varname="SCORE" vartype="Decimal"/></outcomes>
          <respcondition continue="No">
            <conditionvar><varequal respident="response1">{correct_ident}</varequal></conditionvar>
            <setvar action="Set" varname="SCORE">100</setvar>
          </respcondition>
        </resprocessing>{fb_xml}
      </item>"""
            )

        elif qtype == "true_false":
            opts = q.get("options", ["True", "False"])
            if not opts:
                raise ValueError(
                    f"True/False question '{raw_qid}' in quiz '{quiz_id}' has no options."
                )
            ans = str(q.get("answer", "")).strip()
            resp_labels = []
            seen_tf: set[str] = set()
            correct_ident = ""

            for o_idx, raw_opt in enumerate(opts, 1):
                opt = str(raw_opt)
                ident = f"opt_{o_idx}"
                opt_key = opt.strip()
                norm_key = opt_key.lower()
                if not norm_key or norm_key in seen_tf:
                    raise ValueError(
                        f"True/False question '{raw_qid}' in quiz '{quiz_id}' has duplicate or empty option '{opt_key}'."
                    )
                seen_tf.add(norm_key)
                if norm_key == ans.lower():
                    correct_ident = ident
                resp_labels.append(
                    f"""            <response_label ident="{ident}">
              <material><mattext texttype="text/plain">{xml_escape(opt)}</mattext></material>
            </response_label>"""
                )

            if not correct_ident:
                raise ValueError(
                    f"True/False question '{raw_qid}' in quiz '{quiz_id}': answer '{ans}' did not match any option."
                )

            resp_str = "\n".join(resp_labels)
            items_xml.append(
                f"""      <item ident="{safe_qid}" title="{q_label} {idx}">
        <itemmetadata>
          <qtimetadata>
            <qtimetadatafield><fieldlabel>question_type</fieldlabel><fieldentry>true_false_question</fieldentry></qtimetadatafield>
            <qtimetadatafield><fieldlabel>points_possible</fieldlabel><fieldentry>{pts_str}</fieldentry></qtimetadatafield>
          </qtimetadata>
        </itemmetadata>
        <presentation>
          <material><mattext texttype="text/html">{prompt_html}</mattext></material>
          <response_lid ident="response1" rcardinality="Single">
            <render_choice>
{resp_str}
            </render_choice>
          </response_lid>
        </presentation>
        <resprocessing>
          <outcomes><decvar maxvalue="100" minvalue="0" varname="SCORE" vartype="Decimal"/></outcomes>
          <respcondition continue="No">
            <conditionvar><varequal respident="response1">{correct_ident}</varequal></conditionvar>
            <setvar action="Set" varname="SCORE">100</setvar>
          </respcondition>
        </resprocessing>{fb_xml}
      </item>"""
            )

        elif qtype == "fill_blank":
            raw_candidates = [str(q.get("answer", "")).strip()]
            for extra in q.get("accepted_answers") or []:
                raw_candidates.append(str(extra).strip())

            candidates: list[str] = []
            seen_lower: set[str] = set()
            for cand in raw_candidates:
                if not cand:
                    continue
                low = cand.lower()
                if low not in seen_lower:
                    seen_lower.add(low)
                    candidates.append(cand)

            if not candidates:
                raise ValueError(
                    f"Fill-blank question '{raw_qid}' in quiz '{quiz_id}' has no non-empty accepted answers."
                )

            varequal_lines = "\n".join(
                f'              <varequal respident="response1" case="No">{xml_escape(cand)}</varequal>'
                for cand in candidates
            )
            items_xml.append(
                f"""      <item ident="{safe_qid}" title="{q_label} {idx}">
        <itemmetadata>
          <qtimetadata>
            <qtimetadatafield><fieldlabel>question_type</fieldlabel><fieldentry>short_answer_question</fieldentry></qtimetadatafield>
            <qtimetadatafield><fieldlabel>points_possible</fieldlabel><fieldentry>{pts_str}</fieldentry></qtimetadatafield>
          </qtimetadata>
        </itemmetadata>
        <presentation>
          <material><mattext texttype="text/html">{prompt_html}</mattext></material>
          <response_str ident="response1" rcardinality="Single">
            <render_fib>
              <response_label ident="answer1" rshuffle="No"/>
            </render_fib>
          </response_str>
        </presentation>
        <resprocessing>
          <outcomes><decvar maxvalue="100" minvalue="0" varname="SCORE" vartype="Decimal"/></outcomes>
          <respcondition continue="No">
            <conditionvar>
{varequal_lines}
            </conditionvar>
            <setvar action="Set" varname="SCORE">100</setvar>
          </respcondition>
        </resprocessing>{fb_xml}
      </item>"""
            )

        elif qtype == "short_answer":
            ans = str(q.get("answer", "")).strip()
            if not ans:
                raise ValueError(
                    f"Short-answer question '{raw_qid}' in quiz '{quiz_id}' has an empty model answer."
                )
            sa_fb_xml = ""
            if show_correct_answers:
                model_inner = f"<p><strong>{model_label}:</strong> {html.escape(ans)}</p>"
                if explanation:
                    model_inner += (
                        f"<p><strong>{expl_label}:</strong> {html.escape(explanation)}</p>"
                    )
                model_ans = xml_escape(model_inner)
                sa_fb_xml = (
                    '\n        <itemfeedback ident="general_fb">\n'
                    f'          <flow_mat><material><mattext texttype="text/html">{model_ans}</mattext></material></flow_mat>\n'
                    "        </itemfeedback>"
                )
            items_xml.append(
                f"""      <item ident="{safe_qid}" title="{q_label} {idx}">
        <itemmetadata>
          <qtimetadata>
            <qtimetadatafield><fieldlabel>question_type</fieldlabel><fieldentry>essay_question</fieldentry></qtimetadatafield>
            <qtimetadatafield><fieldlabel>points_possible</fieldlabel><fieldentry>{pts_str}</fieldentry></qtimetadatafield>
          </qtimetadata>
        </itemmetadata>
        <presentation>
          <material><mattext texttype="text/html">{prompt_html}</mattext></material>
          <response_str ident="response1" rcardinality="Single">
            <render_fib><response_label ident="answer1" rshuffle="No"/></render_fib>
          </response_str>
        </presentation>
        <resprocessing>
          <outcomes><decvar maxvalue="100" minvalue="0" varname="SCORE" vartype="Decimal"/></outcomes>
        </resprocessing>{sa_fb_xml}
      </item>"""
            )

        else:
            raise ValueError(
                f"Unsupported question type '{qtype}' for question '{raw_qid}' in quiz '{quiz_id}'."
            )

    cc_maxattempts = str(allowed_attempts) if allowed_attempts > 0 else "unlimited"
    qti_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<questestinterop xmlns="http://www.imsglobal.org/xsd/ims_qtiasiv1p2">
  <assessment ident="{safe_quiz_id}" title="{xml_escape(title)}">
    <qtimetadata>
      <qtimetadatafield><fieldlabel>cc_maxattempts</fieldlabel><fieldentry>{cc_maxattempts}</fieldentry></qtimetadatafield>
    </qtimetadata>
    <section ident="root_section">
{chr(10).join(items_xml)}
    </section>
  </assessment>
</questestinterop>
"""

    time_limit_block = (
        f"  <time_limit>{int(time_limit)}</time_limit>\n"
        if time_limit is not None
        else ""
    )
    meta_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<quiz identifier="{safe_quiz_id}" xmlns="http://canvas.instructure.com/xsd/cccv1p0">
  <title>{xml_escape(title)}</title>
  <description>{xml_escape(intro_html)}</description>
  <quiz_type>{xml_escape(quiz_type)}</quiz_type>
{time_limit_block}  <allowed_attempts>{int(allowed_attempts)}</allowed_attempts>
  <points_possible>{total_pts:.1f}</points_possible>
  <scoring_policy>keep_highest</scoring_policy>
  <shuffle_answers>{"true" if shuffle_answers else "false"}</shuffle_answers>
  <show_correct_answers>{"true" if show_correct_answers else "false"}</show_correct_answers>
  <published>{"true" if published else "false"}</published>
  <workflow_state>{"published" if published else "unpublished"}</workflow_state>
</quiz>
"""
    return qti_xml, meta_xml


def build_rubric_xml(rubrics: list[tuple[str, str, dict[str, Any]]]) -> str:
    """Serialize Canvas ``course_settings/rubrics.xml`` from ``(id, title, rubric_dict)`` tuples."""
    blocks: list[str] = []
    for rid, title, rubric in rubrics:
        safe_rid = sanitize_ident(rid)
        crit_xml: list[str] = []
        for idx, c in enumerate(rubric["criteria"], 1):
            ratings: list[str] = []
            for b_idx, b in enumerate(c["bands"], 1):
                ratings.append(
                    f"""          <rating>
            <id>{safe_rid}_c{idx}_r{b_idx}</id>
            <description>{xml_escape(b['label'])}</description>
            <long_description>{xml_escape(b['description'])}</long_description>
            <points>{float(b['points']):.1f}</points>
          </rating>"""
                )
            crit_xml.append(
                f"""      <criterion>
        <criterion_id>{safe_rid}_c{idx}</criterion_id>
        <points>{float(c['max_points']):.1f}</points>
        <description>{xml_escape(c['name'])}</description>
        <ratings>
{chr(10).join(ratings)}
        </ratings>
      </criterion>"""
            )
        blocks.append(
            f"""  <rubric identifier="{safe_rid}">
    <title>{xml_escape(title)}</title>
    <points_possible>{float(rubric['total_points']):.1f}</points_possible>
    <criteria>
{chr(10).join(crit_xml)}
    </criteria>
  </rubric>"""
        )
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<rubrics xmlns="http://canvas.instructure.com/xsd/cccv1p0">
{chr(10).join(blocks)}
</rubrics>
"""


class CanvasCartridgeBuilder:
    """Reusable builder for Canvas Common Cartridge 1.1 (``.imscc``) packages."""

    def __init__(
        self,
        course_id: str,
        course_code: str,
        title: str,
        lang: str = "nl",
    ) -> None:
        self.course_id = sanitize_ident(course_id)
        self.course_code = course_code
        self.title = title
        self.lang = lang
        self.files: dict[str, bytes] = {}
        self.resources_xml: list[str] = []
        self.modules: list[dict[str, Any]] = []
        self.rubrics: dict[str, tuple[str, dict[str, Any]]] = {}
        self._resource_ids: set[str] = set()
        self._module_ids: set[str] = set()
        self._embedded_audio: dict[str, str] = {}
        self._used_rubric_refs: set[str] = set()

    def _register_resource_id(self, ident: str) -> str:
        safe = sanitize_ident(ident)
        if safe in self._resource_ids:
            raise ValueError(f"Duplicate Canvas resource identifier '{safe}'.")
        self._resource_ids.add(safe)
        return safe

    def register_rubric(self, rubric_id: str, title: str, rubric: dict[str, Any]) -> str:
        safe = sanitize_ident(rubric_id)
        if safe in self.rubrics:
            raise ValueError(f"Duplicate Canvas rubric identifier '{safe}'.")
        self.rubrics[safe] = (title, rubric)
        return safe

    def embed_audio(
        self,
        mp3_path: Path,
        track_id: str,
        audio_filename: str,
        lang: str | None = None,
    ) -> str:
        """Embed an MP3 file once into ``web_resources/audio/`` and return HTML.

        When ``mp3_path`` does not exist on disk, logs a warning and returns a
        localized notice WITHOUT emitting ``$IMS-CC-FILEBASE$/audio/...`` so
        IMSCC referential integrity is never violated.
        """
        effective_lang = lang or self.lang
        if audio_filename in self._embedded_audio:
            return (
                '<p><audio controls="controls">'
                f'<source src="$IMS-CC-FILEBASE$/audio/{xml_escape(audio_filename)}" '
                'type="audio/mpeg"/></audio></p>'
            )

        if mp3_path.exists():
            web_path = f"web_resources/audio/{audio_filename}"
            escaped_web_path = xml_escape(web_path)
            res_audio_id = self._register_resource_id(f"audio_{track_id}")
            self.files[web_path] = mp3_path.read_bytes()
            self.resources_xml.append(
                f"""    <resource identifier="{res_audio_id}" type="webcontent" href="{escaped_web_path}">
      <file href="{escaped_web_path}"/>
    </resource>"""
            )
            self._embedded_audio[audio_filename] = res_audio_id
            return (
                '<p><audio controls="controls">'
                f'<source src="$IMS-CC-FILEBASE$/audio/{xml_escape(audio_filename)}" '
                'type="audio/mpeg"/></audio></p>'
            )

        print(f"  [warn] Missing MP3 {mp3_path} — omitting $IMS-CC-FILEBASE$ audio embed")
        if effective_lang == "en":
            return f"<p><em>Audio ({xml_escape(audio_filename)}) not yet generated.</em></p>"
        return f"<p><em>Audio ({xml_escape(audio_filename)}) nog niet gegenereerd.</em></p>"

    def add_html_page(
        self,
        ident: str,
        filename: str,
        title: str,
        body_html: str,
        *,
        published: bool = True,
    ) -> dict[str, str]:
        safe_id = self._register_resource_id(ident)
        path = f"wiki_content/{filename}"
        escaped_path = xml_escape(path)
        self.files[path] = make_wiki_html(
            title,
            body_html,
            ident=safe_id,
            published=published,
        ).encode("utf-8")
        self.resources_xml.append(
            f"""    <resource identifier="{safe_id}" type="webcontent" href="{escaped_path}">
      <file href="{escaped_path}"/>
    </resource>"""
        )
        return {
            "ident": f"item_{safe_id}",
            "ref": safe_id,
            "title": title,
            "content_type": "WikiPage",
            "workflow_state": "active" if published else "unpublished",
        }

    def add_wiki_page(
        self,
        ident: str,
        filename: str,
        title: str,
        md_text: str,
        *,
        published: bool = True,
    ) -> dict[str, str]:
        body_html = _md_to_html(md_text)
        return self.add_html_page(ident, filename, title, body_html, published=published)

    def add_quiz(
        self,
        quiz_id: str,
        title: str,
        intro_html: str,
        questions: list[dict[str, Any]],
        *,
        item_title: str | None = None,
        time_limit: int | None = None,
        quiz_type: str = "assignment",
        allowed_attempts: int = 1,
        show_correct_answers: bool = False,
        shuffle_answers: bool = False,
        published: bool = False,
        lang: str | None = None,
    ) -> dict[str, str]:
        safe_qid = self._register_resource_id(quiz_id)
        meta_id = self._register_resource_id(f"{safe_qid}_meta")
        qti_xml, meta_xml = build_qti_quiz(
            safe_qid,
            title,
            intro_html,
            questions,
            time_limit=time_limit,
            quiz_type=quiz_type,
            allowed_attempts=allowed_attempts,
            show_correct_answers=show_correct_answers,
            shuffle_answers=shuffle_answers,
            published=published,
            lang=lang or self.lang,
        )
        self.files[f"{safe_qid}/{safe_qid}.xml"] = qti_xml.encode("utf-8")
        self.files[f"{safe_qid}/assessment_meta.xml"] = meta_xml.encode("utf-8")
        self.resources_xml.append(
            f"""    <resource identifier="{safe_qid}" type="imsqti_xmlv1p2/imscc_xmlv1p1/assessment">
      <file href="{safe_qid}/{safe_qid}.xml"/>
      <dependency identifierref="{meta_id}"/>
    </resource>
    <resource identifier="{meta_id}" type="associatedcontent/imscc_xmlv1p1/learning-application-resource" href="{safe_qid}/assessment_meta.xml">
      <file href="{safe_qid}/assessment_meta.xml"/>
    </resource>"""
        )
        return {
            "ident": f"item_{safe_qid}",
            "ref": safe_qid,
            "title": item_title or title,
            "content_type": "Quizzes::Quiz",
            "workflow_state": "active" if published else "unpublished",
        }

    def add_assignment(
        self,
        ident: str,
        title: str,
        body_html: str,
        *,
        submission_type: str = "on_paper",
        rubric_id: str | None = None,
        points_possible: float = 100.0,
        published: bool = True,
    ) -> dict[str, str]:
        safe_id = self._register_resource_id(ident)
        rubric_block = ""
        if rubric_id is not None:
            safe_rubric_id = sanitize_ident(rubric_id)
            if safe_rubric_id not in self.rubrics:
                raise ValueError(
                    f"Assignment '{safe_id}' references unregistered rubric_id '{rubric_id}'."
                )
            self._used_rubric_refs.add(safe_rubric_id)
            rubric_block = (
                f"  <rubric_identifierref>{safe_rubric_id}</rubric_identifierref>\n"
                "  <rubric_use_for_grading>true</rubric_use_for_grading>\n"
            )

        html_path = f"assignments/{safe_id}/assignment.html"
        settings_path = f"assignments/{safe_id}/assignment_settings.xml"
        self.files[html_path] = make_wiki_html(
            title,
            body_html,
            ident=safe_id,
            published=published,
        ).encode("utf-8")

        ws_assign = "published" if published else "unpublished"
        settings_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<assignment identifier="{safe_id}" xmlns="http://canvas.instructure.com/xsd/cccv1p0">
  <title>{xml_escape(title)}</title>
  <points_possible>{float(points_possible):.1f}</points_possible>
  <grading_type>points</grading_type>
  <submission_types>{xml_escape(submission_type)}</submission_types>
  <workflow_state>{ws_assign}</workflow_state>
{rubric_block}</assignment>
"""
        self.files[settings_path] = settings_xml.encode("utf-8")
        self.resources_xml.append(
            f"""    <resource identifier="{safe_id}" type="associatedcontent/imscc_xmlv1p1/learning-application-resource" href="{html_path}">
      <file href="{html_path}"/>
      <file href="{settings_path}"/>
    </resource>"""
        )
        return {
            "ident": f"item_{safe_id}",
            "ref": safe_id,
            "title": title,
            "content_type": "Assignment",
            "workflow_state": "active" if published else "unpublished",
        }

    def add_module(
        self,
        mod_id: str,
        title: str,
        items: list[dict[str, str]],
        *,
        published: bool = True,
    ) -> None:
        safe_mod_id = sanitize_ident(mod_id)
        if safe_mod_id in self._module_ids:
            raise ValueError(f"Duplicate Canvas module identifier '{safe_mod_id}'.")
        self._module_ids.add(safe_mod_id)
        self.modules.append(
            {
                "id": safe_mod_id,
                "title": title,
                "items": list(items),
                "published": published,
            }
        )

    def write_imscc(self, out_path: Path) -> Path:
        """Validate all rubrics and XML payloads, then write a deterministic ``.imscc`` archive."""
        missing_rubrics = sorted(self._used_rubric_refs - set(self.rubrics))
        if missing_rubrics:
            raise ValueError(
                f"Cartridge '{self.course_id}' references missing rubrics: {', '.join(missing_rubrics)}"
            )

        files_to_zip: dict[str, bytes] = dict(self.files)
        resources: list[str] = list(self.resources_xml)

        rubrics_list = [(rid, rtitle, rdict) for rid, (rtitle, rdict) in self.rubrics.items()]
        files_to_zip["course_settings/rubrics.xml"] = build_rubric_xml(rubrics_list).encode("utf-8")

        mod_meta_blocks: list[str] = []
        org_items: list[str] = []
        for pos, m in enumerate(self.modules, 1):
            sub_meta: list[str] = []
            sub_org: list[str] = []
            for i_pos, it in enumerate(m["items"], 1):
                sub_meta.append(
                    f"""      <item identifier="{it['ident']}">
        <content_type>{it['content_type']}</content_type>
        <workflow_state>{it['workflow_state']}</workflow_state>
        <title>{xml_escape(it['title'])}</title>
        <identifierref>{it['ref']}</identifierref>
        <position>{i_pos}</position>
      </item>"""
                )
                sub_org.append(
                    f"""        <item identifier="{it['ident']}" identifierref="{it['ref']}">
          <title>{xml_escape(it['title'])}</title>
        </item>"""
                )
            mod_ws = "active" if m["published"] else "unpublished"
            mod_meta_blocks.append(
                f"""  <module identifier="{m['id']}">
    <title>{xml_escape(m['title'])}</title>
    <workflow_state>{mod_ws}</workflow_state>
    <position>{pos}</position>
    <items>
{chr(10).join(sub_meta)}
    </items>
  </module>"""
            )
            org_items.append(
                f"""      <item identifier="{m['id']}">
        <title>{xml_escape(m['title'])}</title>
{chr(10).join(sub_org)}
      </item>"""
            )

        files_to_zip["course_settings/module_meta.xml"] = (
            f"""<?xml version="1.0" encoding="UTF-8"?>
<modules xmlns="http://canvas.instructure.com/xsd/cccv1p0">
{chr(10).join(mod_meta_blocks)}
</modules>
""".encode("utf-8")
        )

        files_to_zip["course_settings/course_settings.xml"] = (
            f"""<?xml version="1.0" encoding="UTF-8"?>
<course identifier="{self.course_id}" xmlns="http://canvas.instructure.com/xsd/cccv1p0">
  <title>{xml_escape(self.title)}</title>
  <course_code>{xml_escape(self.course_code)}</course_code>
  <license>cc_attribution_share_alike</license>
</course>
""".encode("utf-8")
        )

        resources.append(
            """    <resource identifier="res_course_settings" type="associatedcontent/imscc_xmlv1p1/learning-application-resource" href="course_settings/course_settings.xml">
      <file href="course_settings/course_settings.xml"/>
      <file href="course_settings/module_meta.xml"/>
      <file href="course_settings/rubrics.xml"/>
    </resource>"""
        )

        manifest = f"""<?xml version="1.0" encoding="UTF-8"?>
<manifest identifier="{self.course_id}_cc11"
  xmlns="http://www.imsglobal.org/xsd/imsccv1p1/imscp_v1p1"
  xmlns:lom="http://ltsc.ieee.org/xsd/imsccv1p1/LOM/resource"
  xmlns:lomimscc="http://ltsc.ieee.org/xsd/imsccv1p1/LOM/manifest">
  <metadata>
    <schema>IMS Common Cartridge</schema>
    <schemaversion>1.1.0</schemaversion>
    <lomimscc:lom>
      <lomimscc:general>
        <lomimscc:title><lomimscc:string>{xml_escape(self.title)}</lomimscc:string></lomimscc:title>
      </lomimscc:general>
    </lomimscc:lom>
  </metadata>
  <organizations>
    <organization identifier="org_1" structure="rooted-hierarchy">
      <item identifier="LearningModules">
{chr(10).join(org_items)}
      </item>
    </organization>
  </organizations>
  <resources>
{chr(10).join(resources)}
  </resources>
</manifest>
"""
        files_to_zip["imsmanifest.xml"] = manifest.encode("utf-8")

        for fname, raw in files_to_zip.items():
            if fname.endswith(".xml"):
                ET.fromstring(raw)

        out_path.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for fname, raw in sorted(files_to_zip.items()):
                zf.writestr(fname, raw)

        size_kb = out_path.stat().st_size / 1024
        print(f"  [done] {_display_path(out_path)} ({size_kb:.1f} KB, {len(files_to_zip)} files inside)")
        return out_path


def _format_questions_key_md(questions: list[dict[str, Any]], heading: str | None = None) -> list[str]:
    lines: list[str] = []
    if heading:
        lines.append(f"### {_escape_md_inline(heading)}")
    for q in questions:
        extras = ""
        accepted = q.get("accepted_answers") or []
        if accepted:
            extras = f" *(also accepted: {', '.join(_escape_md_inline(a) for a in accepted)})*"
        expl = _escape_md_inline(q.get("explanation", ""))
        lines.append(
            f"- **{_escape_md_inline(q['id'])}** (`{q['type']}`, {q.get('points', 1)}p): "
            f"**{_escape_md_inline(q['answer'])}**{extras} — {expl}"
        )
    lines.append("")
    return lines


def _format_transcript_md(track: dict[str, Any]) -> list[str]:
    lines = [
        f"### {_escape_md_inline(track['title'])} (`{track['audio_filename']}`)",
        f"*Intro:* {_escape_md_inline(track['intro_text'])}",
        "",
    ]
    for line in track["dialogue"]:
        lines.append(
            f"- **{_escape_md_inline(line['speaker'])}:** {_escape_md_inline(line['text'])}"
        )
    lines.append("")
    return lines


def _format_weights_html(weights: dict[str, int] | None, lang: str) -> str:
    if not weights:
        return ""
    label = "Weighting" if lang == "en" else "Weging"
    parts = [f"<li><strong>{xml_escape(k.replace('_', ' '))}</strong>: {int(v)}%</li>" for k, v in weights.items()]
    return f"<p><strong>{label}:</strong></p><ul>{''.join(parts)}</ul>"


def build_placement_imscc(
    *,
    content_dir: Path = CONTENT,
    audio_dir: Path = AUDIO_DIR,
    canvas_out: Path = CANVAS_OUT,
) -> Path:
    """Build ``00_Niveaumeting_Engels_MBO.imscc`` for the 4-week placement assessment."""
    print("Building Canvas Common Cartridge (.imscc) for Niveaumeting...")
    placement = json.loads(
        (content_dir / "niveaumeting" / "niveaumeting_config.json").read_text(encoding="utf-8")
    )
    out_imscc = canvas_out / "00_Niveaumeting_Engels_MBO.imscc"

    builder = CanvasCartridgeBuilder(
        course_id="engels_op_niveau_niveaumeting",
        course_code="ENG-NIVEAUMETING",
        title="Engels op Niveau (MBO) — Niveaumeting",
        lang="nl",
    )

    # Module 0: Algemeen & Uitleg
    m0_items: list[dict[str, str]] = []
    studie_path = content_dir / "algemeen" / "studiehandleiding.md"
    docent_path = content_dir / "algemeen" / "docentenhandleiding.md"
    if studie_path.exists():
        m0_items.append(
            builder.add_wiki_page(
                "res_studiehandleiding",
                "studiehandleiding.html",
                "Studiehandleiding — Engels op Niveau (Student)",
                studie_path.read_text(encoding="utf-8"),
                published=True,
            )
        )
    if docent_path.exists():
        m0_items.append(
            builder.add_wiki_page(
                "res_docentenhandleiding",
                "docentenhandleiding.html",
                "[DOCENT] Docentenhandleiding Niveaugroepen",
                docent_path.read_text(encoding="utf-8"),
                published=False,
            )
        )
    builder.add_module("mod_algemeen", "0. Start & Uitleg Niveaugroepen", m0_items, published=True)

    # Tracks (Regulier B1 & Hoog/Tweetalig B2)
    for track in placement["tracks"]:
        tid = track["id"]
        cefr = track["cefr_level"]
        track_lang = "en" if tid == "hoog_b2" or cefr in ("B2", "C1") else "nl"
        mod_items: list[dict[str, str]] = []

        # Week 1: Reading Quiz (unpublished until teacher unlocks)
        passages_html = [f"<p>{xml_escape(track['reading']['instructions_student'])}</p>"]
        all_r_questions: list[dict[str, Any]] = []
        for p in track["reading"]["passages"]:
            passages_html.append(
                f"<h3>{xml_escape(p['title'])}</h3>{_paragraphs_html(p['text'])}<hr/>"
            )
            all_r_questions.extend(p["questions"])

        mod_items.append(
            builder.add_quiz(
                f"quiz_{tid}_reading",
                f"Niveaumeting {cefr} — Lezen (Reading)",
                "".join(passages_html),
                all_r_questions,
                item_title=f"Week 1 — Lezen ({cefr})",
                time_limit=track["reading"]["duration_minutes"],
                quiz_type="assignment",
                allowed_attempts=1,
                show_correct_answers=False,
                shuffle_answers=False,
                published=False,
                lang=track_lang,
            )
        )

        # Week 2: Listening Quiz + Embedded MP3s (unpublished until teacher unlocks)
        l_intro_parts = [f"<p>{xml_escape(track['listening']['instructions_student'])}</p>"]
        all_l_questions: list[dict[str, Any]] = []
        for lt in track["listening"]["tracks"]:
            mp3_src = audio_dir / "niveaumeting" / lt["audio_filename"]
            audio_html = builder.embed_audio(
                mp3_src,
                lt["id"],
                lt["audio_filename"],
                lang=track_lang,
            )
            l_intro_parts.append(f"<h4>{xml_escape(lt['title'])}</h4>{audio_html}")
            all_l_questions.extend(lt["questions"])

        mod_items.append(
            builder.add_quiz(
                f"quiz_{tid}_listening",
                f"Niveaumeting {cefr} — Luisteren (Listening)",
                "".join(l_intro_parts),
                all_l_questions,
                item_title=f"Week 2 — Luisteren ({cefr})",
                time_limit=track["listening"]["duration_minutes"],
                quiz_type="assignment",
                allowed_attempts=1,
                show_correct_answers=False,
                shuffle_answers=False,
                published=False,
                lang=track_lang,
            )
        )

        # Week 3: Writing Assignment + Rubric (unpublished until teacher unlocks)
        w = track["writing"]
        w_rub_id = builder.register_rubric(
            f"rubric_{tid}_writing",
            f"Rubric Niveaumeting {cefr} — Schrijven",
            w["rubric"],
        )
        req_li = "".join(f"<li>{xml_escape(r)}</li>" for r in w["requirements"])
        w_html = (
            f"<h2>{xml_escape(w['prompt_title'])} ({xml_escape(w['word_range'])})</h2>"
            f"<p><strong>AI-beleid:</strong> {xml_escape(w['ai_policy'])}</p>"
            f"<p>{xml_escape(w['scenario'])}</p>"
            f"<ul>{req_li}</ul>"
        )
        mod_items.append(
            builder.add_assignment(
                f"assign_{tid}_writing",
                f"Week 3 — Schrijven ({cefr})",
                w_html,
                submission_type="on_paper",
                rubric_id=w_rub_id,
                points_possible=100.0,
                published=False,
            )
        )

        # Week 4: Speaking Assignment + Rubric (unpublished; Part 2 & assessor notes kept confidential)
        s = track["speaking"]
        s_rub_id = builder.register_rubric(
            f"rubric_{tid}_speaking",
            f"Rubric Niveaumeting {cefr} — Spreken",
            s["rubric"],
        )
        cards_li = "".join(f"<li>{xml_escape(c)}</li>" for c in s["part1_pitch"]["cards"])
        s_html = (
            f"<h2>Speaking Assessment ({cefr}) — {s['duration_minutes']} min</h2>"
            f"<p>{xml_escape(s['format'])}</p>"
            f"<p>{xml_escape(s['part1_pitch']['instructions'])}</p>"
            f"<ul>{cards_li}</ul>"
        )
        mod_items.append(
            builder.add_assignment(
                f"assign_{tid}_speaking",
                f"Week 4 — Spreken ({cefr})",
                s_html,
                submission_type="none",
                rubric_id=s_rub_id,
                points_possible=100.0,
                published=False,
            )
        )

        # Unpublished teacher answer key, transcripts & assessor notes page
        key_lines = [
            f"# [DOCENT] Antwoordsleutel & Transcripten — {_escape_md_inline(track['name'])}\n"
        ]
        key_lines.append("## Reading Answer Keys\n")
        for p in track["reading"]["passages"]:
            key_lines.extend(_format_questions_key_md(p["questions"], heading=p["title"]))
        key_lines.append("## Listening Transcripts & Keys\n")
        for lt in track["listening"]["tracks"]:
            key_lines.extend(_format_transcript_md(lt))
            key_lines.extend(_format_questions_key_md(lt["questions"], heading=f"Antwoorden — {lt['title']}"))
        key_lines.append("## Speaking Part 2 Questions & Assessor Notes\n")
        for pq in s.get("part2_questions", []):
            key_lines.append(f"- {_escape_md_inline(pq)}")
        key_lines.append(f"\n**Assessor notes:** {_escape_md_inline(s.get('assessor_notes', ''))}\n")

        mod_items.append(
            builder.add_wiki_page(
                f"res_{tid}_teacher_key",
                f"{tid}_docent_antwoorden.html",
                f"[DOCENT] Antwoorden & Transcripten ({cefr})",
                "\n".join(key_lines),
                published=False,
            )
        )

        builder.add_module(f"mod_{tid}", track["name"], mod_items, published=True)

    return builder.write_imscc(out_imscc)


def build_level_imscc(
    level_id: str,
    *,
    content_dir: Path = CONTENT,
    audio_dir: Path = AUDIO_DIR,
    canvas_out: Path = CANVAS_OUT,
) -> Path:
    """Build a 7-module Canvas Common Cartridge (``.imscc``) for level ``a2``..``c1``."""
    if level_id not in LEVEL_IMSCC_META:
        raise ValueError(
            f"Unknown level_id '{level_id}'. Expected one of: {', '.join(LEVEL_ORDER)}."
        )

    filename, course_code, lang = LEVEL_IMSCC_META[level_id]
    print(f"Building Canvas Common Cartridge (.imscc) for level '{level_id}' ({filename})...")
    level = load_level(level_id, content_dir=content_dir)
    cefr = level["cefr_code"]
    mode = level["instruction_language_mode"]
    show_nl_support = mode in ("bilingual_nl_en", "en_with_nl_grammar")
    ai_policy_by_id = _collect_level_ai_policies(level, level_id)

    meta_path = content_dir / "curriculum_meta.json"
    curriculum_meta = (
        json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else None
    )
    meta_lvl: dict[str, Any] | None = None
    if curriculum_meta:
        for entry in curriculum_meta.get("levels", []):
            if entry.get("id") == level_id:
                meta_lvl = entry
                break

    builder = CanvasCartridgeBuilder(
        course_id=f"engels_op_niveau_{level_id}",
        course_code=course_code,
        title=level["title"],
        lang=lang,
    )

    for rubric in level["rubrics"]:
        builder.register_rubric(rubric["id"], rubric["title"], rubric)

    tracks_by_id: dict[str, dict[str, Any]] = {
        t["id"]: t for t in level["listening_tracks"]
    }

    def embed_track(track_id: str) -> str:
        track = tracks_by_id.get(track_id)
        if track is None:
            raise ValueError(
                f"Level '{level_id}': referenced audio_track_id '{track_id}' not found in listening_tracks."
            )
        mp3_src = audio_dir / level_id / track["audio_filename"]
        audio_tag = builder.embed_audio(mp3_src, track["id"], track["audio_filename"])
        return f"<h4>{xml_escape(track['title'])}</h4>{audio_tag}"

    # ------------------------------------------------------------------
    # Module 1: 1. Start & Uitleg (published=True; [DOCENT] unpublished)
    # ------------------------------------------------------------------
    m1_items: list[dict[str, str]] = []
    ls = level["lesson_structure"]
    co = level["curriculum_overview"]
    can_do = co["cefr_can_do"]

    overview_lines = [
        f"# {_escape_md_inline(level['title'])} ({_escape_md_inline(level['progression_label'])})",
        "",
        co["intro_md"],
        "",
    ]
    if lang == "en":
        overview_lines.extend(
            [
                "## Instruction Language & Lesson Structure",
                f"- **Instruction language:** {_escape_md_inline(level['instruction_language_note'])}",
                (
                    f"- **Lesson split:** {ls['total_minutes']} min total "
                    f"({ls['plenary_minutes']} min plenary + {ls['independent_minutes']} min independent work)"
                ),
                "",
                "## Progression Rules",
                "- Portfolio items pass threshold: **70%** (maximum **4** attempts per test).",
                "- Minimum time on level before Final Exam: **10 weeks**.",
                "- Final Exam (4 skills): average **>= 70%** and every individual skill **>= 40%**.",
                "",
                "## CEFR Can-Do Goals",
                "| Skill | Can-Do Statement |",
                "|---|---|",
                f"| Listening | {_md_cell(can_do['listening'])} |",
                f"| Reading | {_md_cell(can_do['reading'])} |",
                f"| Writing | {_md_cell(can_do['writing'])} |",
                f"| Speaking | {_md_cell(can_do['speaking'])} |",
                f"| Interaction | {_md_cell(can_do['interaction'])} |",
                "",
                "## Period Planning",
                "| Period | Weeks | Focus | Portfolio Targets |",
                "|---|---|---|---|",
            ]
        )
    else:
        overview_lines.extend(
            [
                "## Instructietaal & Lesopbouw",
                f"- **Instructietaal:** {_escape_md_inline(level['instruction_language_note'])}",
                (
                    f"- **Lesopbouw:** {ls['total_minutes']} min totaal "
                    f"({ls['plenary_minutes']} min plenair + {ls['independent_minutes']} min zelfstandig werken)"
                ),
                "",
                "## Doorstroomregels",
                "- Portfoliocesuur: **70%** per onderdeel (maximaal **4** pogingen per toets).",
                "- Minimale verblijfsduur op niveau vóór de Afsluitende Toets: **10 weken**.",
                "- Afsluitende Toets (4 vaardigheden): gemiddeld **>= 70%** én iedere afzonderlijke vaardigheid **>= 40%**.",
                "",
                "## ERK Can-Do Doelen",
                "| Vaardigheid | Can-Do omschrijving |",
                "|---|---|",
                f"| Luisteren (Listening) | {_md_cell(can_do['listening'])} |",
                f"| Lezen (Reading) | {_md_cell(can_do['reading'])} |",
                f"| Schrijven (Writing) | {_md_cell(can_do['writing'])} |",
                f"| Spreken (Speaking) | {_md_cell(can_do['speaking'])} |",
                f"| Gesprekken voeren (Interaction) | {_md_cell(can_do['interaction'])} |",
                "",
                "## Periodeplanning",
                "| Periode | Weken | Focus | Portfolio-doelen |",
                "|---|---|---|---|",
            ]
        )
    for pp in co["period_planning"]:
        targets = "; ".join(pp["portfolio_targets"])
        mod_lbl = f" ({pp['modules_label']})" if pp.get("modules_label") else ""
        period_cell = f"P{pp['period']}{mod_lbl}"
        overview_lines.append(
            f"| {_md_cell(period_cell)} | {_md_cell(pp['weeks'])} | "
            f"{_md_cell(pp['focus'])} | {_md_cell(targets)} |"
        )

    if meta_lvl:
        overview_lines.extend(
            [
                "",
                "## Portfolio Checklist & AI-Proof Policy"
                if lang == "en"
                else "## Portfolio-overzicht & AI-proof beleid",
                "| ID | Portfolio Item | Pass | AI-Proof Assessment |"
                if lang == "en"
                else "| ID | Portfolio-onderdeel | Cesuur | AI-proof toetsing |",
                "|---|---|---|---|",
            ]
        )
        for pitem in meta_lvl.get("portfolio_items", []):
            ai_policy = (
                ai_policy_by_id.get(pitem["id"], pitem["ai_proof"])
                if lang == "en"
                else pitem["ai_proof"]
            )
            overview_lines.append(
                f"| {_md_code_cell(pitem['id'])} | {_md_cell(pitem['title'])} | "
                f"{pitem['pass_pct']}% | {_md_cell(ai_policy)} |"
            )

    m1_items.append(
        builder.add_wiki_page(
            f"res_{level_id}_curriculum",
            f"{level_id}_curriculum_overzicht.html",
            f"Curriculum & Portfolio Overview ({cefr})"
            if lang == "en"
            else f"Curriculum- & Portfolio-overzicht ({cefr})",
            "\n".join(overview_lines),
            published=True,
        )
    )

    studie_md_path = content_dir / "algemeen" / "studiehandleiding.md"
    if studie_md_path.exists():
        m1_items.append(
            builder.add_wiki_page(
                f"res_{level_id}_studiehandleiding",
                "studiehandleiding.html",
                "Studiehandleiding — Engels op Niveau (Student)",
                studie_md_path.read_text(encoding="utf-8"),
                published=True,
            )
        )

    docent_m1_lines = [
        f"# [DOCENT] Handleiding & Niveau-overzicht — {_escape_md_inline(level['title'])} ({_escape_md_inline(cefr)})",
        "",
        f"- **Level ID:** `{level_id}` (`{level['progression_label']}`)",
        f"- **Instruction language mode:** `{level['instruction_language_mode']}`",
        f"- **Instruction language note:** {_escape_md_inline(level['instruction_language_note'])}",
        f"- **Registered 100p rubrics:** {len(level['rubrics'])}",
        f"- **Listening tracks:** {len(level['listening_tracks'])}",
        "",
        "Alle `[DOCENT]`-pagina's, summatieve portfoliotoetsen en de volledige Module 7 (Afsluitende Toets) staan standaard op **unpublished**. Publiceer summatieve toetsen uitsluitend op het afnamemoment.",
        "",
    ]
    docent_md_path = content_dir / "algemeen" / "docentenhandleiding.md"
    if docent_md_path.exists():
        docent_m1_lines.append("---\n")
        docent_m1_lines.append(docent_md_path.read_text(encoding="utf-8"))

    m1_items.append(
        builder.add_wiki_page(
            f"res_{level_id}_docent_overview",
            f"{level_id}_docent_handleiding.html",
            f"[DOCENT] Handleiding & Niveau-overzicht ({cefr})",
            "\n".join(docent_m1_lines),
            published=False,
        )
    )
    builder.add_module(f"mod_{level_id}_start", "1. Start & Uitleg", m1_items, published=True)

    # ------------------------------------------------------------------
    # Module 2: 2. Basis & Schrijven / Presenteren
    # ------------------------------------------------------------------
    m2_items: list[dict[str, str]] = []
    m2_docent_lines = [
        f"# [DOCENT] Basis & Schrijven — Instructies, Transcripten & Antwoorden ({_escape_md_inline(cefr)})\n"
    ]

    for mod in level["modules"]:
        mod_practice_qs: list[dict[str, Any]] = []
        for lesson in mod["lessons"]:
            lnum = lesson["lesson_number"]
            lesson_md_parts = [
                f"# {_escape_md_inline(mod['name'])} — Lesson {lnum}: {_escape_md_inline(lesson['title'])}"
                if lang == "en"
                else f"# {_escape_md_inline(mod['name'])} — Les {lnum}: {_escape_md_inline(lesson['title'])}",
                "",
                "## Learning Objectives" if lang == "en" else "## Leerdoelen",
                *[f"- {_escape_md_inline(obj)}" for obj in lesson["objectives"]],
                "",
                "## Theory" if lang == "en" else "## Theorie",
                lesson["theory_md"],
            ]
            if show_nl_support and lesson.get("theory_nl_support_md"):
                lesson_md_parts.extend(
                    ["", "## Nederlandse ondersteuning", lesson["theory_nl_support_md"]]
                )
            if lesson.get("model_example_md"):
                lesson_md_parts.extend(
                    [
                        "",
                        "## Model Example" if lang == "en" else "## Voorbeeld",
                        lesson["model_example_md"],
                    ]
                )
            m2_items.append(
                builder.add_wiki_page(
                    f"res_{mod['id']}_l{lnum}",
                    f"{sanitize_ident(mod['id'])}_lesson_{lnum}.html",
                    f"{mod['name']} — Lesson {lnum}: {lesson['title']}"
                    if lang == "en"
                    else f"{mod['name']} — Les {lnum}: {lesson['title']}",
                    "\n".join(lesson_md_parts),
                    published=True,
                )
            )
            mod_practice_qs.extend(lesson.get("exercises", []))

        if mod_practice_qs:
            m2_items.append(
                builder.add_quiz(
                    f"quiz_{mod['id']}_practice",
                    f"{mod['name']} — Practice" if lang == "en" else f"{mod['name']} — Oefenen",
                    f"<p>{xml_escape(mod['name'])}</p>",
                    mod_practice_qs,
                    time_limit=None,
                    quiz_type="practice_quiz",
                    allowed_attempts=-1,
                    show_correct_answers=True,
                    shuffle_answers=False,
                    published=True,
                )
            )
            m2_docent_lines.extend(
                _format_questions_key_md(mod_practice_qs, heading=f"Practice Keys — {mod['name']}")
            )

        assess = mod["assessment"]
        assign_parts = [
            f"<h2>{xml_escape(assess['title'])}</h2>",
            f"<p><strong>Duration:</strong> {assess['duration_minutes']} min</p>"
            if lang == "en"
            else f"<p><strong>Duur:</strong> {assess['duration_minutes']} min</p>",
            f"<p><strong>AI Policy:</strong> {xml_escape(mod['ai_policy'])}</p>"
            if lang == "en"
            else f"<p><strong>AI-beleid:</strong> {xml_escape(mod['ai_policy'])}</p>",
        ]
        if assess.get("word_range"):
            assign_parts.append(
                f"<p><strong>Word count:</strong> {xml_escape(assess['word_range'])}</p>"
                if lang == "en"
                else f"<p><strong>Woordaantal:</strong> {xml_escape(assess['word_range'])}</p>"
            )
        if assess.get("time_limit_desc"):
            assign_parts.append(
                f"<p><strong>Time limit:</strong> {xml_escape(assess['time_limit_desc'])}</p>"
                if lang == "en"
                else f"<p><strong>Tijdslimiet:</strong> {xml_escape(assess['time_limit_desc'])}</p>"
            )
        weights_html = _format_weights_html(assess.get("weights"), lang)
        if weights_html:
            assign_parts.append(weights_html)
        assign_parts.append(_md_to_html(assess["student_instructions_md"]))

        audio_block = ""
        if assess.get("audio_track_id"):
            audio_block = embed_track(assess["audio_track_id"])
            assign_parts.append(audio_block)

        sub_type = MODULE_SUBMISSION_TYPES.get(assess["type"], "on_paper")
        m2_items.append(
            builder.add_assignment(
                f"assign_{mod['id']}",
                f"{mod['name']} — {assess['title']}",
                "".join(assign_parts),
                submission_type=sub_type,
                rubric_id=assess["rubric_id"],
                points_possible=100.0,
                published=False,
            )
        )

        if assess.get("questions"):
            test_intro = _md_to_html(assess["student_instructions_md"]) + audio_block
            m2_items.append(
                builder.add_quiz(
                    f"quiz_{mod['id']}_test",
                    f"{assess['title']} (Test)" if lang == "en" else f"{assess['title']} (Toets)",
                    test_intro,
                    assess["questions"],
                    time_limit=assess["duration_minutes"],
                    quiz_type="assignment",
                    allowed_attempts=4,
                    show_correct_answers=False,
                    shuffle_answers=False,
                    published=False,
                )
            )
            m2_docent_lines.extend(
                _format_questions_key_md(assess["questions"], heading=f"Assessment Keys — {assess['title']}")
            )

        m2_docent_lines.append(
            f"## {_escape_md_inline(mod['name'])} — {_escape_md_inline(assess['title'])}"
        )
        m2_docent_lines.append(assess["teacher_instructions_md"])
        m2_docent_lines.append("")
        if assess.get("audio_track_id"):
            m2_docent_lines.extend(_format_transcript_md(tracks_by_id[assess["audio_track_id"]]))

    m2_items.append(
        builder.add_wiki_page(
            f"res_{level_id}_basis_docent",
            f"{level_id}_basis_docent.html",
            f"[DOCENT] Basis & Schrijven — Instructies, Transcripten & Antwoorden ({cefr})",
            "\n".join(m2_docent_lines),
            published=False,
        )
    )
    builder.add_module(
        f"mod_{level_id}_basis",
        "2. Basis & Schrijven / Presenteren",
        m2_items,
        published=True,
    )

    # ------------------------------------------------------------------
    # Module 3: 3. Vocabulaire (& Collocations on C1)
    # ------------------------------------------------------------------
    m3_items: list[dict[str, str]] = []
    m3_docent_lines = [
        f"# [DOCENT] Vocabulaire — Antwoordsleutels ({_escape_md_inline(cefr)})\n"
    ]

    for unit in level["vocabulary_units"]:
        if show_nl_support:
            u_lines = [
                f"# Unit {unit['unit_number']}: {_escape_md_inline(unit['theme'])} ({_escape_md_inline(unit['part'])})",
                "",
                "| Word | PoS | Definition (EN) | Vertaling (NL) | Example |",
                "|---|---|---|---|---|",
            ]
            for w in unit["words"]:
                u_lines.append(
                    f"| **{_md_cell(w['word'])}** | {_md_code_cell(w['pos'])} | "
                    f"{_md_cell(w['definition_en'])} | {_md_cell(w['translation_nl'])} | "
                    f"{_md_cell(w['example'])} |"
                )
        else:
            u_lines = [
                f"# Unit {unit['unit_number']}: {_escape_md_inline(unit['theme'])} ({_escape_md_inline(unit['part'])})",
                "",
                "| Word | PoS | Definition (EN) | Example |",
                "|---|---|---|---|",
            ]
            for w in unit["words"]:
                u_lines.append(
                    f"| **{_md_cell(w['word'])}** | {_md_code_cell(w['pos'])} | "
                    f"{_md_cell(w['definition_en'])} | {_md_cell(w['example'])} |"
                )
        m3_items.append(
            builder.add_wiki_page(
                f"res_{unit['id']}",
                f"{sanitize_ident(unit['id'])}.html",
                f"Unit {unit['unit_number']}: {unit['theme']} ({unit['part']})",
                "\n".join(u_lines),
                published=True,
            )
        )
        if unit.get("exercises"):
            m3_items.append(
                builder.add_quiz(
                    f"quiz_{unit['id']}_practice",
                    f"Practice: Unit {unit['unit_number']} — {unit['theme']}"
                    if lang == "en"
                    else f"Oefenen: Unit {unit['unit_number']} — {unit['theme']}",
                    f"<p>{xml_escape(unit['theme'])} ({xml_escape(unit['part'])})</p>",
                    unit["exercises"],
                    time_limit=None,
                    quiz_type="practice_quiz",
                    allowed_attempts=-1,
                    show_correct_answers=True,
                    shuffle_answers=True,
                    published=True,
                )
            )
            m3_docent_lines.extend(
                _format_questions_key_md(
                    unit["exercises"],
                    heading=f"Practice Keys — Unit {unit['unit_number']}: {unit['theme']}",
                )
            )

    for vt in level["vocabulary_tests"]:
        vt_intro = (
            f"<p><strong>AI Policy:</strong> {xml_escape(vt['ai_policy'])}</p>"
            f"<p>Pass threshold: {vt['pass_pct']}% | Duration: {vt['duration_minutes']} min</p>"
            if lang == "en"
            else f"<p><strong>AI-beleid:</strong> {xml_escape(vt['ai_policy'])}</p>"
            f"<p>Cesuur: {vt['pass_pct']}% | Duur: {vt['duration_minutes']} min</p>"
        )
        m3_items.append(
            builder.add_quiz(
                f"quiz_{vt['id']}",
                vt["title"],
                vt_intro,
                vt["questions"],
                time_limit=vt["duration_minutes"],
                quiz_type="assignment",
                allowed_attempts=4,
                show_correct_answers=False,
                shuffle_answers=False,
                published=False,
            )
        )
        m3_docent_lines.extend(
            _format_questions_key_md(vt["questions"], heading=f"Summative Test — {vt['title']}")
        )

    collocation_modules = level.get("collocation_modules", [])
    for cm in collocation_modules:
        for cl in cm["lessons"]:
            lnum = cl["lesson_number"]
            if show_nl_support:
                cl_lines = [
                    f"# {_escape_md_inline(cm['title'])} — Lesson {lnum}: {_escape_md_inline(cl['title'])}",
                    "",
                    "| Collocation | Category | Meaning (EN) | Translation (NL) | Example |",
                    "|---|---|---|---|---|",
                ]
                for col in cl["collocations"]:
                    cl_lines.append(
                        f"| **{_md_cell(col['phrase'])}** | {_md_code_cell(col['category'])} | "
                        f"{_md_cell(col['meaning_en'])} | {_md_cell(col['translation_nl'])} | "
                        f"{_md_cell(col['example'])} |"
                    )
            else:
                cl_lines = [
                    f"# {_escape_md_inline(cm['title'])} — Lesson {lnum}: {_escape_md_inline(cl['title'])}",
                    "",
                    "| Collocation | Category | Meaning (EN) | Example |",
                    "|---|---|---|---|",
                ]
                for col in cl["collocations"]:
                    cl_lines.append(
                        f"| **{_md_cell(col['phrase'])}** | {_md_code_cell(col['category'])} | "
                        f"{_md_cell(col['meaning_en'])} | {_md_cell(col['example'])} |"
                    )
            m3_items.append(
                builder.add_wiki_page(
                    f"res_{cm['id']}_l{lnum}",
                    f"{sanitize_ident(cm['id'])}_lesson_{lnum}.html",
                    f"{cm['title']} — Lesson {lnum}: {cl['title']}",
                    "\n".join(cl_lines),
                    published=True,
                )
            )
            if cl.get("exercises"):
                m3_items.append(
                    builder.add_quiz(
                        f"quiz_{cm['id']}_l{lnum}_practice",
                        f"Practice: {cm['title']} — Lesson {lnum}",
                        f"<p>{xml_escape(cl['title'])}</p>",
                        cl["exercises"],
                        time_limit=None,
                        quiz_type="practice_quiz",
                        allowed_attempts=-1,
                        show_correct_answers=True,
                        shuffle_answers=True,
                        published=True,
                    )
                )
                m3_docent_lines.extend(
                    _format_questions_key_md(
                        cl["exercises"],
                        heading=f"Practice Keys — {cm['title']} Lesson {lnum}",
                    )
                )

        ct = cm["test"]
        ct_intro = (
            f"<p><strong>AI Policy:</strong> {xml_escape(ct['ai_policy'])}</p>"
            f"<p>Pass threshold: {ct['pass_pct']}% | Duration: {ct['duration_minutes']} min</p>"
        )
        m3_items.append(
            builder.add_quiz(
                f"quiz_{ct['id']}",
                ct["title"],
                ct_intro,
                ct["questions"],
                time_limit=ct["duration_minutes"],
                quiz_type="assignment",
                allowed_attempts=4,
                show_correct_answers=False,
                shuffle_answers=False,
                published=False,
            )
        )
        m3_docent_lines.extend(
            _format_questions_key_md(ct["questions"], heading=f"Collocation Test — {ct['title']}")
        )

    m3_items.append(
        builder.add_wiki_page(
            f"res_{level_id}_vocab_docent",
            f"{level_id}_vocab_docent.html",
            f"[DOCENT] Vocabulaire — Antwoordsleutels ({cefr})",
            "\n".join(m3_docent_lines),
            published=False,
        )
    )
    m3_title = "3. Vocabulaire & Collocations" if collocation_modules else "3. Vocabulaire"
    builder.add_module(f"mod_{level_id}_vocab", m3_title, m3_items, published=True)

    # ------------------------------------------------------------------
    # Module 4: 4. Grammatica
    # ------------------------------------------------------------------
    m4_items: list[dict[str, str]] = []
    m4_docent_lines = [
        f"# [DOCENT] Grammatica — Antwoordsleutels ({_escape_md_inline(cefr)})\n"
    ]

    def add_grammar_unit(g: dict[str, Any], *, is_enrichment: bool = False) -> None:
        prefix = "[Extra] " if is_enrichment else ""
        g_lines = [
            f"# {prefix}{_escape_md_inline(g['topic'])} ({_escape_md_inline(g['part'])})",
            "",
            g["explanation_en_md"],
        ]
        if show_nl_support and g.get("explanation_nl_md"):
            g_lines.extend(["", "## Nederlandse uitleg", g["explanation_nl_md"]])
        g_lines.extend(
            [
                "",
                "## Examples" if lang == "en" else "## Voorbeelden",
                *[f"- {_escape_md_inline(ex)}" for ex in g["examples"]],
                "",
                "## Common Mistakes" if lang == "en" else "## Veelgemaakte fouten",
                "| Wrong | Right | Why |" if lang == "en" else "| Fout | Goed | Waarom |",
                "|---|---|---|",
            ]
        )
        for cm_item in g["common_mistakes"]:
            g_lines.append(
                f"| {_md_cell(cm_item['wrong'])} | {_md_cell(cm_item['right'])} | {_md_cell(cm_item['why'])} |"
            )

        m4_items.append(
            builder.add_wiki_page(
                f"res_{g['id']}",
                f"{sanitize_ident(g['id'])}.html",
                f"{prefix}{g['part']} — {g['topic']}",
                "\n".join(g_lines),
                published=True,
            )
        )
        if g.get("exercises"):
            m4_items.append(
                builder.add_quiz(
                    f"quiz_{g['id']}_practice",
                    f"{prefix}Practice: {g['topic']}"
                    if lang == "en"
                    else f"{prefix}Oefenen: {g['topic']}",
                    f"<p>{xml_escape(g['topic'])} ({xml_escape(g['part'])})</p>",
                    g["exercises"],
                    time_limit=None,
                    quiz_type="practice_quiz",
                    allowed_attempts=-1,
                    show_correct_answers=True,
                    shuffle_answers=True,
                    published=True,
                )
            )
            m4_docent_lines.extend(
                _format_questions_key_md(
                    g["exercises"],
                    heading=f"Practice Keys — {prefix}{g['topic']}",
                )
            )
        if g.get("deepening_exercises"):
            m4_items.append(
                builder.add_quiz(
                    f"quiz_{g['id']}_deepening",
                    f"{prefix}Deepening: {g['topic']}"
                    if lang == "en"
                    else f"{prefix}Verdieping: {g['topic']}",
                    f"<p>{xml_escape(g['topic'])}</p>",
                    g["deepening_exercises"],
                    time_limit=None,
                    quiz_type="practice_quiz",
                    allowed_attempts=-1,
                    show_correct_answers=True,
                    shuffle_answers=True,
                    published=True,
                )
            )
            m4_docent_lines.extend(
                _format_questions_key_md(
                    g["deepening_exercises"],
                    heading=f"Deepening Keys — {prefix}{g['topic']}",
                )
            )

    for gu in level["grammar_units"]:
        add_grammar_unit(gu, is_enrichment=False)
    for geu in level.get("grammar_enrichment_units", []):
        add_grammar_unit(geu, is_enrichment=True)

    for gt in level["grammar_tests"]:
        topics_li = "".join(f"<li>{xml_escape(t)}</li>" for t in gt["topics_covered"])
        gt_intro = (
            f"<p><strong>AI Policy:</strong> {xml_escape(gt['ai_policy'])}</p>"
            f"<p>Pass threshold: {gt['pass_pct']}% | Duration: {gt['duration_minutes']} min</p>"
            f"<p><strong>Topics covered:</strong></p><ul>{topics_li}</ul>"
            if lang == "en"
            else f"<p><strong>AI-beleid:</strong> {xml_escape(gt['ai_policy'])}</p>"
            f"<p>Cesuur: {gt['pass_pct']}% | Duur: {gt['duration_minutes']} min</p>"
            f"<p><strong>Onderwerpen:</strong></p><ul>{topics_li}</ul>"
        )
        m4_items.append(
            builder.add_quiz(
                f"quiz_{gt['id']}",
                gt["title"],
                gt_intro,
                gt["questions"],
                time_limit=gt["duration_minutes"],
                quiz_type="assignment",
                allowed_attempts=4,
                show_correct_answers=False,
                shuffle_answers=False,
                published=False,
            )
        )
        m4_docent_lines.extend(
            _format_questions_key_md(gt["questions"], heading=f"Summative Grammar Test — {gt['title']}")
        )

    m4_items.append(
        builder.add_wiki_page(
            f"res_{level_id}_grammar_docent",
            f"{level_id}_grammar_docent.html",
            f"[DOCENT] Grammatica — Antwoordsleutels ({cefr})",
            "\n".join(m4_docent_lines),
            published=False,
        )
    )
    builder.add_module(f"mod_{level_id}_grammar", "4. Grammatica", m4_items, published=True)

    # ------------------------------------------------------------------
    # Module 5: 5. ERK Vaardigheden
    # ------------------------------------------------------------------
    m5_items: list[dict[str, str]] = []
    m5_docent_lines = [
        f"# [DOCENT] ERK Vaardigheden — Transcripten & Antwoorden ({_escape_md_inline(cefr)})\n"
    ]

    for eu in level["erk_units"]:
        r_sec = eu["reading"]
        l_sec = eu["listening"]
        sp_sec = eu["speaking"]
        wr_sec = eu["writing"]

        audio_html = embed_track(l_sec["audio_track_id"])
        phrases_li = "".join(f"<li>{xml_escape(ph)}</li>" for ph in sp_sec["useful_phrases"])
        check_li = "".join(f"<li>{xml_escape(ch)}</li>" for ch in wr_sec["model_checklist"])

        unit_body = (
            f"<h1>Unit {eu['unit_number']}: {xml_escape(eu['title'])}</h1>"
            f"<p><strong>Theme:</strong> {xml_escape(eu['theme'])} | "
            f"<strong>Can-Do:</strong> {xml_escape(eu['can_do_goal'])}</p>"
            f"<h2>Reading — {xml_escape(r_sec['title'])}</h2>"
            f"<p><em>{xml_escape(r_sec['source_type'])}</em></p>"
            f"{_paragraphs_html(r_sec['text'])}"
            f"<hr/><h2>Listening</h2>"
            f"<p>{xml_escape(l_sec['instructions'])}</p>"
            f"{audio_html}"
            f"<hr/><h2>Speaking ({xml_escape(sp_sec['task_format'])})</h2>"
            f"{_md_to_html(sp_sec['prompt_md'])}"
            f"<p><strong>Useful phrases:</strong></p><ul>{phrases_li}</ul>"
            f"<hr/><h2>Writing ({xml_escape(wr_sec['word_range'])})</h2>"
            f"{_md_to_html(wr_sec['prompt_md'])}"
            f"<p><strong>Checklist:</strong></p><ul>{check_li}</ul>"
        )
        m5_items.append(
            builder.add_html_page(
                f"res_{eu['id']}",
                f"{sanitize_ident(eu['id'])}.html",
                f"Unit {eu['unit_number']}: {eu['title']}",
                unit_body,
                published=True,
            )
        )

        combined_qs = list(r_sec["questions"]) + list(l_sec["questions"])
        quiz_intro = (
            f"<h3>Reading — {xml_escape(r_sec['title'])}</h3>"
            f"{_paragraphs_html(r_sec['text'])}"
            f"<hr/><h3>Listening</h3>"
            f"<p>{xml_escape(l_sec['instructions'])}</p>"
            f"{audio_html}"
        )
        m5_items.append(
            builder.add_quiz(
                f"quiz_{eu['id']}_practice",
                f"Unit {eu['unit_number']}: {eu['title']} — Practice"
                if lang == "en"
                else f"Unit {eu['unit_number']}: {eu['title']} — Oefenen",
                quiz_intro,
                combined_qs,
                time_limit=None,
                quiz_type="practice_quiz",
                allowed_attempts=-1,
                show_correct_answers=True,
                shuffle_answers=False,
                published=True,
            )
        )

        m5_docent_lines.append(
            f"## Unit {eu['unit_number']}: {_escape_md_inline(eu['title'])}\n"
        )
        m5_docent_lines.extend(
            _format_questions_key_md(r_sec["questions"], heading=f"Reading Keys — {r_sec['title']}")
        )
        m5_docent_lines.extend(_format_transcript_md(tracks_by_id[l_sec["audio_track_id"]]))
        m5_docent_lines.extend(
            _format_questions_key_md(l_sec["questions"], heading=f"Listening Keys — Unit {eu['unit_number']}")
        )

    for st in level.get("erk_subtests", []):
        st_intro_parts = [
            f"<h2>{xml_escape(st['title'])} ({xml_escape(st['units_range'])})</h2>",
            f"<p><strong>AI Policy:</strong> {xml_escape(st['ai_policy'])}</p>",
        ]
        st_questions: list[dict[str, Any]] = []
        if st["reading"].get("instructions_student"):
            st_intro_parts.append(f"<p>{xml_escape(st['reading']['instructions_student'])}</p>")
        for passage in st["reading"]["passages"]:
            st_intro_parts.append(
                f"<h3>{xml_escape(passage['title'])}</h3>{_paragraphs_html(passage['text'])}<hr/>"
            )
            st_questions.extend(passage["questions"])

        if st["listening"].get("instructions_student"):
            st_intro_parts.append(f"<p>{xml_escape(st['listening']['instructions_student'])}</p>")
        for tid in st["listening"]["audio_track_ids"]:
            st_intro_parts.append(embed_track(tid))
        st_questions.extend(st["listening"]["questions"])
        st_questions.extend(st.get("use_of_english_questions", []))

        m5_items.append(
            builder.add_quiz(
                f"quiz_{st['id']}",
                st["title"],
                "".join(st_intro_parts),
                st_questions,
                time_limit=st["duration_minutes"],
                quiz_type="assignment",
                allowed_attempts=4,
                show_correct_answers=False,
                shuffle_answers=False,
                published=False,
            )
        )

        m5_docent_lines.append(
            f"## Subtest: {_escape_md_inline(st['title'])} ({_escape_md_inline(st['units_range'])})\n"
        )
        for passage in st["reading"]["passages"]:
            m5_docent_lines.extend(
                _format_questions_key_md(passage["questions"], heading=f"Reading — {passage['title']}")
            )
        for tid in st["listening"]["audio_track_ids"]:
            m5_docent_lines.extend(_format_transcript_md(tracks_by_id[tid]))
        m5_docent_lines.extend(
            _format_questions_key_md(st["listening"]["questions"], heading=f"Listening — {st['title']}")
        )
        if st.get("use_of_english_questions"):
            m5_docent_lines.extend(
                _format_questions_key_md(
                    st["use_of_english_questions"],
                    heading=f"Use of English — {st['title']}",
                )
            )

    m5_items.append(
        builder.add_wiki_page(
            f"res_{level_id}_erk_docent",
            f"{level_id}_erk_docent.html",
            f"[DOCENT] ERK Vaardigheden — Transcripten & Antwoorden ({cefr})",
            "\n".join(m5_docent_lines),
            published=False,
        )
    )
    builder.add_module(f"mod_{level_id}_erk", "5. ERK Vaardigheden", m5_items, published=True)

    # ------------------------------------------------------------------
    # Module 6: 6. Boekopdrachten
    # ------------------------------------------------------------------
    m6_items: list[dict[str, str]] = []
    rl_lines = [
        f"# Reading List & Book Rules ({_escape_md_inline(cefr)})"
        if lang == "en"
        else f"# Leeslijst & Boekregels ({_escape_md_inline(cefr)})",
        "",
        (
            "All reading-list works below are free to choose or borrow; public-domain works include explicit EU and global availability notes. All book assessments are AI-proof (in-class check, live interview, or mandatory oral defence)."
            if lang == "en"
            else "Alle onderstaande titels zijn vrij te kiezen of te lenen; bij publiek-domeinwerken staan expliciete EU- en wereldwijde beschikbaarheidsnotities. Alle boekopdrachten zijn AI-proof (klassikale leescheck, live interview of verplichte mondelinge verdediging)."
        ),
        "",
        (
            "| Title | Author | Approx. Pages | Genre | Public Domain (EU) | Public Domain (Global) | Availability |"
            if lang == "en"
            else "| Titel | Auteur | Pag. (ca.) | Genre | Publiek domein (EU) | Publiek domein (wereldwijd) | Beschikbaarheid |"
        ),
        "|---|---|---|---|---|---|---|",
    ]
    for item in level["reading_list"]:
        if lang == "en":
            pd_eu = "Yes" if item["public_domain_eu"] else "No"
            pd_gl = "Yes" if item["public_domain_global"] else "No"
        else:
            pd_eu = "Ja" if item["public_domain_eu"] else "Nee"
            pd_gl = "Ja" if item["public_domain_global"] else "Nee"
        rl_lines.append(
            f"| {_md_cell(item['title'])} | {_md_cell(item['author'])} | "
            f"{_md_cell(item['approx_pages'])} | {_md_cell(item['genre'])} | "
            f"{pd_eu} | {pd_gl} | {_md_cell(item['availability_note'])} |"
        )
    m6_items.append(
        builder.add_wiki_page(
            f"res_{level_id}_reading_list",
            f"{level_id}_leeslijst.html",
            f"Reading List ({cefr})" if lang == "en" else f"Leeslijst ({cefr})",
            "\n".join(rl_lines),
            published=True,
        )
    )

    m6_docent_lines = [
        f"# [DOCENT] Boekopdrachten — Vragenbank & Beoordeling ({_escape_md_inline(cefr)})\n"
    ]
    for ba in level["book_assignments"]:
        oral_notice = ""
        if ba.get("requires_oral_defence"):
            oral_notice = (
                "<p><strong>Mandatory 5-minute oral defence:</strong> "
                "The written analysis is only valid once successfully defended live in a 5-minute oral defence.</p>"
                if lang == "en"
                else "<p><strong>Verplichte mondelinge verdediging (5 min):</strong> "
                "Het verslag is pas geldig na een succesvolle live verdediging van 5 minuten.</p>"
            )
        ba_html = (
            f"<h2>{xml_escape(ba['title'])}</h2>"
            + (
                f"<p><strong>AI Policy:</strong> {xml_escape(ba['ai_policy'])}</p>"
                f"<p><strong>Pass threshold:</strong> {ba['pass_pct']}%</p>"
                if lang == "en"
                else f"<p><strong>AI-beleid:</strong> {xml_escape(ba['ai_policy'])}</p>"
                f"<p><strong>Cesuur:</strong> {ba['pass_pct']}%</p>"
            )
            + f"{_format_weights_html(ba.get('weights'), lang)}"
            f"{oral_notice}"
            f"{_md_to_html(ba['student_instructions_md'])}"
        )
        m6_items.append(
            builder.add_html_page(
                f"res_{ba['id']}_info",
                f"{sanitize_ident(ba['id'])}_info.html",
                f"{ba['title']} — Instructions"
                if lang == "en"
                else f"{ba['title']} — Uitleg",
                ba_html,
                published=True,
            )
        )
        m6_items.append(
            builder.add_assignment(
                f"assign_{ba['id']}",
                ba["title"],
                ba_html,
                submission_type=BOOK_SUBMISSION_TYPES.get(ba["assessment_type"], "on_paper"),
                rubric_id=ba["rubric_id"],
                points_possible=100.0,
                published=True,
            )
        )

        m6_docent_lines.append(f"## {_escape_md_inline(ba['title'])} (`{ba['id']}`)\n")
        m6_docent_lines.append(ba["teacher_guide_md"])
        m6_docent_lines.append("\n### Universal Question Bank (Confidential)\n")
        for uq in ba["universal_questions"]:
            probing = " `[UNPREPARED PROBING]`" if uq.get("is_unprepared_probing") else ""
            pts_txt = f" ({uq['points']}p)" if uq.get("points") is not None else ""
            m6_docent_lines.append(
                f"- **{_escape_md_inline(uq['id'])}**{pts_txt}{probing} "
                f"*({_escape_md_inline(uq['focus'])})*: {_escape_md_inline(uq['prompt'])}\n"
                f"  - *Assessor guidance:* {_escape_md_inline(uq['assessor_guidance'])}"
            )
        m6_docent_lines.append("")

    m6_items.append(
        builder.add_wiki_page(
            f"res_{level_id}_books_docent",
            f"{level_id}_books_docent.html",
            f"[DOCENT] Boekopdrachten — Vragenbank & Beoordeling ({cefr})",
            "\n".join(m6_docent_lines),
            published=False,
        )
    )
    builder.add_module(f"mod_{level_id}_books", "6. Boekopdrachten", m6_items, published=True)

    # ------------------------------------------------------------------
    # Module 7: 7. Afsluitende Toets ({CEFR}) — ENTIRE MODULE UNPUBLISHED
    # ------------------------------------------------------------------
    ft = level["final_test"]
    m7_items: list[dict[str, str]] = []

    # 7.1 Final Reading Quiz (unpublished)
    ft_r = ft["reading"]
    ft_r_intro = [f"<p>{xml_escape(ft_r['instructions_student'])}</p>"]
    ft_r_questions: list[dict[str, Any]] = []
    for passage in ft_r["passages"]:
        ft_r_intro.append(
            f"<h3>{xml_escape(passage['title'])}</h3>{_paragraphs_html(passage['text'])}<hr/>"
        )
        ft_r_questions.extend(passage["questions"])

    m7_items.append(
        builder.add_quiz(
            f"quiz_{level_id}_final_reading",
            f"Final Exam {cefr} — Reading" if lang == "en" else f"Afsluitende Toets {cefr} — Lezen",
            "".join(ft_r_intro),
            ft_r_questions,
            time_limit=ft_r["duration_minutes"],
            quiz_type="assignment",
            allowed_attempts=1,
            show_correct_answers=False,
            shuffle_answers=False,
            published=False,
        )
    )

    # 7.2 Final Listening Quiz (unpublished)
    ft_l = ft["listening"]
    ft_l_intro = [f"<p>{xml_escape(ft_l['instructions_student'])}</p>"]
    for tid in ft_l["audio_track_ids"]:
        ft_l_intro.append(embed_track(tid))

    m7_items.append(
        builder.add_quiz(
            f"quiz_{level_id}_final_listening",
            f"Final Exam {cefr} — Listening"
            if lang == "en"
            else f"Afsluitende Toets {cefr} — Luisteren",
            "".join(ft_l_intro),
            ft_l["questions"],
            time_limit=ft_l["duration_minutes"],
            quiz_type="assignment",
            allowed_attempts=1,
            show_correct_answers=False,
            shuffle_answers=False,
            published=False,
        )
    )

    # 7.3 Final Writing Assignment (unpublished)
    ft_w = ft["writing"]
    ft_w_req = "".join(f"<li>{xml_escape(r)}</li>" for r in ft_w["requirements"])
    ft_w_html = (
        f"<h2>{xml_escape(ft_w['prompt_title'])} ({xml_escape(ft_w['word_range'])})</h2>"
        + (
            f"<p><strong>Duration:</strong> {ft_w['duration_minutes']} min | "
            f"<strong>AI Policy:</strong> {xml_escape(ft_w['ai_policy'])}</p>"
            if lang == "en"
            else f"<p><strong>Duur:</strong> {ft_w['duration_minutes']} min | "
            f"<strong>AI-beleid:</strong> {xml_escape(ft_w['ai_policy'])}</p>"
        )
        + f"<p>{xml_escape(ft_w['scenario'])}</p>"
        f"<ul>{ft_w_req}</ul>"
    )
    m7_items.append(
        builder.add_assignment(
            f"assign_{level_id}_final_writing",
            f"Final Exam {cefr} — Writing"
            if lang == "en"
            else f"Afsluitende Toets {cefr} — Schrijven",
            ft_w_html,
            submission_type="on_paper",
            rubric_id=ft_w["rubric_id"],
            points_possible=100.0,
            published=False,
        )
    )

    # 7.4 Final Speaking Assignment (unpublished; OMITS part2_questions & assessor_notes)
    ft_s = ft["speaking"]
    ft_s_cards = "".join(f"<li>{xml_escape(c)}</li>" for c in ft_s["part1_pitch"]["cards"])
    ft_s_html = (
        (
            f"<h2>Final Exam {cefr} — Speaking ({ft_s['duration_minutes']} min)</h2>"
            f"<p>{xml_escape(ft_s['format'])}</p>"
            f"<p><strong>Preparation:</strong> {ft_s['preparation_minutes']} min</p>"
            if lang == "en"
            else f"<h2>Afsluitende Toets {cefr} — Spreken ({ft_s['duration_minutes']} min)</h2>"
            f"<p>{xml_escape(ft_s['format'])}</p>"
            f"<p><strong>Voorbereidingstijd:</strong> {ft_s['preparation_minutes']} min</p>"
        )
        + f"<p>{xml_escape(ft_s['part1_pitch']['instructions'])}</p>"
        f"<ul>{ft_s_cards}</ul>"
    )
    m7_items.append(
        builder.add_assignment(
            f"assign_{level_id}_final_speaking",
            f"Final Exam {cefr} — Speaking"
            if lang == "en"
            else f"Afsluitende Toets {cefr} — Spreken",
            ft_s_html,
            submission_type="none",
            rubric_id=ft_s["rubric_id"],
            points_possible=100.0,
            published=False,
        )
    )

    # 7.5 Final Teacher Key, Transcripts & Assessor Notes (unpublished)
    m7_docent_lines = [
        f"# [DOCENT] Afsluitende Toets ({_escape_md_inline(cefr)}) — Antwoorden, Transcripten & Assessornotities",
        "",
        f"- **Pass rule:** Average across all 4 skills >= **{ft['pass_avg_pct']}%** AND every skill >= **{ft['min_skill_pct']}%**.",
        "",
        "## Reading Answer Keys",
        "",
    ]
    for passage in ft_r["passages"]:
        m7_docent_lines.extend(
            _format_questions_key_md(passage["questions"], heading=passage["title"])
        )
    m7_docent_lines.append("## Listening Transcripts & Keys\n")
    for tid in ft_l["audio_track_ids"]:
        m7_docent_lines.extend(_format_transcript_md(tracks_by_id[tid]))
    m7_docent_lines.extend(
        _format_questions_key_md(ft_l["questions"], heading=f"Listening Keys ({cefr})")
    )
    m7_docent_lines.extend(
        [
            "## Writing Rubric Reference",
            f"- Prompt: **{_escape_md_inline(ft_w['prompt_title'])}** ({_escape_md_inline(ft_w['word_range'])})",
            f"- Rubric ID: `{ft_w['rubric_id']}`",
            "",
            "## Speaking Part 2 Questions & Assessor Notes",
            *[f"- {_escape_md_inline(pq)}" for pq in ft_s["part2_questions"]],
            "",
            f"**Assessor notes:** {_escape_md_inline(ft_s['assessor_notes'])}",
            f"- Rubric ID: `{ft_s['rubric_id']}`",
            "",
        ]
    )
    m7_items.append(
        builder.add_wiki_page(
            f"res_{level_id}_final_docent",
            f"{level_id}_final_docent.html",
            f"[DOCENT] Afsluitende Toets ({cefr}) — Antwoorden, Transcripten & Assessornotities",
            "\n".join(m7_docent_lines),
            published=False,
        )
    )

    builder.add_module(
        f"mod_{level_id}_final_test",
        f"7. Afsluitende Toets ({cefr})",
        m7_items,
        published=False,
    )

    return builder.write_imscc(canvas_out / filename)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Build Canvas Common Cartridge (.imscc) packages."
    )
    parser.add_argument(
        "--only",
        choices=["niveaumeting", "a2", "b1", "b2", "c1"],
        help="Build only the specified package (default: niveaumeting + all discovered levels).",
    )
    args = parser.parse_args(argv)

    if args.only == "niveaumeting":
        build_placement_imscc()
        return 0

    if args.only:
        if args.only not in discover_levels():
            print(f"ERROR: Level '{args.only}' not found in content/", file=sys.stderr)
            return 1
        build_level_imscc(args.only)
        return 0

    build_placement_imscc()
    for lvl in discover_levels():
        build_level_imscc(lvl)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
