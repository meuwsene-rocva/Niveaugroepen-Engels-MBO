#!/usr/bin/env python3
"""
Offline Kleine LLM Rubric-Evaluator voor Engels op Niveau (Windows).

Ondersteunt twee 100% offline backends:
  1. `llama-cpp-python` (embedded GGUF — aanbevolen voor standalone Windows .exe)
  2. Lokale Ollama server (`http://127.0.0.1:11434/api/chat`)

BELANGRIJK (AVG & EU AI Act):
  - Alle verwerking vindt 100% lokaal op het apparaat plaats (geen cloud-API).
  - Het resultaat is ALTIJD een voorlopig scoringsadvies (`human_approved = False`);
    de docent blijft eindverantwoordelijk voor definitieve beoordeling.
"""

from __future__ import annotations

import json
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass
class RubricEvaluationResult:
    rubric_id: str
    model_name: str
    criteria_scores: list[dict[str, Any]]
    total_score_pct: int
    strengths: list[str]
    improvements: list[str]
    cefr_estimate: str
    human_approved: bool = False
    latency_ms: int = 0


def build_rubric_prompt(
    rubric: dict[str, Any],
    task_prompt: str,
    student_text: str,
    level_code: str,
    feedback_language: str = "nl",
) -> tuple[str, str]:
    """Bouwt een strakke, deterministische prompt voor een klein lokaal LLM (3B–7B)."""
    criteria_lines = []
    for c in rubric["criteria"]:
        bands_txt = " | ".join(f"{b['points']}p ({b['label']}): {b['description']}" for b in c["bands"])
        criteria_lines.append(f"- {c['name']} (max {c['max_points']}p): {bands_txt}")

    lang_instruction = (
        "Schrijf sterke punten en verbeterpunten in helder, bemoedigend Nederlands."
        if feedback_language == "nl"
        else "Write strengths and improvement tips in clear, constructive British English."
    )

    system_msg = (
        "Je bent een ervaren MBO-docent Engels en ERK-assessor. "
        "Beoordeel het studentenwerk strikt aan de hand van de opgegeven 100-puntenrubric. "
        "Kies voor elk criterium een geheel getal tussen 0 en max_points. "
        "Geef UITSLUITEND geldig JSON terug volgens het gevraagde schema — geen extra tekst erbuiten. "
        f"{lang_instruction}"
    )

    user_msg = (
        f"NIVEAU: ERK {level_code}\n"
        f"OPDRACHT:\n{task_prompt}\n\n"
        f"BEOORDELINGSRUBRIC ({rubric['id']}, totaal 100 punten):\n"
        + "\n".join(criteria_lines)
        + f"\n\nSTUDENTENWERK:\n\"\"\"\n{student_text.strip()}\n\"\"\"\n\n"
        "Geef exact dit JSON-formaat terug:\n"
        "{\n"
        '  "criteria": [\n'
        '    {"name": "<criteriumnaam>", "score": <int>, "max_points": <int>, "rationale": "<korte toelichting>"}\n'
        "  ],\n"
        '  "strengths": ["<punt 1>", "<punt 2>"],\n'
        '  "improvements": ["<concreet verbeterpunt 1>", "<concreet verbeterpunt 2>"],\n'
        '  "cefr_estimate": "<A1|A2|B1|B2|C1>"\n'
        "}"
    )
    return system_msg, user_msg


def validate_and_clamp_llm_json(raw_data: dict[str, Any], rubric: dict[str, Any]) -> dict[str, Any]:
    """Waarborgt wiskundige geldigheid: elk criterium blijft binnen 0..max_points en som <= 100."""
    expected = {c["name"]: int(c["max_points"]) for c in rubric["criteria"]}
    returned = {str(item.get("name", "")): item for item in raw_data.get("criteria", [])}

    clean_criteria = []
    total = 0
    for c in rubric["criteria"]:
        cname = c["name"]
        max_p = int(c["max_points"])
        item = returned.get(cname, {})
        try:
            score = int(round(float(item.get("score", 0))))
        except (TypeError, ValueError):
            score = 0
        score = max(0, min(max_p, score))
        total += score
        clean_criteria.append(
            {
                "name": cname,
                "score": score,
                "max_points": max_p,
                "rationale": str(item.get("rationale", "")).strip(),
            }
        )

    return {
        "criteria": clean_criteria,
        "total_score_pct": min(100, total),
        "strengths": [str(s) for s in raw_data.get("strengths", [])[:3]],
        "improvements": [str(s) for s in raw_data.get("improvements", [])[:3]],
        "cefr_estimate": str(raw_data.get("cefr_estimate", "")).strip() or "B1",
    }


