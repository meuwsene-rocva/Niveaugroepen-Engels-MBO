"""Meta-verification suite for the opaque-box E2E test harness (`run_e2e.py --self-test`).

Validates:
1. Suite integrity & AST hygiene (tier module presence/density, zero `scripts/` imports,
   zero skips, zero dummy assertions).
2. Helper positive & negative mutation controls in isolated temporary directories.
3. Live headless Chromium + ephemeral WebappPreviewServer smoke test.
4. Milestone 1 baseline invariants (licenses, Deel 0 MDs, curriculum_meta.json,
   niveaumeting_config.json, 7 PDFs + 7 DOCXs, 4 MP3s, 00_Niveaumeting_Engels_MBO.imscc,
   and zero Copyright Blocklist hits across repository deliverables).
"""

from __future__ import annotations

import ast
import http.client
import importlib
import json
from pathlib import Path
import re
import tempfile
import unittest
import urllib.error
import urllib.parse
import urllib.request
import zipfile

import docx
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from playwright.sync_api import sync_playwright

from tests.e2e import helpers

E2E_DIR = Path(__file__).resolve().parent

EXPECTED_TIER_SPECS: tuple[tuple[str, int], ...] = (
    ("test_tier1_features", 35),
    ("test_tier2_boundaries", 35),
    ("test_tier3_combinations", 12),
    ("test_tier4_scenarios", 8),
)


def _count_unittest_cases(module: object) -> int:
    suite = unittest.TestLoader().loadTestsFromModule(module)  # type: ignore[arg-type]
    return suite.countTestCases()


def _is_forbidden_import_target(mod_name: str) -> bool:
    """Return True if `mod_name` violates opaque-box isolation (`scripts/` or `app/`)."""
    return (
        mod_name == "scripts"
        or mod_name.startswith("scripts.")
        or mod_name == "app"
        or mod_name.startswith("app.")
    )


