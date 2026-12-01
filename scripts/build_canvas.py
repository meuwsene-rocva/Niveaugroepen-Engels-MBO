#!/usr/bin/env python3
"""Generate Canvas Common Cartridge 1.1 (.imscc) packages with QTI 1.2 quizzes and rubrics."""

import html
import json
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

import markdown

ROOT = Path(__file__).resolve().parent.parent
CONTENT = ROOT / "content"
AUDIO_DIR = ROOT / "dist" / "audio"
CANVAS_OUT = ROOT / "dist" / "canvas"


def xml_escape(text: str) -> str:
    return html.escape(text, quote=True)


def make_wiki_html(title: str, body_html: str) -> str:
    return f"""<html>
<head>
<meta http-equiv="Content-Type" content="text/html; charset=utf-8"/>
<title>{xml_escape(title)}</title>
<meta name="identifier" content="{xml_escape(title.lower().replace(' ', '_'))}"/>
</head>
<body>
{body_html}
</body>
</html>
"""


def build_qti_quiz(quiz_id: str, title: str, intro_html: str, questions: list[dict], time_limit: int) -> tuple[str, str]:
    """Return (qti_xml, assessment_meta_xml) for a Canvas QTI 1.2 quiz."""
    items_xml = []
    total_pts = 0

    for idx, q in enumerate(questions, 1):
        qid = q["id"]
        pts = q.get("points", 1)
        total_pts += pts
        qtype = q["type"]
        prompt_html = xml_escape(f"<p><strong>Vraag {idx}.</strong> {q['prompt']}</p>")

        if qtype in ("mcq", "true_false"):
            qti_type = "multiple_choice_question" if qtype == "mcq" else "true_false_question"
            opts = q.get("options", ["True", "False"])
            ans = q["answer"].strip()
            resp_labels = []
            correct_ident = ""
            for o_idx, opt in enumerate(opts, 1):
                ident = f"opt_{o_idx}"
                opt_key = opt.split(".")[0].strip() if qtype == "mcq" else opt.strip()
                if opt_key == ans:
                    correct_ident = ident
                resp_labels.append(
                    f"""            <response_label ident="{ident}">
              <material><mattext texttype="text/plain">{xml_escape(opt)}</mattext></material>
            </response_label>"""
                )
            resp_str = "\n".join(resp_labels)
            items_xml.append(
                f"""      <item ident="{qid}" title="Vraag {idx}">
        <itemmetadata>
          <qtimetadata>
            <qtimetadatafield><fieldlabel>question_type</fieldlabel><fieldentry>{qti_type}</fieldentry></qtimetadatafield>
            <qtimetadatafield><fieldlabel>points_possible</fieldlabel><fieldentry>{pts}.0</fieldentry></qtimetadatafield>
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
        </resprocessing>
      </item>"""
            )
        else:
            # short_answer -> essay_question so teacher grades flexibly with model answer in feedback
            model_ans = xml_escape(f"<p><strong>Modelantwoord:</strong> {q['answer']}</p>")
            items_xml.append(
                f"""      <item ident="{qid}" title="Vraag {idx}">
        <itemmetadata>
          <qtimetadata>
            <qtimetadatafield><fieldlabel>question_type</fieldlabel><fieldentry>essay_question</fieldentry></qtimetadatafield>
            <qtimetadatafield><fieldlabel>points_possible</fieldlabel><fieldentry>{pts}.0</fieldentry></qtimetadatafield>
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
        </resprocessing>
        <itemfeedback ident="general_fb">
          <flow_mat><material><mattext texttype="text/html">{model_ans}</mattext></material></flow_mat>
        </itemfeedback>
      </item>"""
            )

    qti_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<questestinterop xmlns="http://www.imsglobal.org/xsd/ims_qtiasiv1p2">
  <assessment ident="{quiz_id}" title="{xml_escape(title)}">
    <qtimetadata>
      <qtimetadatafield><fieldlabel>cc_maxattempts</fieldlabel><fieldentry>1</fieldentry></qtimetadatafield>
    </qtimetadata>
    <section ident="root_section">
{chr(10).join(items_xml)}
    </section>
  </assessment>
