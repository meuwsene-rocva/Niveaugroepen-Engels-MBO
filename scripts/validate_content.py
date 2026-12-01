#!/usr/bin/env python3
"""Validate all curriculum, placement, and level content in content/."""

import json
import sys
from pathlib import Path
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parent.parent
CONTENT = ROOT / "content"
SCHEMA = CONTENT / "schema"


def load_json(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def validate_rubric(rubric: dict, context: str, errors: list[str]) -> None:
    total = rubric.get("total_points")
    criteria = rubric.get("criteria", [])
    sum_max = sum(c.get("max_points", 0) for c in criteria)
    if total != 100:
        errors.append(f"{context}: rubric total_points is {total}, expected 100")
    if sum_max != 100:
        errors.append(f"{context}: sum of criterion max_points is {sum_max}, expected 100")
    for c in criteria:
        bands = c.get("bands", [])
        if not bands:
            errors.append(f"{context} -> {c.get('name')}: no rubric bands")
            continue
        top = max(b["points"] for b in bands)
        if top != c["max_points"]:
            errors.append(
                f"{context} -> {c.get('name')}: highest band ({top}) != max_points ({c['max_points']})"
            )


def validate_questions(questions: list[dict], context: str, errors: list[str]) -> None:
    seen_ids = set()
    for q in questions:
        qid = q.get("id", "?")
        if qid in seen_ids:
            errors.append(f"{context}: duplicate question id '{qid}'")
        seen_ids.add(qid)
        qtype = q.get("type")
        ans = q.get("answer", "").strip()
        if qtype == "mcq":
            opts = q.get("options", [])
            if len(opts) < 3:
                errors.append(f"{context} -> {qid}: MCQ needs at least 3 options")
            valid_letters = [o.split(".")[0].strip() for o in opts]
            if ans not in valid_letters:
                errors.append(
                    f"{context} -> {qid}: MCQ answer '{ans}' not in option keys {valid_letters}"
                )
        elif qtype == "true_false":
            if ans not in {"True", "False"}:
                errors.append(f"{context} -> {qid}: true_false answer '{ans}' must be True or False")
        elif qtype == "short_answer":
            if not ans:
                errors.append(f"{context} -> {qid}: short_answer missing model answer")


def main() -> int:
    errors: list[str] = []

    # 1. Check general markdown docs
    required_md = [
        CONTENT / "algemeen" / "studiehandleiding.md",
        CONTENT / "algemeen" / "docentenhandleiding.md",
        CONTENT / "algemeen" / "sjabloon_beroepsspecifiek.md",
    ]
    for md_path in required_md:
        if not md_path.exists():
            errors.append(f"Missing required document: {md_path.relative_to(ROOT)}")
        else:
            text = md_path.read_text(encoding="utf-8")
            if len(text.strip()) < 500:
                errors.append(f"Document too short: {md_path.relative_to(ROOT)}")
            for marker in ("TODO", "FIXME", "TBD"):
                if marker in text:
                    errors.append(f"Unresolved marker '{marker}' in {md_path.relative_to(ROOT)}")

    # 2. Check curriculum_meta.json
    meta_path = CONTENT / "curriculum_meta.json"
    if not meta_path.exists():
        errors.append("Missing content/curriculum_meta.json")
    else:
        meta = load_json(meta_path)
        level_ids = [lvl["id"] for lvl in meta.get("levels", [])]
        if level_ids != ["a2", "b1", "b2", "c1"]:
            errors.append(f"curriculum_meta.json levels expected ['a2','b1','b2','c1'], got {level_ids}")
        rules = meta.get("rules", {})
        if rules.get("portfolio_pass_pct") != 70:
            errors.append("curriculum_meta.json: portfolio_pass_pct should be 70")
        if rules.get("final_test_min_skill_pct") != 40:
            errors.append("curriculum_meta.json: final_test_min_skill_pct should be 40")

    # 3. Validate placement test against JSON schema + semantic checks
    placement_path = CONTENT / "niveaumeting" / "niveaumeting_config.json"
    placement_schema = load_json(SCHEMA / "placement_schema.json")
    if not placement_path.exists():
        errors.append("Missing content/niveaumeting/niveaumeting_config.json")
    else:
        placement = load_json(placement_path)
        validator = Draft202012Validator(placement_schema)
        for err in sorted(validator.iter_errors(placement), key=str):
            errors.append(f"niveaumeting_config.json schema error: {err.message} (path: {list(err.path)})")

        for track in placement.get("tracks", []):
            tid = track["id"]
            for p in track["reading"]["passages"]:
                validate_questions(p["questions"], f"placement:{tid}:reading:{p['id']}", errors)
            for lt in track["listening"]["tracks"]:
                declared_speakers = set(lt["speakers"].keys())
                if "Narrator" not in declared_speakers:
                    errors.append(f"placement:{tid}:listening:{lt['id']}: missing 'Narrator' voice in speakers")
                for idx, line in enumerate(lt["dialogue"]):
                    if line["speaker"] not in declared_speakers:
                        errors.append(
                            f"placement:{tid}:listening:{lt['id']}: dialogue line {idx} unknown speaker '{line['speaker']}'"
                        )
                validate_questions(lt["questions"], f"placement:{tid}:listening:{lt['id']}", errors)
            validate_rubric(track["writing"]["rubric"], f"placement:{tid}:writing", errors)
            validate_rubric(track["speaking"]["rubric"], f"placement:{tid}:speaking", errors)

    # 4. Validate any level packages present (Mijlpaal 2-6)
    level_schema = load_json(SCHEMA / "level_schema.json")
    level_validator = Draft202012Validator(level_schema)
    for lvl in ("a2", "b1", "b2", "c1"):
        lvl_file = CONTENT / lvl / "level_data.json"
        if lvl_file.exists():
            data = load_json(lvl_file)
            for err in sorted(level_validator.iter_errors(data), key=str):
                errors.append(f"{lvl}/level_data.json schema error: {err.message}")
            for r in data.get("rubrics", []):
                validate_rubric(r, f"{lvl}:rubric:{r.get('id', '?')}", errors)

    if errors:
        print(f"VALIDATION FAILED ({len(errors)} error(s)):", file=sys.stderr)
        for e in errors:
            print(f"  - {e}", file=sys.stderr)
        return 1

    print("VALIDATION PASSED: All schemas, rubrics (100p), answer keys, speakers, and documents are valid.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