def _const_str(node: ast.AST) -> str | None:
    """Fold constant strings, constant '+' string concatenations, and literal-only f-strings."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left = _const_str(node.left)
        right = _const_str(node.right)
        if left is not None and right is not None:
            return left + right
    if isinstance(node, ast.JoinedStr):
        parts: list[str] = []
        for val in node.values:
            if isinstance(val, ast.Constant) and isinstance(val.value, str):
                parts.append(val.value)
            else:
                return None
        return "".join(parts)
    return None


def _const_scalar(node: ast.AST) -> tuple[bool, object]:
    """Return `(True, value)` for compile-time constant scalars or folded strings."""
    if isinstance(node, ast.Constant):
        return True, node.value
    folded = _const_str(node)
    if folded is not None:
        return True, folded
    if (
        isinstance(node, ast.UnaryOp)
        and isinstance(node.op, (ast.UAdd, ast.USub))
        and isinstance(node.operand, ast.Constant)
        and isinstance(node.operand.value, (int, float))
        and not isinstance(node.operand.value, bool)
    ):
        return True, (-node.operand.value if isinstance(node.op, ast.USub) else +node.operand.value)
    return False, None


def _audit_ast_hygiene(py_path: Path) -> list[str]:
    """Static AST audit enforcing opaque-box isolation, zero skips, and zero dummy assertions."""
    source = py_path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(py_path))
    violations: list[str] = []
    try:
        rel = str(py_path.relative_to(helpers.REPO_ROOT))
    except ValueError:
        rel = str(py_path)

    skip_names = {"skip", "skipIf", "skipUnless", "skipTest", "expectedFailure", "SkipTest"}
    dyn_import_names = {"import_module", "__import__"}

    # Pass 1: collect local aliases for dynamic imports and unittest skip/expectedFailure symbols
    dynamic_import_aliases: set[str] = set(dyn_import_names)
    skip_aliases: set[str] = set(skip_names)
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            if mod in {"importlib", "builtins"}:
                for alias in node.names:
                    if alias.name in dyn_import_names:
                        dynamic_import_aliases.add(alias.asname or alias.name)
            if mod in {"unittest", "unittest.case"}:
                for alias in node.names:
                    if alias.name in skip_names:
                        skip_aliases.add(alias.asname or alias.name)
        elif isinstance(node, ast.Assign):
            rhs = node.value
            rhs_name = ""
            if isinstance(rhs, ast.Name):
                rhs_name = rhs.id
            elif isinstance(rhs, ast.Attribute):
                rhs_name = rhs.attr
            if rhs_name in dynamic_import_aliases:
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        dynamic_import_aliases.add(target.id)
            if rhs_name in skip_aliases:
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        skip_aliases.add(target.id)

    # Pass 2: enforce opaque-box isolation, zero skips/expectedFailures, and zero dummy assertions
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if _is_forbidden_import_target(alias.name):
                    violations.append(f"{rel}:{node.lineno}: forbidden import '{alias.name}'")
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            if _is_forbidden_import_target(mod):
                violations.append(f"{rel}:{node.lineno}: forbidden import from '{mod}'")
            if mod in {"unittest", "unittest.case"}:
                for alias in node.names:
                    if alias.name in skip_names:
                        violations.append(
                            f"{rel}:{node.lineno}: forbidden skip/expectedFailure import "
                            f"'{alias.name}' from '{mod}'"
                        )
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            for dec in node.decorator_list:
                if isinstance(dec, ast.Name) and dec.id in skip_aliases:
                    violations.append(
                        f"{rel}:{dec.lineno}: forbidden skip/expectedFailure decorator '@{dec.id}'"
                    )
                elif isinstance(dec, ast.Attribute) and dec.attr in skip_names:
                    violations.append(
                        f"{rel}:{dec.lineno}: forbidden skip/expectedFailure decorator '@...{dec.attr}'"
                    )
        elif isinstance(node, ast.Call):
            func = node.func
            func_name = ""
            if isinstance(func, ast.Name):
                func_name = func.id
            elif isinstance(func, ast.Attribute):
                func_name = func.attr

            kw_map = {kw.arg: kw.value for kw in node.keywords if kw.arg is not None}

            if func_name in dynamic_import_aliases:
                candidate_args: list[ast.AST] = list(node.args[:2])
                for kw_name in ("name", "package"):
                    if kw_name in kw_map:
                        candidate_args.append(kw_map[kw_name])
                for arg_node in candidate_args:
                    folded = _const_str(arg_node)
                    if folded is not None and _is_forbidden_import_target(folded):
                        violations.append(
                            f"{rel}:{node.lineno}: forbidden dynamic import '{folded}'"
                        )

            if func_name in skip_aliases:
                violations.append(
                    f"{rel}:{node.lineno}: forbidden skip/expectedFailure call '{func_name}'"
                )

            if func_name == "assertTrue":
                expr_node = node.args[0] if node.args else kw_map.get("expr")
                if expr_node is not None:
                    is_const, val = _const_scalar(expr_node)
                    if is_const and bool(val) is True:
                        violations.append(f"{rel}:{node.lineno}: dummy constant assertTrue({val!r})")
            elif func_name == "assertFalse":
                expr_node = node.args[0] if node.args else kw_map.get("expr")
                if expr_node is not None:
                    is_const, val = _const_scalar(expr_node)
                    if is_const and bool(val) is False:
                        violations.append(f"{rel}:{node.lineno}: dummy constant assertFalse({val!r})")
            elif func_name == "assertEqual":
                a0 = node.args[0] if len(node.args) >= 1 else kw_map.get("first")
                a1 = node.args[1] if len(node.args) >= 2 else kw_map.get("second")
                if a0 is not None and a1 is not None:
                    ok0, v0 = _const_scalar(a0)
                    ok1, v1 = _const_scalar(a1)
                    if ok0 and ok1 and v0 == v1:
                        violations.append(
                            f"{rel}:{node.lineno}: dummy constant assertEqual({v0!r}, {v1!r})"
                        )
        elif isinstance(node, ast.Raise) and node.exc is not None:
            exc_src = ast.unparse(node.exc)
            exc_name = ""
            if isinstance(node.exc, ast.Name):
                exc_name = node.exc.id
            elif isinstance(node.exc, ast.Call):
                if isinstance(node.exc.func, ast.Name):
                    exc_name = node.exc.func.id
                elif isinstance(node.exc.func, ast.Attribute):
                    exc_name = node.exc.func.attr
            if "SkipTest" in exc_src or exc_name in skip_aliases:
                violations.append(f"{rel}:{node.lineno}: forbidden raise SkipTest")
        elif isinstance(node, ast.Assert):
            is_const, val = _const_scalar(node.test)
            if is_const and bool(val) is True:
                violations.append(f"{rel}:{node.lineno}: dummy 'assert True'")
            elif (
                isinstance(node.test, ast.Compare)
                and len(node.test.ops) == 1
                and len(node.test.comparators) == 1
            ):
                ok_l, vl = _const_scalar(node.test.left)
                ok_r, vr = _const_scalar(node.test.comparators[0])
                if ok_l and ok_r:
                    op = node.test.ops[0]
                    if (
                        (isinstance(op, ast.Eq) and vl == vr)
                        or (isinstance(op, ast.NotEq) and vl != vr)
                        or (isinstance(op, ast.Is) and vl is vr)
                    ):
                        violations.append(
                            f"{rel}:{node.lineno}: dummy constant assert '{ast.unparse(node.test)}'"
                        )

    return violations


class TestSuiteIntegrityAndHygiene(unittest.TestCase):
    """Meta-checks verifying Tier 1–4 modules exist, import cleanly, meet density floors, and never cheat."""

    def test_tier_modules_exist_parse_import_and_meet_density_thresholds(self) -> None:
        errors: list[str] = []
        for mod_stem, min_tests in EXPECTED_TIER_SPECS:
            mod_path = E2E_DIR / f"{mod_stem}.py"
            if not mod_path.is_file():
                errors.append(f"Missing required tier module: {mod_path.relative_to(helpers.REPO_ROOT)}")
                continue
            try:
                ast.parse(mod_path.read_text(encoding="utf-8"), filename=str(mod_path))
            except SyntaxError as exc:
                errors.append(f"SyntaxError in {mod_stem}.py: {exc}")
                continue
            try:
                imported = importlib.import_module(f"tests.e2e.{mod_stem}")
            except Exception as exc:  # noqa: BLE001
                errors.append(f"Import failed for tests.e2e.{mod_stem}: {exc}")
                continue
            count = _count_unittest_cases(imported)
            if count < min_tests:
                errors.append(
                    f"tests.e2e.{mod_stem} discovered only {count} tests (minimum required: {min_tests})"
                )
        self.assertEqual(errors, [], "\n".join(errors))

    def test_ast_hygiene_zero_scripts_imports_skips_or_dummies(self) -> None:
        target_files = sorted(E2E_DIR.glob("*.py"))
        self.assertGreaterEqual(
            len(target_files),
            8,
            f"Expected >= 8 Python modules under tests/e2e/, found {[p.name for p in target_files]}",
        )
        violations: list[str] = []
        for py_path in target_files:
            violations.extend(_audit_ast_hygiene(py_path))
        self.assertEqual(violations, [], "AST hygiene violations found:\n" + "\n".join(violations))

    def test_ast_hygiene_mutation_controls_catch_sneaky_evasions(self) -> None:
        """Prove _audit_ast_hygiene() handles out-of-repo paths and catches all 12 sneaky evasions."""
        with tempfile.TemporaryDirectory(prefix="e2e_ast_mut_") as tmp:
            tmp_path = Path(tmp)
            clean_file = tmp_path / "clean_case.py"
            clean_file.write_text(
                "import unittest\nclass T(unittest.TestCase):\n"
                "    def test_ok(self):\n        x = 2\n        self.assertEqual(x, 2)\n",
                encoding="utf-8",
            )
            self.assertEqual(
                _audit_ast_hygiene(clean_file),
                [],
                "Clean file outside REPO_ROOT must return zero AST hygiene violations.",
            )

            evasion_cases: list[tuple[str, str]] = [
                (
                    "bare_unittest_expected_failure",
                    "import unittest\nclass T(unittest.TestCase):\n"
                    "    @unittest.expectedFailure\n    def test_a(self):\n        pass\n",
                ),
                (
                    "imported_bare_expected_failure",
                    "from unittest import expectedFailure\nclass T:\n"
                    "    @expectedFailure\n    def test_a(self):\n        pass\n",
                ),
                (
                    "aliased_skip_import",
                    "from unittest import skip as sk\nclass T:\n"
                    "    @sk('aliased')\n    def test_a(self):\n        pass\n",
                ),
                (
                    "aliased_skiptest_raise",
                    "from unittest import SkipTest as ST\ndef f():\n    raise ST('aliased')\n",
                ),
                (
                    "import_module_kwarg_name",
                    "import importlib\nimportlib.import_module(name='scripts.validate_content')\n",
                ),
                (
                    "import_module_kwarg_package",
                    "import importlib\nimportlib.import_module('.build_docs', package='scripts')\n",
                ),
                (
                    "dunder_import_kwarg_name",
                    "__import__(name='scripts')\n",
                ),
                (
                    "import_module_string_concat",
                    "import importlib\nimportlib.import_module('scripts' + '.build_docs')\n",
                ),
                (
                    "aliased_import_module",
                    "from importlib import import_module as im\nim('scripts.build_docs')\n",
                ),
                (
                    "assert_true_kwarg",
                    "def f(self):\n    self.assertTrue(expr=True)\n",
                ),
                (
                    "assert_equal_kwargs",
                    "def f(self):\n    self.assertEqual(first=1, second=1)\n",
                ),
                (
                    "assert_const_compare",
                    "def f():\n    assert 1 == 1\n",
                ),
                (
                    "assert_const_str_compare",
                    "def f():\n    assert 'a' == 'a'\n",
                ),
                (
                    "assigned_alias_import_module",
                    "import importlib\nim = importlib.import_module\nim('app.src.main')\n",
                ),
            ]
            for name, snippet in evasion_cases:
                bad_file = tmp_path / f"bad_{name}.py"
                bad_file.write_text(snippet, encoding="utf-8")
                hits = _audit_ast_hygiene(bad_file)
                self.assertTrue(
                    hits,
                    f"_audit_ast_hygiene() failed to catch evasion {name!r}:\n{snippet}",
                )


class TestHelperMutationControls(unittest.TestCase):
    """Positive and negative mutation tests proving helpers.py scanners and loaders work genuinely."""

    def test_copyright_scanner_all_categories_and_negative_controls(self) -> None:
        self.assertEqual(len(helpers.COPYRIGHT_RULES), 98)
        self.assertEqual(len(helpers.BANNED_EXACT_UNIT_TITLES), 19)
        self.assertEqual(len(helpers.EXPECTED_DATA_TESTIDS), 29)

        # Positive controls: all 5 categories A, B1, C, D, E
        positive_samples = [
            ("A", "Vocabulary taken from Flocabulary Word Up Yellow by Macmillan Education."),
            ("A", "Ready for FCE exercises by Roy Norris and First Certificate Organiser."),
            ("A", "Grammar slides adapted from Kelly Mott (frenglish.ru)."),
            ("B1", "Unit song: Shakespeare Is Hip-Hop and HOME COMFORT (Paper 3)."),
            ("C", "Target reader is fully informed. HKSAR 3-3-4 system at 1 Green Lane, Euxton."),
            ("C", "Hussain failed the test. Practice at perfect-english-grammar.com."),
            ("D", "ROC van Amsterdam locatie AirPort class ATHTH6m using Wizer.me for Acadamic Writing."),
            ("E", "TODO finish this unit, FIXME later, TBD, Lorem ipsum dolor sit amet."),
        ]
        seen_categories: set[str] = set()
        for expected_cat, sample in positive_samples:
            hits = helpers.scan_text_for_copyright(sample, "mutation")
            self.assertTrue(hits, f"Expected copyright hit for category {expected_cat}: {sample!r}")
            for hit in hits:
                m = re.search(r"\[[A-E]\d+_[^/]+/([A-E0-9]+)\]", hit)
                if m:
                    seen_categories.add(m.group(1))
        self.assertTrue({"A", "B1", "C", "D", "E"}.issubset(seen_categories), f"Seen: {seen_categories}")

        # Positive & negative controls for Tier B2 exact unit titles (incl. curly apostrophes,
        # collapsed whitespace, and erk_units[].theme)
        tainted_level = {
            "level_id": "b1",
            "vocabulary_units": [
                {"theme": "Friends"},
                {"theme": "We\u2019re Coming Up"},
                {"theme": "It\u2019s Alright"},
                {"theme": "Sustainable Mobility"},
            ],
            "erk_units": [
                {"title": "Going Places"},
                {"title": "The  Modern  World"},
                {"title": "Unit 4", "theme": "The Modern World"},
            ],
            "modules": [{"name": "Workplace Communication"}],
        }
        b2_hits = helpers.scan_level_unit_titles(tainted_level)
        self.assertEqual(len(b2_hits), 6, f"Expected 6 B2 hits, got: {b2_hits}")

        # Positive & negative controls for book_assignments title-lock guard (incl. title field)
        tainted_books = {
            "level_id": "a2",
            "book_assignments": [
                {
                    "id": "a2_book1",
                    "title": "Book Assignment 1: Charlie and the Chocolate Factory (Roald Dahl)",
                    "student_instructions_md": "Choose any A2 book you enjoy.",
                    "universal_questions": [
                        "Explain what happens in Charlie and the Chocolate Factory when Willy Wonka arrives."
                    ],
                }
            ],
        }
        title_lock_hits = helpers.scan_book_assignments_title_lock(tainted_books)
        self.assertGreaterEqual(
            len(title_lock_hits),
            2,
            f"Expected title-lock hits on both title and universal_questions, got: {title_lock_hits}",
        )
        self.assertTrue(
            any(".title violated title-lock" in h for h in title_lock_hits),
            f"Expected title field title-lock hit, got: {title_lock_hits}",
        )

        clean_books = {
            "level_id": "a2",
            "book_assignments": [
                {
                    "id": "a2_book1",
                    "title": "Book Assignment 1: Free Choice Fiction",
                    "student_instructions_md": "Choose any English book at A2 level (80–150 pages).",
                    "universal_questions": [
                        "Describe the main character's biggest challenge and how they respond to it."
                    ],
                }
            ],
        }
        self.assertEqual(helpers.scan_book_assignments_title_lock(clean_books), [])

        # Negative controls: legitimate MBO/English sentences MUST produce 0 false positives
        legitimate_sentences = [
            "Veel tweetalige opleidingen gebruiken een extern certificaat zoals Cambridge/Anglia.",
            "Voorbeeld A — Travel, Hospitality & Luchtvaart in het MBO.",
            "Vul hier [Naam ROC / MBO-instelling] en [Invullen] in.",
            "Always look a word up in an English dictionary if you are unsure.",
            "Students ready for first-year airport hospitality internships practise customer service.",
            "This module prepares students who are ready for advanced academic discussions.",
            "Mr Pearson and Ms Collins discussed pet care and local tourism projects.",
            "Leaving behind family, friends, and a familiar routine can feel challenging.",
            "Never reuse your password on shared school computers.",
            "Homo Sapiens adapted to diverse climates over thousands of years.",
            "Make a quick todo list before starting your group presentation.",
        ]
        for sentence in legitimate_sentences:
            hits = helpers.scan_text_for_copyright(sentence, "neg_control")
            self.assertEqual(hits, [], f"False positive on legitimate prose {sentence!r}: {hits}")

    def test_confidentiality_and_formatting_defect_scanners(self) -> None:
        tainted_student = (
            "VERTROUWELIJK — CONFIDENTIAL — ALLEEN VOOR DOCENTEN. "
            "Antwoordsleutel & Answer Key met Luistertranscripten."
        )
        hits = helpers.scan_student_confidentiality(tainted_student)
        self.assertGreaterEqual(len(hits), 5, f"Expected multiple confidentiality hits, got: {hits}")

        clean_student = (
            "Beoordelingsrubric (100 punten). Lees de instructies zorgvuldig en werk zelfstandig. "
            "Option A: Secret and confidential workplace information."
        )
        self.assertEqual(helpers.scan_student_confidentiality(clean_student), [])

        teacher_ok = "VERTROUWELIJK\nAntwoordsleutel\nLuistertranscripten\nAlle antwoorden."
        self.assertEqual(helpers.scan_teacher_confidentiality(teacher_ok), [])
        teacher_missing = "VERTROUWELIJK\nAlleen instructies zonder sleutel."
        self.assertEqual(len(helpers.scan_teacher_confidentiality(teacher_missing)), 2)

        defective_doc = (
            "#### Raw H4 Heading\n"
            '<div class="page-break"></div>\n'
            "```json\n{}\n```\n"
            "Some **raw bold** and [raw link](https://example.org) and <p>raw html</p>."
        )
        defect_hits = helpers.scan_formatting_defects(defective_doc)
        self.assertEqual(len(defect_hits), 6, f"Expected all 6 defect patterns to match, got: {defect_hits}")
        self.assertEqual(helpers.scan_formatting_defects("Clean rendered text with proper headings."), [])

    def test_nl_en_language_scorer_separation(self) -> None:
        dutch_prose = (
            "Tijdens deze opdracht lezen studenten een korte tekst en beantwoorden alle vragen "
            "zonder hulp. De docent geeft daarna uitleg over de woordenschat en grammatica zodat "
            "iedere student voldoende oefeningen maakt voor het onderdeel luisteren en schrijven."
        )
        english_prose = (
            "During this task, students read a short passage and answer every question without "
            "assistance. However, you should explain your answer with clear examples from the text "
            "and write complete sentences that describe both perspectives."
        )
        nl_stats = helpers.compute_nl_en_stats(dutch_prose)
        en_stats = helpers.compute_nl_en_stats(english_prose)

        self.assertGreaterEqual(nl_stats["nl_share"], 0.80, f"Unexpected NL stats: {nl_stats}")
        self.assertLessEqual(en_stats["nl_share"], 0.05, f"Unexpected EN stats: {en_stats}")
        self.assertGreaterEqual(en_stats["en_share"], 0.85, f"Unexpected EN stats: {en_stats}")

        synthetic_level = {
            "modules": [{"lessons": [{"theory_md": "Write clear sentences about your internship."}]}],
            "grammar_units": [
                {
                    "explanation_en_md": "Students should use the present simple for routines.",
                    "explanation_nl_md": "Studenten gebruiken deze tijd voor dagelijkse gewoonten.",
                }
            ],
            "vocabulary_units": [{"words": [{"word": "schedule", "translation_nl": "rooster"}]}],
            "listening_tracks": [{"dialogue": [{"speaker": "Narrator", "text": "Listen carefully to the passage."}]}],
        }
        en_text = helpers.collect_level_student_en_text(synthetic_level)
        self.assertIn("present simple", en_text)
        self.assertNotIn("dagelijkse gewoonten", en_text)
        self.assertNotIn("rooster", en_text)

    def test_modular_level_loader_merge_duplicates_and_fallback(self) -> None:
        with tempfile.TemporaryDirectory(prefix="e2e_loader_") as tmp:
            root = Path(tmp)
            b1_dir = root / "b1"
            b1_dir.mkdir()
            sample_parts = {
                "meta.json": {"level_id": "b1", "cefr_code": "B1", "title": "Niveau B1"},
                "modules.json": {"modules": []},
                "vocabulary.json": {"vocabulary_units": [], "vocabulary_tests": [], "collocation_modules": []},
                "grammar.json": {"grammar_units": [], "grammar_tests": []},
                "erk_units.json": {"erk_units": [], "erk_subtests": []},
                "books.json": {"reading_list": [], "book_assignments": []},
                "final_test.json": {"final_test": {}},
                "listening_tracks.json": {"listening_tracks": []},
                "rubrics.json": {"rubrics": []},
            }
            for fname, payload in sample_parts.items():
                (b1_dir / fname).write_text(json.dumps(payload), encoding="utf-8")

            merged = helpers.load_level_data("b1", content_dir=root)
            self.assertEqual(merged["level_id"], "b1")
            self.assertIn("rubrics", merged)
            self.assertEqual(helpers.discover_present_levels(root), ["b1"])

            # Incomplete modular directory must raise FileNotFoundError
            (b1_dir / "rubrics.json").unlink()
            with self.assertRaises(FileNotFoundError):
                helpers.load_level_data("b1", content_dir=root)

            # Duplicate top-level key across modular files must raise ValueError
            (b1_dir / "rubrics.json").write_text(
                json.dumps({"rubrics": [], "modules": []}),
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                helpers.load_level_data("b1", content_dir=root)

            # Monolithic level_data.json fallback
            a2_dir = root / "a2"
            a2_dir.mkdir()
            (a2_dir / "level_data.json").write_text(
                json.dumps({"level_id": "a2", "cefr_code": "A2", "modules": []}),
                encoding="utf-8",
            )
            a2_data = helpers.load_level_data("a2", content_dir=root)
            self.assertEqual(a2_data["cefr_code"], "A2")
            self.assertEqual(helpers.discover_present_levels(root), ["a2", "b1"])

            # Missing level raises FileNotFoundError
            with self.assertRaises(FileNotFoundError):
                helpers.load_level_data("c1", content_dir=root)

    def test_webapp_preview_server_missing_dist_spa_fallback_and_strict_404(self) -> None:
        with tempfile.TemporaryDirectory(prefix="e2e_srv_") as tmp:
            tmp_path = Path(tmp)
            empty_dist = tmp_path / "empty_dist"
            empty_dist.mkdir()

            # Missing index.html MUST raise AssertionError (never SkipTest)
            with self.assertRaises(AssertionError) as ctx:
                helpers.WebappPreviewServer(dist_dir=empty_dist, mode="static").start()
            self.assertIn("build_webapp_data.py", str(ctx.exception))

            # Build minimal SPA fixture
            spa_dist = tmp_path / "spa_dist"
            (spa_dist / "assets").mkdir(parents=True)
            (spa_dist / "audio" / "b1").mkdir(parents=True)
            (spa_dist / "index.html").write_text(
                "<!doctype html><html><body><h1>SPA Root</h1></body></html>",
                encoding="utf-8",
            )
            (spa_dist / "assets" / "app.js").write_text("console.log('ok');", encoding="utf-8")
            (spa_dist / "audio" / "b1" / "practice.mp3").write_bytes(b"ID3\x03\x00\x00\x00\x00\x00\x00testmp3data")

            with helpers.WebappPreviewServer(dist_dir=spa_dist, mode="static") as base_url:
                # 1. Root & index.html return 200
                with urllib.request.urlopen(f"{base_url}/index.html", timeout=5) as resp:
                    self.assertEqual(resp.status, 200)
                    self.assertIn("SPA Root", resp.read().decode("utf-8"))

                # 2. Extensionless SPA route falls back to index.html
                with urllib.request.urlopen(f"{base_url}/portfolio/student-1", timeout=5) as resp:
                    self.assertEqual(resp.status, 200)
                    self.assertIn("SPA Root", resp.read().decode("utf-8"))

                # 3. Existing audio supports HTTP Range 206
                req = urllib.request.Request(f"{base_url}/audio/b1/practice.mp3", headers={"Range": "bytes=0-3"})
                with urllib.request.urlopen(req, timeout=5) as resp:
                    self.assertEqual(resp.status, 206)
                    self.assertEqual(resp.read(), b"ID3\x03")

                # 4. Missing audio, missing assets, traversal, and embedded NUL strictly return HTTP 404
                for missing_path in (
                    "/audio/secret_exam.mp3",
                    "/assets/missing.js",
                    "/unknown.json",
                ):
                    with self.assertRaises(urllib.error.HTTPError) as err_ctx:
                        urllib.request.urlopen(f"{base_url}{missing_path}", timeout=5)
                    self.assertEqual(err_ctx.exception.code, 404, f"Expected 404 for {missing_path}")

                parsed_url = urllib.parse.urlsplit(base_url)
                conn = http.client.HTTPConnection(parsed_url.hostname or "127.0.0.1", parsed_url.port, timeout=5)
                try:
                    conn.request("GET", "/%00")
                    nul_resp = conn.getresponse()
                    nul_body = nul_resp.read()
                    self.assertEqual(nul_resp.status, 404, f"Expected clean 404 on GET /%00, got {nul_resp.status}")
                    self.assertEqual(nul_body, b"Not Found")

                    # Defense-in-depth: overly long single path segment (>255 bytes -> ENAMETOOLONG) returns clean 404
                    conn.request("GET", "/" + ("a" * 5000))
                    long_resp = conn.getresponse()
                    long_body = long_resp.read()
                    self.assertEqual(
                        long_resp.status,
                        404,
                        f"Expected clean 404 on ENAMETOOLONG path, got {long_resp.status}",
                    )
                    self.assertEqual(long_body, b"Not Found")
                finally:
                    conn.close()

            # 5. After context exit, server socket is closed
            with self.assertRaises(urllib.error.URLError):
                urllib.request.urlopen(f"{base_url}/index.html", timeout=2)

    def test_inspect_docx_lossless_table_extraction_synthetic_and_m1(self) -> None:
        """Regression test for lxml cell._tc proxy-reuse bug: 100% table cell extraction."""
        with tempfile.TemporaryDirectory(prefix="e2e_docx_") as tmp:
            docx_path = Path(tmp) / "multi_row_regression.docx"
            doc = docx.Document()
            doc.add_paragraph("Intro paragraph before table.")

            # Multi-row table with horizontal merge, vertical merge, nested table, and OOXML flags
            rows_n, cols_n = 12, 4
            tbl = doc.add_table(rows=rows_n, cols=cols_n)
            expected_tokens: set[str] = set()
            for r in range(rows_n):
                tr_pr = tbl.rows[r]._tr.get_or_add_trPr()
                if r == 0:
                    tr_pr.append(OxmlElement("w:tblHeader"))
                tr_pr.append(OxmlElement("w:cantSplit"))
                for c in range(cols_n):
                    token = f"CELL_R{r:02d}_C{c:02d}_MARKER"
                    tbl.cell(r, c).text = token
                    expected_tokens.add(token)

            # Horizontal merge on row 3, cols 1..2
            expected_tokens.discard("CELL_R03_C01_MARKER")
            expected_tokens.discard("CELL_R03_C02_MARKER")
            tbl.cell(3, 1).merge(tbl.cell(3, 2))
            tbl.cell(3, 1).text = "MERGED_HORIZ_UNIQUE"
            expected_tokens.add("MERGED_HORIZ_UNIQUE")

            # Vertical merge on col 3, rows 5..7
            for vr in (5, 6, 7):
                expected_tokens.discard(f"CELL_R{vr:02d}_C03_MARKER")
            tbl.cell(5, 3).merge(tbl.cell(7, 3))
            tbl.cell(5, 3).text = "MERGED_VERT_UNIQUE"
            expected_tokens.add("MERGED_VERT_UNIQUE")

            # Nested table inside cell (10, 0)
            nested = tbl.cell(10, 0).add_table(rows=2, cols=2)
            nested.cell(0, 0).text = "NESTED_CELL_ALPHA"
            nested.cell(1, 1).text = "NESTED_CELL_OMEGA"
            expected_tokens.update({"NESTED_CELL_ALPHA", "NESTED_CELL_OMEGA"})

            doc.add_page_break()
            doc.add_paragraph("Second page paragraph.")

            # Footer with OOXML PAGE / NUMPAGES fields
            footer_p = doc.sections[0].footer.paragraphs[0]
            for fld_name in ("PAGE", "NUMPAGES"):
                run = footer_p.add_run()
                fld_begin = OxmlElement("w:fldChar")
                fld_begin.set(qn("w:fldCharType"), "begin")
                instr = OxmlElement("w:instrText")
                instr.text = f" {fld_name} "
                fld_end = OxmlElement("w:fldChar")
                fld_end.set(qn("w:fldCharType"), "end")
                run._r.extend([fld_begin, instr, fld_end])

            doc.save(str(docx_path))

            info = helpers.inspect_docx(docx_path)
            extracted = info["text"]
            missing = sorted(tok for tok in expected_tokens if tok not in extracted)
            self.assertEqual(missing, [], f"inspect_docx() dropped table cells: {missing}")
            self.assertEqual(
                extracted.count("MERGED_HORIZ_UNIQUE"),
                1,
                "Horizontal merged cell must be deduplicated to exactly 1 occurrence.",
            )
            self.assertEqual(
                extracted.count("MERGED_VERT_UNIQUE"),
                1,
                "Vertical merged cell must be deduplicated to exactly 1 occurrence.",
            )
            self.assertTrue(info["has_tbl_header"], "Expected w:tblHeader detection.")
            self.assertTrue(info["has_cant_split"], "Expected w:cantSplit detection.")
            self.assertTrue(info["has_page_break"], "Expected w:br type='page' detection.")
            self.assertTrue(info["has_page_number_fields"], "Expected PAGE/NUMPAGES footer detection.")

        # Empirical M1 verification 1: Studiehandleiding Table 5 Orwell [Publiek domein EU] rows
        studie_docx = helpers.DIST_DOCS_DIR / "algemeen" / "01_Studiehandleiding_Engels_op_Niveau.docx"
        studie_text = helpers.inspect_docx(studie_docx)["text"]
        for orwell_title in ("Animal Farm", "1984"):
            self.assertRegex(
                studie_text,
                rf"{re.escape(orwell_title)}[^\n]{{0,80}}\[Publiek\s+domein\s+EU\]",
                f"helpers.inspect_docx() missed {orwell_title} [Publiek domein EU] row in {studie_docx.name}",
            )

        # Empirical M1 verification 2: Niveaumeting B1 Docent rubric criteria table cells
        b1_docent_docx = (
            helpers.DIST_DOCS_DIR / "niveaumeting" / "Niveaumeting_B1_Regulier_Docent_Antwoorden.docx"
        )
        b1_docent_text = helpers.inspect_docx(b1_docent_docx)["text"]
        self.assertIn(
            "Inhoud & Opdrachtvervulling",
            b1_docent_text,
            f"helpers.inspect_docx() dropped rubric criterion cell in {b1_docent_docx.name}",
        )
        cfg = helpers.load_niveaumeting_config()
        b1_track = next(t for t in cfg["tracks"] if t["id"] == "regulier_b1")
        for skill in ("writing", "speaking"):
            for crit in b1_track[skill]["rubric"]["criteria"]:
                self.assertIn(
                    crit["name"],
                    b1_docent_text,
                    f"helpers.inspect_docx() dropped {skill} rubric criterion {crit['name']!r} in {b1_docent_docx.name}",
                )

    def test_collect_all_level_questions_schema_v2_enrichment_and_use_of_english(self) -> None:
        """Verify collect_all_level_questions() captures schema v2 enrichment units & subtest use_of_english_questions."""
        q_template = lambda qid: {  # noqa: E731
            "id": qid,
            "type": "mcq",
            "prompt": f"Prompt for {qid}",
            "options": ["A. Alpha", "B. Beta", "C. Gamma"],
            "answer": "A",
            "points": 1,
            "explanation": f"Explanation for {qid}",
        }
        synthetic_level = {
            "level_id": "b2",
            "grammar_units": [
                {
                    "id": "b2_g1",
                    "explanation_en_md": "Students use perfect aspect to link past and present.",
                    "exercises": [q_template("q_gram_std")],
                    "deepening_exercises": [q_template("q_gram_deep")],
                }
            ],
            "grammar_enrichment_units": [
                {
                    "id": "b2_enrich_modals",
                    "explanation_en_md": "Modals of deduction express certainty about present situations.",
                    "explanation_nl_md": "Modale werkwoorden drukken zekerheid uit.",
                    "exercises": [q_template("q_enrich_ex1")],
                    "deepening_exercises": [q_template("q_enrich_deep1")],
                }
            ],
            "erk_subtests": [
                {
                    "id": "b2_subtest_1",
                    "reading": {"passages": [{"questions": [q_template("q_sub_read")]}]},
                    "listening": {"questions": [q_template("q_sub_list")]},
                    "use_of_english_questions": [q_template("q_sub_uoe_v2_a"), q_template("q_sub_uoe_v2_b")],
                },
                {
                    "id": "b2_subtest_legacy_compat",
                    "use_of_english": {"questions": [q_template("q_sub_uoe_legacy")]},
                },
            ],
        }

        collected = helpers.collect_all_level_questions(synthetic_level)
        by_id = {q["id"]: loc for loc, q in collected}
        expected_ids = {
            "q_gram_std",
            "q_gram_deep",
            "q_enrich_ex1",
            "q_enrich_deep1",
            "q_sub_read",
            "q_sub_list",
            "q_sub_uoe_v2_a",
            "q_sub_uoe_v2_b",
            "q_sub_uoe_legacy",
        }
        self.assertEqual(set(by_id.keys()), expected_ids, f"Collected question map: {by_id}")
        self.assertIn("grammar_enrichment_units[b2_enrich_modals].exercises", by_id["q_enrich_ex1"])
        self.assertIn("grammar_enrichment_units[b2_enrich_modals].deepening_exercises", by_id["q_enrich_deep1"])
        self.assertIn("erk_subtests[b2_subtest_1].use_of_english_questions", by_id["q_sub_uoe_v2_a"])
        self.assertIn("erk_subtests[b2_subtest_legacy_compat].use_of_english.questions", by_id["q_sub_uoe_legacy"])

        en_text = helpers.collect_level_student_en_text(synthetic_level)
        self.assertIn("Modals of deduction express certainty", en_text)
        self.assertNotIn("Modale werkwoorden", en_text)

    def test_inspect_imscc_positive_and_negative_mutation_controls(self) -> None:
        """Verify inspect_imscc() parses valid cartridges and rejects missing manifest / malformed XML."""
        with tempfile.TemporaryDirectory(prefix="e2e_imscc_") as tmp:
            tmp_path = Path(tmp)

            # 1. Positive control: valid minimal CC 1.1 cartridge
            good_imscc = tmp_path / "valid.imscc"
            manifest_xml = """<?xml version="1.0" encoding="UTF-8"?>