class LocalLLMEvaluator:
    """Embedded GGUF evaluator via llama-cpp-python (geen internet of losse daemon nodig)."""

    def __init__(self, gguf_model_path: Path, n_ctx: int = 4096, n_threads: int = 4, n_gpu_layers: int = 0) -> None:
        from llama_cpp import Llama  # Lazy import zodat module ook zonder llama-cpp testbaar blijft

        self.model_name = gguf_model_path.name
        self.llm = Llama(
            model_path=str(gguf_model_path),
            n_ctx=n_ctx,
            n_threads=n_threads,
            n_gpu_layers=n_gpu_layers,
            verbose=False,
        )

    def evaluate(
        self,
        rubric: dict[str, Any],
        task_prompt: str,
        student_text: str,
        level_code: str,
        feedback_language: str = "nl",
    ) -> RubricEvaluationResult:
        sys_msg, usr_msg = build_rubric_prompt(rubric, task_prompt, student_text, level_code, feedback_language)
        t0 = time.perf_counter()
        resp = self.llm.create_chat_completion(
            messages=[
                {"role": "system", "content": sys_msg},
                {"role": "user", "content": usr_msg},
            ],
            temperature=0.1,
            max_tokens=700,
            response_format={"type": "json_object"},
        )
        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        raw_text = resp["choices"][0]["message"]["content"]
        parsed = validate_and_clamp_llm_json(json.loads(raw_text), rubric)
        return RubricEvaluationResult(
            rubric_id=rubric["id"],
            model_name=self.model_name,
            criteria_scores=parsed["criteria"],
            total_score_pct=parsed["total_score_pct"],
            strengths=parsed["strengths"],
            improvements=parsed["improvements"],
            cefr_estimate=parsed["cefr_estimate"],
            human_approved=False,
            latency_ms=elapsed_ms,
        )


def evaluate_via_local_ollama(
    model_tag: str,
    rubric: dict[str, Any],
    task_prompt: str,
    student_text: str,
    level_code: str,
    feedback_language: str = "nl",
    endpoint: str = "http://127.0.0.1:11434/api/chat",
) -> RubricEvaluationResult:
    """Alternatieve 100% offline backend via een lokaal draaiende Ollama-instantie."""
    sys_msg, usr_msg = build_rubric_prompt(rubric, task_prompt, student_text, level_code, feedback_language)
    body = json.dumps(
        {
            "model": model_tag,
            "format": "json",
            "stream": False,
            "options": {"temperature": 0.1},
            "messages": [
                {"role": "system", "content": sys_msg},
                {"role": "user", "content": usr_msg},
            ],
        }
    ).encode("utf-8")
    req = urllib.request.Request(endpoint, data=body, headers={"Content-Type": "application/json"})
    t0 = time.perf_counter()
    with urllib.request.urlopen(req, timeout=120) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    elapsed_ms = int((time.perf_counter() - t0) * 1000)
    parsed = validate_and_clamp_llm_json(json.loads(payload["message"]["content"]), rubric)
    return RubricEvaluationResult(
        rubric_id=rubric["id"],
        model_name=f"ollama:{model_tag}",
        criteria_scores=parsed["criteria"],
        total_score_pct=parsed["total_score_pct"],
        strengths=parsed["strengths"],
        improvements=parsed["improvements"],
        cefr_estimate=parsed["cefr_estimate"],
        human_approved=False,
        latency_ms=elapsed_ms,
    )