</questestinterop>
"""

    meta_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<quiz identifier="{quiz_id}" xmlns="http://canvas.instructure.com/xsd/cccv1p0">
  <title>{xml_escape(title)}</title>
  <description>{xml_escape(intro_html)}</description>
  <quiz_type>assignment</quiz_type>
  <time_limit>{time_limit}</time_limit>
  <allowed_attempts>1</allowed_attempts>
  <points_possible>{total_pts}.0</points_possible>
  <scoring_policy>keep_highest</scoring_policy>
  <shuffle_answers>false</shuffle_answers>
  <show_correct_answers>false</show_correct_answers>
</quiz>
"""
    return qti_xml, meta_xml


def build_rubric_xml(rubrics: list[tuple[str, str, dict]]) -> str:
    blocks = []
    for rid, title, rubric in rubrics:
        crit_xml = []
        for idx, c in enumerate(rubric["criteria"], 1):
            ratings = []
            for b_idx, b in enumerate(c["bands"], 1):
                ratings.append(
                    f"""          <rating>
            <id>{rid}_c{idx}_r{b_idx}</id>
            <description>{xml_escape(b['label'])}</description>
            <long_description>{xml_escape(b['description'])}</long_description>
            <points>{b['points']}.0</points>
          </rating>"""
                )
            crit_xml.append(
                f"""      <criterion>
        <criterion_id>{rid}_c{idx}</criterion_id>
        <points>{c['max_points']}.0</points>
        <description>{xml_escape(c['name'])}</description>
        <ratings>
{chr(10).join(ratings)}
        </ratings>
      </criterion>"""
            )
        blocks.append(
            f"""  <rubric identifier="{rid}">
    <title>{xml_escape(title)}</title>
    <points_possible>{rubric['total_points']}.0</points_possible>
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


def build_placement_imscc() -> None:
    print("Building Canvas Common Cartridge (.imscc) for Niveaumeting...")
    placement = json.loads((CONTENT / "niveaumeting" / "niveaumeting_config.json").read_text(encoding="utf-8"))
    CANVAS_OUT.mkdir(parents=True, exist_ok=True)
    out_imscc = CANVAS_OUT / "00_Niveaumeting_Engels_MBO.imscc"

    files_to_zip: dict[str, bytes] = {}
    resources_xml: list[str] = []
    modules: list[dict] = []
    rubrics_collect: list[tuple[str, str, dict]] = []

    def add_wiki_page(ident: str, filename: str, title: str, md_text: str, published: bool = True) -> dict:
        body = markdown.markdown(md_text, extensions=["tables"])
        path = f"wiki_content/{filename}"
        files_to_zip[path] = make_wiki_html(title, body).encode("utf-8")
        resources_xml.append(
            f"""    <resource identifier="{ident}" type="webcontent" href="{path}">
      <file href="{path}"/>
    </resource>"""
        )
        return {
            "ident": f"item_{ident}",
            "ref": ident,
            "title": title,
            "content_type": "WikiPage",
            "workflow_state": "active" if published else "unpublished",
        }

    def add_assignment(ident: str, title: str, body_html: str, rubric_id: str, submission_type: str) -> dict:
        html_path = f"assignments/{ident}/assignment.html"
        settings_path = f"assignments/{ident}/assignment_settings.xml"
        files_to_zip[html_path] = make_wiki_html(title, body_html).encode("utf-8")
        settings_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<assignment identifier="{ident}" xmlns="http://canvas.instructure.com/xsd/cccv1p0">
  <title>{xml_escape(title)}</title>
  <points_possible>100.0</points_possible>
  <grading_type>points</grading_type>
  <submission_types>{submission_type}</submission_types>
  <workflow_state>published</workflow_state>
  <rubric_identifierref>{rubric_id}</rubric_identifierref>
</assignment>
"""
        files_to_zip[settings_path] = settings_xml.encode("utf-8")
        resources_xml.append(
            f"""    <resource identifier="{ident}" type="associatedcontent/imscc_xmlv1p1/learning-application-resource" href="{html_path}">
      <file href="{html_path}"/>
      <file href="{settings_path}"/>
    </resource>"""
        )
        return {
            "ident": f"item_{ident}",
            "ref": ident,
            "title": title,
            "content_type": "Assignment",
            "workflow_state": "active",
        }

    # Module 0: Algemeen & Uitleg
    m0_items = []
    studie_md = (CONTENT / "algemeen" / "studiehandleiding.md").read_text(encoding="utf-8")
    docent_md = (CONTENT / "algemeen" / "docentenhandleiding.md").read_text(encoding="utf-8")
    m0_items.append(add_wiki_page("res_studiehandleiding", "studiehandleiding.html", "Studiehandleiding — Engels op Niveau (Student)", studie_md, published=True))
    m0_items.append(add_wiki_page("res_docentenhandleiding", "docentenhandleiding.html", "[DOCENT] Docentenhandleiding Niveaugroepen", docent_md, published=False))
    modules.append({"id": "mod_algemeen", "title": "0. Start & Uitleg Niveaugroepen", "items": m0_items})

    # Tracks (B1 Regulier & B2 Hoog/Tweetalig)
    for track in placement["tracks"]:
        tid = track["id"]
        cefr = track["cefr_level"]
        mod_items = []

        # Reading quiz (embed passages cleanly in intro HTML)
        passages_html = [f"<p>{xml_escape(track['reading']['instructions_student'])}</p>"]
        all_r_questions = []
        for p in track["reading"]["passages"]:
            paras = "".join(f"<p>{xml_escape(par)}</p>" for par in p["text"].split("\n\n"))
            passages_html.append(f"<h3>{xml_escape(p['title'])}</h3>{paras}<hr/>")
            all_r_questions.extend(p["questions"])

        r_quiz_id = f"quiz_{tid}_reading"
        r_qti, r_meta = build_qti_quiz(
            r_quiz_id,
            f"Niveaumeting {cefr} — Lezen (Reading)",
            "".join(passages_html),
            all_r_questions,
            track["reading"]["duration_minutes"],
        )
        files_to_zip[f"{r_quiz_id}/{r_quiz_id}.xml"] = r_qti.encode("utf-8")
        files_to_zip[f"{r_quiz_id}/assessment_meta.xml"] = r_meta.encode("utf-8")
        resources_xml.append(
            f"""    <resource identifier="{r_quiz_id}" type="imsqti_xmlv1p2/imscc_xmlv1p1/assessment">
      <file href="{r_quiz_id}/{r_quiz_id}.xml"/>
      <dependency identifierref="{r_quiz_id}_meta"/>
    </resource>
    <resource identifier="{r_quiz_id}_meta" type="associatedcontent/imscc_xmlv1p1/learning-application-resource" href="{r_quiz_id}/assessment_meta.xml">
      <file href="{r_quiz_id}/assessment_meta.xml"/>
    </resource>"""
        )
        mod_items.append(
            {
                "ident": f"item_{r_quiz_id}",
                "ref": r_quiz_id,
                "title": f"Week 1 — Lezen ({cefr})",
                "content_type": "Quizzes::Quiz",
                "workflow_state": "active",
            }
        )

        # Listening quiz + embedded MP3s
        l_intro_parts = [f"<p>{xml_escape(track['listening']['instructions_student'])}</p>"]
        all_l_questions = []
        for lt in track["listening"]["tracks"]:
            mp3_src = AUDIO_DIR / "niveaumeting" / lt["audio_filename"]
            web_path = f"web_resources/audio/{lt['audio_filename']}"
            if mp3_src.exists():
                files_to_zip[web_path] = mp3_src.read_bytes()
                res_audio_id = f"audio_{lt['id']}"
                resources_xml.append(
                    f"""    <resource identifier="{res_audio_id}" type="webcontent" href="{web_path}">
      <file href="{web_path}"/>
    </resource>"""
                )
            l_intro_parts.append(
                f"<h4>{xml_escape(lt['title'])}</h4>"
                f'<p><audio controls="controls"><source src="$IMS-CC-FILEBASE$/audio/{xml_escape(lt["audio_filename"])}" type="audio/mpeg"/></audio></p>'
            )
            all_l_questions.extend(lt["questions"])

        l_quiz_id = f"quiz_{tid}_listening"
        l_qti, l_meta = build_qti_quiz(
            l_quiz_id,
            f"Niveaumeting {cefr} — Luisteren (Listening)",
            "".join(l_intro_parts),
            all_l_questions,
            track["listening"]["duration_minutes"],
        )
        files_to_zip[f"{l_quiz_id}/{l_quiz_id}.xml"] = l_qti.encode("utf-8")
        files_to_zip[f"{l_quiz_id}/assessment_meta.xml"] = l_meta.encode("utf-8")
        resources_xml.append(
            f"""    <resource identifier="{l_quiz_id}" type="imsqti_xmlv1p2/imscc_xmlv1p1/assessment">
      <file href="{l_quiz_id}/{l_quiz_id}.xml"/>
      <dependency identifierref="{l_quiz_id}_meta"/>
    </resource>
    <resource identifier="{l_quiz_id}_meta" type="associatedcontent/imscc_xmlv1p1/learning-application-resource" href="{l_quiz_id}/assessment_meta.xml">
      <file href="{l_quiz_id}/assessment_meta.xml"/>
    </resource>"""
        )
        mod_items.append(
            {
                "ident": f"item_{l_quiz_id}",
                "ref": l_quiz_id,
                "title": f"Week 2 — Luisteren ({cefr})",
                "content_type": "Quizzes::Quiz",
                "workflow_state": "active",
            }
        )

        # Writing Assignment + Rubric
        w = track["writing"]
        w_rub_id = f"rubric_{tid}_writing"
        rubrics_collect.append((w_rub_id, f"Rubric Niveaumeting {cefr} — Schrijven", w["rubric"]))
        req_li = "".join(f"<li>{xml_escape(r)}</li>" for r in w["requirements"])
        w_html = (
            f"<h2>{xml_escape(w['prompt_title'])} ({xml_escape(w['word_range'])})</h2>"
            f"<p><strong>AI-beleid:</strong> {xml_escape(w['ai_policy'])}</p>"
            f"<p>{xml_escape(w['scenario'])}</p>"
            f"<ul>{req_li}</ul>"
        )
        mod_items.append(
            add_assignment(
                f"assign_{tid}_writing",
                f"Week 3 — Schrijven ({cefr})",
                w_html,
                w_rub_id,
                "on_paper",
            )
        )

        # Speaking Assignment + Rubric
        s = track["speaking"]
        s_rub_id = f"rubric_{tid}_speaking"
        rubrics_collect.append((s_rub_id, f"Rubric Niveaumeting {cefr} — Spreken", s["rubric"]))
        cards_li = "".join(f"<li>{xml_escape(c)}</li>" for c in s["part1_pitch"]["cards"])
        s_html = (
            f"<h2>Speaking Assessment ({cefr}) — {s['duration_minutes']} min</h2>"
            f"<p>{xml_escape(s['format'])}</p>"
            f"<p>{xml_escape(s['part1_pitch']['instructions'])}</p>"
            f"<ul>{cards_li}</ul>"
        )
        mod_items.append(
            add_assignment(
                f"assign_{tid}_speaking",
                f"Week 4 — Spreken ({cefr})",
                s_html,
                s_rub_id,
                "none",
            )
        )

        # Unpublished teacher answer key & transcripts page
        key_lines = [f"# [DOCENT] Antwoordsleutel & Transcripten — {track['name']}\n"]
        key_lines.append("## Reading Answer Keys\n")
        for p in track["reading"]["passages"]:
            key_lines.append(f"### {p['title']}")
            for q in p["questions"]:
                key_lines.append(f"- **{q['id']}**: **{q['answer']}** — {q.get('explanation', '')}")
        key_lines.append("\n## Listening Transcripts & Keys\n")
        for lt in track["listening"]["tracks"]:
            key_lines.append(f"### {lt['title']}")
            for line in lt["dialogue"]:
                key_lines.append(f"- **{line['speaker']}:** {line['text']}")
            key_lines.append("\n**Antwoorden:**")
            for q in lt["questions"]:
                key_lines.append(f"- **{q['id']}**: **{q['answer']}** — {q.get('explanation', '')}")
        mod_items.append(
            add_wiki_page(
                f"res_{tid}_teacher_key",
                f"{tid}_docent_antwoorden.html",
                f"[DOCENT] Antwoorden & Transcripten ({cefr})",
                "\n".join(key_lines),
                published=False,
            )
        )

        modules.append({"id": f"mod_{tid}", "title": track["name"], "items": mod_items})

    # course_settings/rubrics.xml & module_meta.xml
    files_to_zip["course_settings/rubrics.xml"] = build_rubric_xml(rubrics_collect).encode("utf-8")

    mod_meta_blocks = []
    org_items = []
    for pos, m in enumerate(modules, 1):
        sub_meta = []
        sub_org = []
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
        mod_meta_blocks.append(
            f"""  <module identifier="{m['id']}">
    <title>{xml_escape(m['title'])}</title>
    <workflow_state>active</workflow_state>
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
        """<?xml version="1.0" encoding="UTF-8"?>
<course identifier="engels_op_niveau_niveaumeting" xmlns="http://canvas.instructure.com/xsd/cccv1p0">
  <title>Engels op Niveau (MBO) — Niveaumeting</title>
  <course_code>ENG-NIVEAUMETING</course_code>
  <license>cc_attribution_share_alike</license>
</course>
""".encode("utf-8")
    )

    resources_xml.append(
        """    <resource identifier="res_course_settings" type="associatedcontent/imscc_xmlv1p1/learning-application-resource" href="course_settings/course_settings.xml">
      <file href="course_settings/course_settings.xml"/>
      <file href="course_settings/module_meta.xml"/>
      <file href="course_settings/rubrics.xml"/>
    </resource>"""
    )

    manifest = f"""<?xml version="1.0" encoding="UTF-8"?>
<manifest identifier="engels_op_niveau_niveaumeting_cc11"
  xmlns="http://www.imsglobal.org/xsd/imsccv1p1/imscp_v1p1"
  xmlns:lom="http://ltsc.ieee.org/xsd/imsccv1p1/LOM/resource"
  xmlns:lomimscc="http://ltsc.ieee.org/xsd/imsccv1p1/LOM/manifest">
  <metadata>
    <schema>IMS Common Cartridge</schema>
    <schemaversion>1.1.0</schemaversion>
    <lomimscc:lom>
      <lomimscc:general>
        <lomimscc:title><lomimscc:string>Engels op Niveau (MBO) — Niveaumeting</lomimscc:string></lomimscc:title>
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
{chr(10).join(resources_xml)}
  </resources>
</manifest>
"""
    files_to_zip["imsmanifest.xml"] = manifest.encode("utf-8")

    # Quick XML well-formedness check on every XML file before zipping
    for fname, raw in files_to_zip.items():
        if fname.endswith(".xml"):
            ET.fromstring(raw)

    with zipfile.ZipFile(out_imscc, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for fname, raw in sorted(files_to_zip.items()):
            zf.writestr(fname, raw)

    size_kb = out_imscc.stat().st_size / 1024
    print(f"  [done] {out_imscc.relative_to(ROOT)} ({size_kb:.1f} KB, {len(files_to_zip)} files inside)")


def main() -> int:
    build_placement_imscc()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