<manifest identifier="m1" xmlns="http://www.imsglobal.org/xsd/imsccv1p1/imscp_v1p1">
  <metadata><schema>IMS Common Cartridge</schema><schemaversion>1.1.0</schemaversion></metadata>
  <organizations><organization identifier="org1"><item identifier="i1" identifierref="res_w1"/></organization></organizations>
  <resources>
    <resource identifier="res_w1" type="webcontent" href="wiki_content/docent.html">
      <file href="wiki_content/docent.html"/>
    </resource>
    <resource identifier="res_a1" type="associatedcontent/imscc_xmlv1p1/learning-application-resource" href="web_resources/audio/sample.mp3">
      <file href="web_resources/audio/sample.mp3"/>
    </resource>
  </resources>
</manifest>"""
            module_meta_xml = """<?xml version="1.0" encoding="UTF-8"?>
<modules xmlns="http://canvas.instructure.com/xsd/cccv1p0">
  <module identifier="mod1">
    <title>1. Start</title><workflow_state>active</workflow_state><position>1</position>
    <items>
      <item identifier="it1">
        <content_type>WikiPage</content_type>
        <title>[DOCENT] Handleiding</title>
        <workflow_state>unpublished</workflow_state>
        <identifierref>res_w1</identifierref>
        <position>1</position>
      </item>
    </items>
  </module>
