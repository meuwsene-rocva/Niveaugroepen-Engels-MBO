#!/usr/bin/env python3
"""
Declaratieve Python IFTTT-engine (If-This-Then-That) voor Engels op Niveau (MBO).

Architectuur:
  Event (bijv. 'placement.completed')
    -> Evalueer actieve regels uit SQLite of JSON op prioriteit
    -> Check voorwaarden ('all' / 'any' met operatoren eq, neq, lt, lte, gt, gte, in)
    -> Voer geregistreerde Python-actiehandlers uit
    -> Log iedere geëvalueerde en gevuurde regel in SQLite (ifttt_event_log)
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

OPERATORS: dict[str, Callable[[Any, Any], bool]] = {
    "eq": lambda a, b: a == b,
    "neq": lambda a, b: a != b,
    "lt": lambda a, b: a is not None and a < b,
    "lte": lambda a, b: a is not None and a <= b,
    "gt": lambda a, b: a is not None and a > b,
    "gte": lambda a, b: a is not None and a >= b,
    "in": lambda a, b: a in b,
}


@dataclass
class IFTTTRule:
    id: str
    name: str
    trigger_event: str
    conditions: dict[str, Any]
    actions: list[dict[str, Any]]
    priority: int = 100
    enabled: bool = True
    description: str = ""


@dataclass
class ExecutionResult:
    rule_id: str
    rule_name: str
    actions_executed: list[dict[str, Any]] = field(default_factory=list)


class IFTTTEngine:
    """Lichtgewicht, 100% offline IFTTT-regelengine gekoppeld aan SQLite."""

    def __init__(self, rules: list[IFTTTRule], db_conn: sqlite3.Connection | None = None) -> None:
        self.rules = sorted(rules, key=lambda r: r.priority)
        self.db_conn = db_conn
        self._handlers: dict[str, Callable[[dict[str, Any], dict[str, Any]], Any]] = {}

    @classmethod
    def from_json_file(cls, path: Path, db_conn: sqlite3.Connection | None = None) -> "IFTTTEngine":
        raw = json.loads(path.read_text(encoding="utf-8"))
        rules = [
            IFTTTRule(
                id=r["id"],
                name=r["name"],
                description=r.get("description", ""),
                trigger_event=r["trigger_event"],
                priority=int(r.get("priority", 100)),
                enabled=bool(r.get("enabled", True)),
                conditions=r["conditions"],
                actions=r["actions"],
            )
            for r in raw["rules"]
        ]
        return cls(rules, db_conn=db_conn)

    @classmethod
    def from_sqlite(cls, db_conn: sqlite3.Connection) -> "IFTTTEngine":
        cur = db_conn.execute(
            "SELECT id, name, description, trigger_event, priority, enabled, conditions_json, actions_json "
            "FROM ifttt_rules WHERE enabled = 1 ORDER BY priority ASC"
        )
        rules = [
            IFTTTRule(
                id=row[0],
                name=row[1],
                description=row[2],
                trigger_event=row[3],
                priority=row[4],
                enabled=bool(row[5]),
                conditions=json.loads(row[6]),
                actions=json.loads(row[7]),
            )
            for row in cur.fetchall()
        ]
        return cls(rules, db_conn=db_conn)

    def register_action(self, action_type: str, handler: Callable[[dict[str, Any], dict[str, Any]], Any]) -> None:
        self._handlers[action_type] = handler

    def _eval_clause(self, clause: dict[str, Any], payload: dict[str, Any]) -> bool:
        field_name = clause["field"]
        op = clause["op"]
        expected = clause["value"]
        actual = payload.get(field_name)
        if op not in OPERATORS:
            raise ValueError(f"Onbekende IFTTT-operator: {op}")
        return OPERATORS[op](actual, expected)

    def matches(self, rule: IFTTTRule, payload: dict[str, Any]) -> bool:
        conds = rule.conditions
        if "all" in conds and not all(self._eval_clause(c, payload) for c in conds["all"]):
            return False
        if "any" in conds and not any(self._eval_clause(c, payload) for c in conds["any"]):
            return False
        return True

    def emit(self, event_name: str, payload: dict[str, Any], user_id: int | None = None) -> list[ExecutionResult]:
        """Vuurt een event af en voert alle matchende IFTTT-regels in prioriteitsvolgorde uit."""
        results: list[ExecutionResult] = []
        for rule in self.rules:
            if not rule.enabled or rule.trigger_event != event_name:
                continue
            matched = self.matches(rule, payload)
            executed: list[dict[str, Any]] = []
            if matched:
                for act in rule.actions:
                    atype = act["type"]
                    params = act.get("params", {})
                    handler = self._handlers.get(atype)
                    outcome = handler(payload, params) if handler else {"simulated": True, "params": params}
                    executed.append({"type": atype, "params": params, "outcome": outcome})
                results.append(ExecutionResult(rule_id=rule.id, rule_name=rule.name, actions_executed=executed))

            if self.db_conn is not None:
                self.db_conn.execute(
                    "INSERT INTO ifttt_event_log (event_name, user_id, rule_id, matched, payload_json, actions_executed) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (
                        event_name,
                        user_id,
                        rule.id,
                        1 if matched else 0,
                        json.dumps(payload, ensure_ascii=False),
                        json.dumps(executed, ensure_ascii=False),
                    ),
                )
        if self.db_conn is not None:
            self.db_conn.commit()
        return results


def calculate_placement_payload(
    track_id: str, reading: float, listening: float, writing: float, speaking: float
) -> dict[str, Any]:
    """Hulpfunctie: rekent de 4 vaardigheidsscores om naar een gestandaardiseerde IFTTT-eventpayload."""
    scores = {"reading": reading, "listening": listening, "writing": writing, "speaking": speaking}
    avg = round(sum(scores.values()) / 4.0, 2)
    spread = round(max(scores.values()) - min(scores.values()), 2)
    weakest = min(scores, key=lambda k: scores[k])
    return {
        "track_id": track_id,
        **scores,
        "average_pct": avg,
        "skill_spread_pct": spread,
        "weakest_skill": weakest,
    }


if __name__ == "__main__":
    # Korte zelftest op starter/ifttt_rules.json
    rules_path = Path(__file__).parent / "ifttt_rules.json"
    engine = IFTTTEngine.from_json_file(rules_path)
    p1 = calculate_placement_payload("regulier_b1", 85, 80, 35, 45)
    fired = engine.emit("placement.completed", p1)
    print("Testpayload (scheef profiel, gem. 61.25%):", p1)
    for res in fired:
        print(f"  -> Regel gevuurd: {res.rule_id} ({res.rule_name})")
    assert [r.rule_id for r in fired] == ["R02_PLACEMENT_REGULIER_KEEP_B1", "R07_PLACEMENT_SKEWED_PROFILE_ALERT"]
    print("IFTTT-engine zelftest GESLAAGD.")