</modules>"""
            rubrics_xml = """<?xml version="1.0" encoding="UTF-8"?>
<rubrics xmlns="http://canvas.instructure.com/xsd/cccv1p0">
  <rubric identifier="rub1">
    <title>Sample 100p Rubric</title><points_possible>100</points_possible>
    <criteria><criterion><criterion_id>c1</criterion_id><description>Content</description><points>100</points>
      <ratings><rating><id>r1</id><description>Good</description><points>100</points></rating>
      <rating><id>r0</id><description>Zero</description><points>0</points></rating></ratings>
    </criterion></criteria>
  </rubric>
</rubrics>"""
            assign_xml = """<?xml version="1.0" encoding="UTF-8"?>
<assignment identifier="asg1" xmlns="http://canvas.instructure.com/xsd/cccv1p0">
  <title>Writing Task</title><points_possible>100</points_possible>
  <workflow_state>unpublished</workflow_state>
  <rubric_identifierref>rub1</rubric_identifierref>
  <rubric_use_for_grading>true</rubric_use_for_grading>
</assignment>"""
            assess_meta_xml = """<?xml version="1.0" encoding="UTF-8"?>
<quiz identifier="q1" xmlns="http://canvas.instructure.com/xsd/cccv1p0">
  <title>Listening Quiz</title><quiz_type>practice_quiz</quiz_type>
  <allowed_attempts>-1</allowed_attempts><show_correct_answers>true</show_correct_answers>
  <workflow_state>published</workflow_state>
  <description>&lt;audio src="$IMS-CC-FILEBASE$/audio/sample.mp3"&gt;&lt;/audio&gt;</description>
</quiz>"""
            qti_xml = """<?xml version="1.0" encoding="UTF-8"?>
<questestinterop xmlns="http://www.imsglobal.org/xsd/ims_qtiasiv1p2">
  <assessment ident="q1" title="Listening Quiz"><section ident="s1">
    <item ident="item1" title="Question 1">
      <itemmetadata><qtimetadata>
        <qtimetadatafield><fieldlabel>question_type</fieldlabel><fieldentry>multiple_choice_question</fieldentry></qtimetadatafield>
        <qtimetadatafield><fieldlabel>points_possible</fieldlabel><fieldentry>1</fieldentry></qtimetadatafield>
      </qtimetadata></itemmetadata>
      <presentation><material><mattext>Pick A</mattext></material>
        <response_lid ident="resp1"><render_choice>
          <response_label ident="opt_a"><material><mattext>A</mattext></material></response_label>
          <response_label ident="opt_b"><material><mattext>B</mattext></material></response_label>
        </render_choice></response_lid>
      </presentation>
      <resprocessing><respcondition><conditionvar><varequal respident="resp1">opt_a</varequal></conditionvar></respcondition></resprocessing>
    </item>
  </section></assessment>
</questestinterop>"""
            wiki_html = (
                '<!doctype html><html><head><meta name="identifier" content="res_w1"/>'
                '<meta name="workflow_state" content="unpublished"/>'
                "<title>[DOCENT] Handleiding</title></head><body>Teacher guide</body></html>"
            )

            with zipfile.ZipFile(good_imscc, "w") as zf:
                zf.writestr("imsmanifest.xml", manifest_xml)
                zf.writestr("course_settings/module_meta.xml", module_meta_xml)
                zf.writestr("course_settings/rubrics.xml", rubrics_xml)
                zf.writestr("assignments/asg1/assignment_settings.xml", assign_xml)
                zf.writestr("q1/assessment_meta.xml", assess_meta_xml)
                zf.writestr("q1/q1.xml", qti_xml)
                zf.writestr("wiki_content/docent.html", wiki_html)
                zf.writestr("web_resources/audio/sample.mp3", b"ID3fake")

            parsed = helpers.inspect_imscc(good_imscc)
            self.assertEqual(parsed["schema"], "IMS Common Cartridge")
            self.assertEqual(parsed["schemaversion"], "1.1.0")
            self.assertEqual(parsed["audio_ref_paths"], ["audio/sample.mp3"])
            self.assertEqual(parsed["wiki_pages"][0]["meta_workflow_state"], "unpublished")
            self.assertEqual(parsed["assignments"][0]["rubric_use_for_grading"], "true")
            self.assertEqual(parsed["assessments"][0]["items"][0]["correct_idents"], ["opt_a"])

            # 2. Negative control: missing imsmanifest.xml raises ValueError
            no_manifest = tmp_path / "no_manifest.imscc"
            with zipfile.ZipFile(no_manifest, "w") as zf:
                zf.writestr("wiki_content/docent.html", wiki_html)
            with self.assertRaises(ValueError):
                helpers.inspect_imscc(no_manifest)

            # 3. Negative control: malformed XML raises ValueError
            bad_xml = tmp_path / "bad_xml.imscc"
            with zipfile.ZipFile(bad_xml, "w") as zf:
                zf.writestr("imsmanifest.xml", "<manifest><unclosed>")
            with self.assertRaises(ValueError):
                helpers.inspect_imscc(bad_xml)


class TestHeadlessChromiumSmoke(unittest.TestCase):
    """Live headless Chromium smoke check against an ephemeral static SPA fixture."""

    def test_live_chromium_testid_localstorage_print_and_bom_csv_download(self) -> None:
        fixture_html = f"""<!doctype html>
<html lang="nl">
<head>
  <meta charset="utf-8" />
  <title>E2E Chromium Smoke Fixture</title>
  <style>
    @media print {{ .no-print {{ display: none; }} }}
  </style>
</head>
<body>
  <h1 data-testid="smoke-heading">Engels op Niveau Smoke</h1>
  <div data-testid="state-indicator">empty</div>
  <button data-testid="save-state-btn" type="button">Save State</button>
  <button data-testid="download-csv-btn" type="button">Download CSV</button>
  <script>
    const KEY = {json.dumps(helpers.LOCAL_STORAGE_KEY)};
    function renderState() {{
      const raw = window.localStorage.getItem(KEY);
      document.querySelector('[data-testid="state-indicator"]').textContent = raw || 'empty';
    }}
    document.querySelector('[data-testid="save-state-btn"]').addEventListener('click', () => {{
      window.localStorage.setItem(KEY, JSON.stringify({{ version: 1, roleMode: 'docent', count: 7 }}));
      renderState();
    }});
    document.querySelector('[data-testid="download-csv-btn"]').addEventListener('click', () => {{
      const csv = '\\uFEFFNaam;Score\\nRené van Dijk;72,5\\n';
      const blob = new Blob([csv], {{ type: 'text/csv;charset=utf-8' }});
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = 'plaatsing_smoke.csv';
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    }});
    renderState();
  </script>
</body>
</html>
"""
        helpers.ensure_playwright_env()
        with tempfile.TemporaryDirectory(prefix="e2e_chrome_") as tmp:
            dist_dir = Path(tmp) / "dist"
            dist_dir.mkdir()
            (dist_dir / "index.html").write_text(fixture_html, encoding="utf-8")

            with helpers.WebappPreviewServer(dist_dir=dist_dir, mode="static") as base_url:
                console_errors: list[str] = []
                page_errors: list[str] = []
                with sync_playwright() as pw:
                    browser = pw.chromium.launch(headless=True)
                    try:
                        context = browser.new_context(
                            accept_downloads=True,
                            viewport={"width": 1280, "height": 800},
                        )
                        try:
                            page = context.new_page()
                            page.on(
                                "console",
                                lambda m: console_errors.append(m.text) if m.type == "error" else None,
                            )
                            page.on("pageerror", lambda e: page_errors.append(str(e)))
                            page.goto(base_url, wait_until="networkidle")

                            # 1. data-testid lookup
                            self.assertEqual(
                                page.get_by_test_id("smoke-heading").inner_text().strip(),
                                "Engels op Niveau Smoke",
                            )

                            # 2. localStorage persistence across reload
                            page.get_by_test_id("save-state-btn").click()
                            page.reload(wait_until="networkidle")
                            stored_raw = page.evaluate(
                                "(k) => window.localStorage.getItem(k)",
                                helpers.LOCAL_STORAGE_KEY,
                            )
                            self.assertIsNotNone(stored_raw)
                            stored = json.loads(stored_raw)
                            self.assertEqual(stored["version"], 1)
                            self.assertEqual(stored["count"], 7)

                            # 3. Print media emulation
                            page.emulate_media(media="print")
                            self.assertTrue(page.evaluate("() => window.matchMedia('print').matches"))
                            page.emulate_media(media="screen")

                            # 4. UTF-8 BOM Blob CSV download
                            with page.expect_download() as dl_info:
                                page.get_by_test_id("download-csv-btn").click()
                            dl = dl_info.value
                            self.assertEqual(dl.suggested_filename, "plaatsing_smoke.csv")
                            dl_path = Path(tmp) / dl.suggested_filename
                            dl.save_as(str(dl_path))
                            raw_bytes = dl_path.read_bytes()
                            self.assertTrue(raw_bytes.startswith(b"\xef\xbb\xbf"), "Missing UTF-8 BOM")
                            self.assertIn("René van Dijk;72,5", raw_bytes.decode("utf-8-sig"))

                            self.assertEqual(console_errors, [])
                            self.assertEqual(page_errors, [])
                        finally:
                            context.close()
                    finally:
                        browser.close()

    def test_webapp_test_case_lifecycle_and_ui_helpers(self) -> None:
        with tempfile.TemporaryDirectory(prefix="e2e_wtc_") as tmp:
            tmp_path = Path(tmp)
            missing_dir = tmp_path / "missing_dist"
            missing_dir.mkdir()

            # 1. Missing dist/ must produce a clean test FAIL (0 errors, 0 skips)
            class _MissingDistCase(helpers.WebappTestCase):
                dist_dir = missing_dir
                server_mode = "static"

                def test_should_fail_cleanly(self) -> None:
                    self.fail("Should have failed in setUp before reaching test body.")

            missing_suite = unittest.TestLoader().loadTestsFromTestCase(_MissingDistCase)
            missing_res = unittest.TestResult()
            missing_suite.run(missing_res)
            self.assertEqual(missing_res.testsRun, 1)
            self.assertEqual(len(missing_res.failures), 1)
            self.assertEqual(len(missing_res.errors), 0)
            self.assertEqual(len(missing_res.skipped), 0)
            self.assertIn("build_webapp_data.py", missing_res.failures[0][1])

            # 2. Live WebappTestCase exercises semantic helpers cleanly
            fixture_dir = tmp_path / "fixture_dist"
            fixture_dir.mkdir()
            (fixture_dir / "index.html").write_text(
                f"""<!doctype html>
<html lang="nl">
<body>
  <nav>
    <button data-testid="nav-placement" type="button">Placement</button>
    <button data-testid="nav-portfolio" type="button">Portfolio</button>
    <div data-testid="role-switcher">
      <button type="button" onclick="window.__role='Docent'">Docent</button>
      <button type="button" onclick="window.__role='Student'">Student</button>
      <button type="button" onclick="window.__role='SLB'">SLB</button>
    </div>
  </nav>
  <select data-testid="placement-track-select">
    <option value="regulier_b1">Track Regulier (B1)</option>
    <option value="hoog_b2">Track Hoog (B2)</option>
  </select>
  <div data-testid="placement-row-1">
    <input type="text" aria-label="Naam" value="Ada" />
    <input type="number" aria-label="Lezen" />
    <input type="number" aria-label="Luisteren" />
    <input type="number" aria-label="Schrijven" />
    <input type="number" aria-label="Spreken" />
  </div>
  <button data-testid="placement-csv-export" type="button">Export</button>
  <script>
    window.__role = 'Docent';
    document.querySelector('[data-testid="nav-portfolio"]').addEventListener('click', () => {{
      window.__view = 'portfolio';
    }});
    document.querySelector('[data-testid="placement-csv-export"]').addEventListener('click', () => {{
      const blob = new Blob(['\\uFEFFNaam;Gem\\nAda;70,0\\n'], {{ type: 'text/csv;charset=utf-8' }});
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = 'export.csv';
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    }});
  </script>
</body>
</html>
""",
                encoding="utf-8",
            )

            class _LiveFixtureCase(helpers.WebappTestCase):
                dist_dir = fixture_dir
                server_mode = "static"

                def test_helpers(self) -> None:
                    self.navigate_to("nav-portfolio")
                    self.assertEqual(self.page.evaluate("() => window.__view"), "portfolio")
                    self.switch_role("Student")
                    self.assertEqual(self.page.evaluate("() => window.__role"), "Student")
                    selected = self.select_dropdown_matching(
                        self.page.get_by_test_id("placement-track-select"),
                        "hoog_b2",
                    )
                    self.assertEqual(selected, "hoog_b2")
                    row = self.page.get_by_test_id("placement-row-1")
                    self.fill_placement_row_scores(row, 70, 70, 69, 70)
                    vals = row.locator("input[type='number']").evaluate_all("els => els.map(e => e.value)")
                    self.assertEqual(vals, ["70", "70", "69", "70"])
                    self.set_storage_state({"version": 1, "roleMode": "student"}, reload=True)
                    loaded = self.get_storage_state()
                    self.assertEqual(loaded, {"version": 1, "roleMode": "student"})
                    fname, data = self.download_and_read_bytes(
                        self.page.get_by_test_id("placement-csv-export")
                    )
                    self.assertEqual(fname, "export.csv")
                    self.assertTrue(data.startswith(b"\xef\xbb\xbf"))
                    self.expect_print_view_clean()
                    self.assert_no_browser_errors()

            live_suite = unittest.TestLoader().loadTestsFromTestCase(_LiveFixtureCase)
            live_res = unittest.TestResult()
            live_suite.run(live_res)
            self.assertEqual(live_res.testsRun, 1)
            self.assertEqual(live_res.failures, [], f"Failures: {live_res.failures}")
            self.assertEqual(live_res.errors, [], f"Errors: {live_res.errors}")
            self.assertEqual(live_res.skipped, [])
            # Verify clean WebappTestCase class teardown left zero live handles
            self.assertIsNone(_LiveFixtureCase._browser)
            self.assertIsNone(_LiveFixtureCase._playwright)
            self.assertIsNone(_LiveFixtureCase._server)
            self.assertIsNone(_LiveFixtureCase._base_url)

    def test_webapp_test_case_teardown_enforces_browser_errors_and_opt_out(self) -> None:
        """Verify WebappTestCase.tearDown() automatically fails on pageerror/console.error and honors opt-out."""
        with tempfile.TemporaryDirectory(prefix="e2e_wtc_err_") as tmp:
            tmp_path = Path(tmp)

            pageerr_dir = tmp_path / "spa_pageerr"
            pageerr_dir.mkdir()
            (pageerr_dir / "index.html").write_text(
                "<!doctype html><html><body><h1 data-testid='h'>PageErr</h1>"
                "<script>throw new Error('UNCAUGHT_TEARDOWN_PAGEERROR');</script></body></html>",
                encoding="utf-8",
            )

            console_dir = tmp_path / "spa_consoleerr"
            console_dir.mkdir()
            (console_dir / "index.html").write_text(
                "<!doctype html><html><body><h1 data-testid='h'>ConsoleErr</h1>"
                "<script>console.error('DELIBERATE_TEARDOWN_CONSOLE_ERROR');</script></body></html>",
                encoding="utf-8",
            )

            both_dir = tmp_path / "spa_both"
            both_dir.mkdir()
            (both_dir / "index.html").write_text(
                "<!doctype html><html><body><h1 data-testid='h'>BothErr</h1>"
                "<script>console.error('EXPECTED_404_CONSOLE_MSG');"
                "throw new Error('UNCAUGHT_STILL_FATAL_PAGEERROR');</script></body></html>",
                encoding="utf-8",
            )

            # 1. Uncaught pageerror MUST fail in tearDown even when test omits assert_no_browser_errors()
            class _AutoPageErrCase(helpers.WebappTestCase):
                dist_dir = pageerr_dir
                server_mode = "static"

                def test_omits_explicit_check(self) -> None:
                    self.assertEqual(self.page.get_by_test_id("h").inner_text().strip(), "PageErr")

            res1 = unittest.TestResult()
            unittest.TestLoader().loadTestsFromTestCase(_AutoPageErrCase).run(res1)
            self.assertEqual(res1.testsRun, 1)
            self.assertEqual(len(res1.failures), 1, f"Expected automatic pageerror failure: {res1.failures}")
            self.assertEqual(res1.errors, [])
            self.assertIn("UNCAUGHT_TEARDOWN_PAGEERROR", res1.failures[0][1])
            self.assertIsNone(_AutoPageErrCase._browser)

            # 2. Explicit assert_no_browser_errors() must NOT produce a duplicate failure in tearDown
            class _ExplicitPageErrCase(helpers.WebappTestCase):
                dist_dir = pageerr_dir
                server_mode = "static"

                def test_explicit_check(self) -> None:
                    self.assert_no_browser_errors()

            res2 = unittest.TestResult()
            unittest.TestLoader().loadTestsFromTestCase(_ExplicitPageErrCase).run(res2)
            self.assertEqual(res2.testsRun, 1)
            self.assertEqual(len(res2.failures), 1, f"Expected single failure without duplicate: {res2.failures}")
            self.assertEqual(res2.errors, [])
            self.assertIsNone(_ExplicitPageErrCase._browser)

            # 3. console.error fails automatically by default, but passes with fail_on_console_errors = False
            class _ConsoleErrCases(helpers.WebappTestCase):
                dist_dir = console_dir
                server_mode = "static"

                def test_default_fails_on_console_error(self) -> None:
                    self.assertEqual(self.page.get_by_test_id("h").inner_text().strip(), "ConsoleErr")

                def test_opt_out_allows_expected_console_error(self) -> None:
                    self.fail_on_console_errors = False
                    self.assertEqual(self.page.get_by_test_id("h").inner_text().strip(), "ConsoleErr")

            res3 = unittest.TestResult()
            unittest.TestLoader().loadTestsFromTestCase(_ConsoleErrCases).run(res3)
            self.assertEqual(res3.testsRun, 2)
            self.assertEqual(len(res3.failures), 1, f"Expected exactly 1 failure (default only): {res3.failures}")
            self.assertEqual(res3.errors, [])
            self.assertIn("DELIBERATE_TEARDOWN_CONSOLE_ERROR", res3.failures[0][1])
            self.assertIn("test_default_fails_on_console_error", str(res3.failures[0][0]))
            self.assertIsNone(_ConsoleErrCases._browser)

            # 4. Opting out of console_errors MUST STILL fail on uncaught pageerror
            class _OptOutStillCatchesPageErr(helpers.WebappTestCase):
                dist_dir = both_dir
                server_mode = "static"

                def test_opt_out_console_still_fails_pageerror(self) -> None:
                    self.fail_on_console_errors = False
                    self.assertEqual(self.page.get_by_test_id("h").inner_text().strip(), "BothErr")

            res4 = unittest.TestResult()
            unittest.TestLoader().loadTestsFromTestCase(_OptOutStillCatchesPageErr).run(res4)
            self.assertEqual(res4.testsRun, 1)
            self.assertEqual(len(res4.failures), 1, f"Expected pageerror failure despite console opt-out: {res4.failures}")
            self.assertEqual(res4.errors, [])
            self.assertIn("UNCAUGHT_STILL_FATAL_PAGEERROR", res4.failures[0][1])
            self.assertIsNone(_OptOutStillCatchesPageErr._browser)

    def test_live_chromium_react_jsx_dom_extraction_and_rubric_modal_anchoring(self) -> None:
        """Regression test for React zero-whitespace JSX TreeWalker extraction, card status isolation, and rubric modal anchoring."""
        from tests.e2e import (
            test_tier1_features,
            test_tier2_boundaries,
            test_tier3_combinations,
            test_tier4_scenarios,
        )

        # Deliberately zero inter-element whitespace matching React/Vite JSX DOM compilation.
        jsx_fixture = (
            "<!doctype html><html lang='nl'><head><meta charset='utf-8' /><title>JSX Regression Fixture</title></head><body>"
            "<select data-testid='portfolio-student-select' id='student-sel'>"
            "<option value='s1' selected>Sanne (10)</option>"
            "<option value='s2'>Other Student (99)</option>"
            "</select>"
            "<select disabled id='disabled-shell-sel'><option value='99'>Disabled 99</option></select>"
            "<div role='dialog' style='display:none' id='hidden-dialog'>"
            "<select disabled><option value='88'>Hidden 88</option></select>"
            "</div>"
            "<table><tbody>"
            "<tr data-testid='placement-row-s1'>"
            "<td>Sanne</td><td>69,75%</td><td><span>B1</span><span>Grensscore</span></td>"
            "<td><div data-testid='placement-override-s1'><button type='button'>B2</button></div></td>"
            "<td><button type='button'>Inschrijven</button></td>"
            "</tr>"
            "</tbody></table>"
            "<div data-testid='portfolio-item-b1_vocab'>"
            "<header><h3>Vocab</h3><span>Behaald (2/3)</span></header>"
            "<table><tbody><tr><td>P2</td><td><span role='status' data-status='failed'>Onvoldoende</span></td></tr></tbody></table>"
            "</div>"
            "<div data-testid='portfolio-item-c1_book1'>"
            "<header><h3>Book Assignment 1</h3><span>Behaald</span></header>"
            "<label><input type='checkbox' checked />Mondelinge verdediging vereist (5 min)</label>"
            "</div>"
            "<button type='button' data-testid='rubric-modal-open-b1_informal_writing'>Open Rubric</button>"
            "<div id='rubric-overlay' class='fixed inset-0 bg-black/50' style='display:none'>"
            "<div class='bg-white p-4'>"
            "<h3>Interactive Rubric</h3>"
            "<div data-criterion='c1'>"
            "<button type='button' class='band-btn' data-crit='c1' data-pts='50'><span>Uitstekend</span><span>50p</span></button>"
            "<button type='button' class='band-btn' data-crit='c1' data-pts='10'><span>Onvoldoende</span><span>10p</span></button>"
            "</div>"
            "<div data-criterion='c2'>"
            "<button type='button' class='band-btn' data-crit='c2' data-pts='50'><span>Uitstekend</span><span>50p</span></button>"
            "<button type='button' class='band-btn' data-crit='c2' data-pts='10'><span>Onvoldoende</span><span>10p</span></button>"
            "</div>"
            "<div id='rubric-total-box'>Totaal: <span id='rubric-total'>0</span> / 100</div>"
            "<button type='button' data-testid='rubric-save-btn'>Opslaan</button>"
            "</div></div>"
            "<script>"
            "window.__studentSelectChanges = 0;"
            "window.__rubricSavedTotal = 0;"
            "window.__scores = { c1: 0, c2: 0 };"
            "function updateTotal() {"
            "  const tot = window.__scores.c1 + window.__scores.c2;"
            "  document.getElementById('rubric-total').textContent = String(tot);"
            "  return tot;"
            "}"
            "window.__resetRubric = function() {"
            "  window.__scores = { c1: 0, c2: 0 };"
            "  updateTotal();"
            "};"
            "document.getElementById('student-sel').addEventListener('change', () => { window.__studentSelectChanges += 1; });"
            "document.querySelector('[data-testid=\"rubric-modal-open-b1_informal_writing\"]').addEventListener('click', () => {"
            "  window.__resetRubric();"
            "  document.getElementById('rubric-overlay').style.display = 'block';"
            "});"
            "document.querySelectorAll('.band-btn').forEach(btn => {"
            "  btn.addEventListener('click', () => {"
            "    window.__scores[btn.dataset.crit] = parseInt(btn.dataset.pts, 10);"
            "    updateTotal();"
            "  });"
            "});"
            "document.querySelector('[data-testid=\"rubric-save-btn\"]').addEventListener('click', () => {"
            "  window.__rubricSavedTotal = updateTotal();"
            "  document.getElementById('rubric-overlay').style.display = 'none';"
            "});"
            "</script></body></html>"
        )

        with tempfile.TemporaryDirectory(prefix="e2e_jsx_reg_") as tmp:
            fixture_dir = Path(tmp) / "dist"
            fixture_dir.mkdir()
            (fixture_dir / "index.html").write_text(jsx_fixture, encoding="utf-8")

            class _JsxRegressionCase(helpers.WebappTestCase):
                dist_dir = fixture_dir
                server_mode = "static"
                _extract_card_status_info = test_tier4_scenarios.TestTier4WebappScenarios._extract_card_status_info

                def test_react_jsx_helpers_regression(self) -> None:
                    # 1. Placement row TreeWalker word-boundary separation & override exclusion (T2, T3, T4)
                    row = self.page.get_by_test_id("placement-row-s1")
                    t2_txt = test_tier2_boundaries._Tier2WebappBase._display_text_excluding_selects(self, row)
                    t3_txt = test_tier3_combinations._Tier3WebappMixin._get_placement_advice_text(self, row)
                    t4_txt = test_tier4_scenarios.TestTier4WebappScenarios._get_placement_advice_text(self, row)
                    for label, txt in (("T2", t2_txt), ("T3", t3_txt), ("T4", t4_txt)):
                        self.assertRegex(txt, r"\b69[.,]75", f"{label} glued score cell: {txt!r}")
                        self.assertRegex(txt, r"\bB1\b", f"{label} glued level badge: {txt!r}")
                        self.assertRegex(
                            txt,
                            re.compile(r"\bgrens(?:score|geval)?\b", re.IGNORECASE),
                            f"{label} glued borderline badge: {txt!r}",
                        )
                        self.assertNotRegex(txt, r"\bB2\b", f"{label} leaked placement-override-s1 text: {txt!r}")

                    # 2. Portfolio card status sub-test row exclusion & <label> stripping (T2, T4)
                    vocab_card = self.page.get_by_test_id("portfolio-item-b1_vocab")
                    book_card = self.page.get_by_test_id("portfolio-item-c1_book1")
                    self.assertTrue(
                        test_tier2_boundaries._Tier2WebappBase._is_portfolio_item_passed(self, vocab_card),
                        "Tier 2 _is_portfolio_item_passed failed on JSX passing header with failing sub-test row.",
                    )
                    self.assertTrue(
                        test_tier2_boundaries._Tier2WebappBase._is_portfolio_item_passed(self, book_card),
                        "Tier 2 _is_portfolio_item_passed failed on JSX passing header with static <label>.",
                    )
                    vocab_info = test_tier4_scenarios.TestTier4WebappScenarios._extract_card_status_info(self, vocab_card)
                    self.assertEqual(
                        vocab_info["statusElAttr"],
                        "",
                        f"Tier 4 leaked sub-test row data-status: {vocab_info!r}",
                    )
                    self.assertRegex(vocab_info["headerText"], r"\bBehaald\b")
                    book_info = test_tier4_scenarios.TestTier4WebappScenarios._extract_card_status_info(self, book_card)
                    self.assertRegex(book_info["headerText"], r"\bBehaald\b")
                    self.assertNotRegex(book_info["fullText"], re.compile(r"vereist", re.IGNORECASE))
                    test_tier4_scenarios.TestTier4WebappScenarios._assert_item_status(
                        self, "b1_vocab", True, "JSX vocab passing header with failing P2 sub-test"
                    )
                    test_tier4_scenarios.TestTier4WebappScenarios._assert_item_status(
                        self, "c1_book1", True, "JSX book1 passing header with static oral-defence label"
                    )

                    # 3. Rubric modal save_btn anchoring without hijacking portfolio-student-select (T1, T2, T3, T4)
                    self.page.get_by_test_id("rubric-modal-open-b1_informal_writing").click()
                    self.page.get_by_test_id("rubric-save-btn").wait_for(state="visible")
                    test_tier1_features.TestDomain7WebappChromiumViews._select_all_rubric_criteria_passing(self)
                    self.assertEqual(self.page.locator("#rubric-total").inner_text().strip(), "100")

                    self.page.evaluate("() => window.__resetRubric()")
                    self.assertEqual(self.page.locator("#rubric-total").inner_text().strip(), "0")
                    test_tier2_boundaries._Tier2WebappBase._select_passing_rubric_bands_in_modal(self)
                    self.assertEqual(self.page.locator("#rubric-total").inner_text().strip(), "100")
                    self.page.get_by_test_id("rubric-save-btn").click()
                    self.assertEqual(self.page.evaluate("() => window.__rubricSavedTotal"), 100)

                    self.page.evaluate("() => { window.__rubricSavedTotal = 0; }")
                    test_tier4_scenarios.TestTier4WebappScenarios._score_via_interactive_rubric_modal(
                        self, "b1_informal_writing"
                    )
                    self.assertEqual(self.page.evaluate("() => window.__rubricSavedTotal"), 100)

                    self.page.evaluate("() => { window.__rubricSavedTotal = 0; }")
                    t3_total = test_tier3_combinations._Tier3WebappMixin._open_rubric_and_save_passing(
                        self, "b1_informal_writing"
                    )
                    self.assertEqual(t3_total, 100)
                    self.assertEqual(self.page.evaluate("() => window.__rubricSavedTotal"), 100)

                    # Confirm page-level portfolio-student-select was never hijacked across all 4 tiers
                    self.assertEqual(self.page.get_by_test_id("portfolio-student-select").input_value(), "s1")
                    self.assertEqual(self.page.evaluate("() => window.__studentSelectChanges"), 0)
                    self.assert_no_browser_errors()

            reg_res = unittest.TestResult()
            unittest.TestLoader().loadTestsFromTestCase(_JsxRegressionCase).run(reg_res)
            self.assertEqual(reg_res.testsRun, 1)
            self.assertEqual(reg_res.failures, [], f"JSX regression failures: {reg_res.failures}")
            self.assertEqual(reg_res.errors, [], f"JSX regression errors: {reg_res.errors}")
            self.assertEqual(reg_res.skipped, [])
            self.assertIsNone(_JsxRegressionCase._browser)
            self.assertIsNone(_JsxRegressionCase._playwright)
            self.assertIsNone(_JsxRegressionCase._server)


class TestMilestone1BaselineInvariants(unittest.TestCase):
    """Verify all committed Milestone 1 deliverables remain intact, valid, and compliant."""

    def test_m1_dual_licenses(self) -> None:
        content_lic = (helpers.REPO_ROOT / "LICENSE-CONTENT.md").read_text(encoding="utf-8")
        code_lic = (helpers.REPO_ROOT / "LICENSE-CODE.md").read_text(encoding="utf-8")
        self.assertIn("CC BY-SA 4.0", content_lic)
        self.assertIn("creativecommons.org/licenses/by-sa/4.0", content_lic)
        self.assertIn("MIT License", code_lic)
        self.assertIn('THE SOFTWARE IS PROVIDED "AS IS"', code_lic)

    def test_m1_deel0_markdowns(self) -> None:
        algemeen_dir = helpers.CONTENT_DIR / "algemeen"
        expected = {
            "studiehandleiding.md": "# Studiehandleiding",
            "docentenhandleiding.md": "# Docentenhandleiding",
            "sjabloon_beroepsspecifiek.md": "# Sjabloon Beroepsspecifiek Engels",
        }
        for fname, heading in expected.items():
            path = algemeen_dir / fname
            self.assertTrue(path.is_file(), f"Missing Deel 0 markdown: {path}")
            text = path.read_text(encoding="utf-8")
            self.assertIn(heading, text)
            self.assertIn("CC BY-SA 4.0", text)
            self.assertEqual(helpers.scan_text_for_copyright(text, fname), [])

        studie = (algemeen_dir / "studiehandleiding.md").read_text(encoding="utf-8")
        for orwell_title in ("Animal Farm", "1984"):
            self.assertRegex(
                studie,
                rf"{re.escape(orwell_title)}[^\n]{{0,60}}\[Publiek\s+domein\s+EU\]",
                f"Expected EU public-domain tag for {orwell_title} in studiehandleiding.md",
            )

    def test_m1_curriculum_meta_invariants(self) -> None:
        meta = helpers.load_curriculum_meta()
        rules = meta["rules"]
        self.assertEqual(rules["portfolio_pass_pct"], 70)
        self.assertEqual(rules["min_weeks_on_level"], 10)
        self.assertEqual(rules["max_test_attempts"], 4)
        self.assertEqual(rules["final_test_avg_pass_pct"], 70)
        self.assertEqual(rules["final_test_min_skill_pct"], 40)

        levels = meta["levels"]
        self.assertEqual([lvl["id"] for lvl in levels], list(helpers.LEVEL_IDS))
        portfolio_counts = [len(lvl["portfolio_items"]) for lvl in levels]
        self.assertEqual(portfolio_counts, [8, 7, 8, 9])
        self.assertEqual(sum(portfolio_counts), 32)

        final_skill_counts = [len(lvl["final_test_skills"]) for lvl in levels]
        self.assertEqual(final_skill_counts, [4, 4, 4, 4])
        self.assertEqual(sum(final_skill_counts), 16)

    def test_m1_niveaumeting_config_schema_and_rubrics(self) -> None:
        cfg = helpers.load_niveaumeting_config()
        schema_errors = helpers.validate_with_schema(cfg, helpers.SCHEMA_DIR / "placement_schema.json")
        self.assertEqual(schema_errors, [], "placement_schema errors:\n" + "\n".join(schema_errors))

        self.assertEqual(len(cfg["tracks"]), 2)
        rubric_count = 0
        for track in cfg["tracks"]:
            for ltrack in track["listening"]["tracks"]:
                speakers = ltrack["speakers"]
                self.assertIn("Narrator", speakers, f"Missing Narrator in {ltrack['id']}")
                for spk, voice in speakers.items():
                    self.assertIn(
                        voice,
                        helpers.VERIFIED_TTS_VOICES,
                        f"Unverified Edge-TTS voice {voice!r} for {spk} in {ltrack['id']}",
                    )
            for skill in ("writing", "speaking"):
                rubric = track[skill]["rubric"]
                rubric_count += 1
                self.assertEqual(rubric["total_points"], 100)
                criteria = rubric["criteria"]
                self.assertEqual(sum(c["max_points"] for c in criteria), 100)
                pass_band_sum = 0
                for crit in criteria:
                    pts = [b["points"] for b in crit["bands"]]
                    self.assertEqual(pts[0], crit["max_points"])
                    self.assertEqual(pts[-1], 0)
                    self.assertEqual(pts, sorted(pts, reverse=True))
                    pass_band_sum += pts[1]
                self.assertEqual(pass_band_sum, 70, f"Expected Band 2 sum 70p for {track['id']}.{skill}")
        self.assertEqual(rubric_count, 4)

    def test_m1_docs_pdfs_and_docxs_valid_and_anti_leak(self) -> None:
        m1_docs: list[tuple[Path, str]] = []
        for stem in helpers.CANONICAL_ALGEMEEN_DOC_STEMS:
            role = "teacher_handbook" if "Docentenhandleiding" in stem else "student"
            m1_docs.append((helpers.DIST_DOCS_DIR / "algemeen" / stem, role))
        for stem in helpers.CANONICAL_NIVEAUMETING_DOC_STEMS:
            role = "teacher_exam" if "Docent_Antwoorden" in stem else "student"
            m1_docs.append((helpers.DIST_DOCS_DIR / "niveaumeting" / stem, role))

        self.assertEqual(len(m1_docs), 7)
        for stem_path, role in m1_docs:
            pdf_info = helpers.inspect_pdf(stem_path.with_suffix(".pdf"))
            self.assertGreaterEqual(pdf_info["pages"], 1)
            self.assertIn("CC BY-SA 4.0", pdf_info["text"])
            self.assertEqual(
                helpers.scan_formatting_defects(pdf_info["text"]),
                [],
                f"Formatting defects in {pdf_info['path']}",
            )

            docx_info = helpers.inspect_docx(stem_path.with_suffix(".docx"))
            self.assertGreater(len(docx_info["text"]), 100)
            self.assertEqual(
                helpers.scan_formatting_defects(docx_info["text"]),
                [],
                f"Formatting defects in {docx_info['path']}",
            )

            if role == "student":
                self.assertEqual(
                    helpers.scan_student_confidentiality(pdf_info["text"]),
                    [],
                    f"Confidential leak in student PDF {pdf_info['path']}",
                )
                self.assertEqual(
                    helpers.scan_student_confidentiality(docx_info["text"]),
                    [],
                    f"Confidential leak in student DOCX {docx_info['path']}",
                )
            elif role == "teacher_exam":
                self.assertEqual(
                    helpers.scan_teacher_confidentiality(pdf_info["text"]),
                    [],
                    f"Missing teacher markers in PDF {pdf_info['path']}",
                )
                self.assertEqual(
                    helpers.scan_teacher_confidentiality(docx_info["text"]),
                    [],
                    f"Missing teacher markers in DOCX {docx_info['path']}",
                )

    def test_m1_audio_mp3s_valid(self) -> None:
        expected_mp3s = (
            "niveaumeting_b1_track1.mp3",
            "niveaumeting_b1_track2.mp3",
            "niveaumeting_b2_track1.mp3",
            "niveaumeting_b2_track2.mp3",
        )
        for fname in expected_mp3s:
            info = helpers.inspect_mp3(helpers.DIST_AUDIO_DIR / "niveaumeting" / fname)
            self.assertEqual(info["codec_name"], "mp3", f"Wrong codec for {fname}")
            self.assertGreaterEqual(info["duration"], 10.0, f"Track too short: {fname}")
            self.assertGreaterEqual(info["bit_rate"], 96_000, f"Unexpected bitrate for {fname}")

    def test_m1_canvas_imscc_valid_and_referential_integrity(self) -> None:
        imscc_path = helpers.DIST_CANVAS_DIR / helpers.CANONICAL_IMSCC_BY_LEVEL["niveaumeting"]
        info = helpers.inspect_imscc(imscc_path)

        self.assertEqual(info["schema"], "IMS Common Cartridge")
        self.assertEqual(info["schemaversion"], "1.1.0")
        self.assertEqual(len(info["modules"]), 3)
        self.assertEqual(len(info["rubrics"]), 4)
        self.assertEqual(len(info["assessments"]), 4)
        self.assertEqual(len(info["assignments"]), 4)

        # Every manifest href must exist in ZIP
        missing_hrefs = [h for h in info["manifest_hrefs"] if h not in info["file_set"]]
        self.assertEqual(missing_hrefs, [], f"Broken manifest hrefs: {missing_hrefs}")

        # Every org/dependency/module identifierref must exist in manifest resources
        for ref in info["org_identifierrefs"] + info["dependency_refs"]:
            self.assertIn(ref, info["resource_ids"], f"Unresolved manifest ref: {ref}")

        # Every $IMS-CC-FILEBASE$/... reference must exist under web_resources/
        self.assertEqual(len(info["audio_ref_paths"]), 4)
        for rel_path in info["audio_ref_paths"]:
            self.assertIn(f"web_resources/{rel_path}", info["file_set"], f"Missing embedded audio: {rel_path}")

        # Every rubric_identifierref resolves and every rubric totals 100p
        rubric_ids = {r["identifier"] for r in info["rubrics"]}
        for rub in info["rubrics"]:
            self.assertEqual(rub["points_possible"], 100.0)
            self.assertEqual(sum(c["points"] for c in rub["criteria"]), 100.0)
        for assign in info["assignments"]:
            self.assertIn(assign["rubric_identifierref"], rubric_ids)

        # Every QTI MCQ/TF item has valid non-empty correct_ident matching response_labels
        for quiz in info["assessments"]:
            self.assertGreater(len(quiz["items"]), 0)
            for item in quiz["items"]:
                if item["question_type"] in {"multiple_choice_question", "true_false_question"}:
                    self.assertTrue(item["correct_idents"], f"Empty correct_ident on {item['ident']}")
                    for cid in item["correct_idents"]:
                        self.assertIn(cid, item["response_labels"], f"Invalid correct_ident on {item['ident']}")

        # All 3 [DOCENT] wiki pages are unpublished in module_meta.xml
        docent_items = [
            it
            for mod in info["modules"]
            for it in mod["items"]
            if "[DOCENT]" in it["title"].upper()
        ]
        self.assertEqual(len(docent_items), 3)
        for it in docent_items:
            self.assertEqual(it["workflow_state"], "unpublished", f"Teacher item published: {it['title']}")

    def test_m1_zero_copyright_hits_across_existing_deliverables(self) -> None:
        all_hits: list[str] = []
        scanned_count = 0
        for label, text in helpers.iter_scannable_repo_text_sources(include_dist=True, include_app=False):
            scanned_count += 1
            all_hits.extend(helpers.scan_text_for_copyright(text, label))
        self.assertGreaterEqual(scanned_count, 20, "Expected at least 20 M1 scannable artifacts.")
        self.assertEqual(all_hits, [], "Copyright blocklist hits found:\n" + "\n".join(all_hits))
