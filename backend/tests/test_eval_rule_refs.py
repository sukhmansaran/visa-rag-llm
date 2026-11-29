"""
Expected values from ircc_rules.yaml (scripts/eval_rag.py, 2026-11-29): a case pattern names a rule with
{{rule:KEY}} instead of copying its value, so when the owner updates a rule, the cases that check it follow. No model.
"""

import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import eval_gate  # noqa: E402
import eval_rag  # noqa: E402

HOURS = "off_campus_work.academic_session_max_hours_per_week"
RULES = {"off_campus_work": {"academic_session_max_hours_per_week": 24},
         "proof_of_funds": {"schedules": [{"rates_by_family_size": {1: 23448}}, {"rates_by_family_size": {1: 22895}}]},
         "pgwp": {"masters_months": 36, "label": "Up to 3 years"}}


def case(*patterns, must_not=(), keys=(HOURS,)):
    return {"id": "c", "rules_keys": list(keys), "must_include": [list(patterns)], "must_not": list(must_not)}


def matches(pattern, text):
    return bool(re.search(pattern, text, eval_rag.FLAGS))


def test_a_rule_reference_becomes_the_rules_current_value():
    [[pattern]] = eval_rag.expand_rule_refs(case(r"\b{{rule:%s}}\b" % HOURS), RULES)["must_include"]
    assert matches(pattern, "You can work up to 24 hours a week") and not matches(pattern, "up to 240 hours")


def test_when_the_owner_changes_the_rule_the_case_follows():
    changed = {**RULES, "off_campus_work": {"academic_session_max_hours_per_week": 20}}
    [[pattern]] = eval_rag.expand_rule_refs(case(r"\b{{rule:%s}}\b" % HOURS), changed)["must_include"]
    assert matches(pattern, "up to 20 hours a week") and not matches(pattern, "up to 24 hours a week")


def test_amounts_match_with_or_without_the_thousands_separator_and_list_indexes_work():
    key = "proof_of_funds.schedules[1].rates_by_family_size.1"
    [[pattern]] = eval_rag.expand_rule_refs(case("{{rule:%s}}" % key, keys=["proof_of_funds.schedules"]),
                                            RULES)["must_include"]
    assert matches(pattern, "CAD $22,895") and matches(pattern, "22895 dollars") and not matches(pattern, "23,448")


def test_months_become_years_also_in_words():
    c = case("{{rule:pgwp.masters_months|years}}[- ]years?", keys=["pgwp"])
    [[pattern]] = eval_rag.expand_rule_refs(c, RULES)["must_include"]
    assert all(matches(pattern, t) for t in ("a 3-year permit", "three years", "3 years"))
    assert not matches(pattern, "2 years")


def test_the_written_patterns_are_kept_and_must_not_is_expanded_too():
    c = case("x", must_not=[r"\b{{rule:%s}}\b hours is wrong" % HOURS])
    expanded = eval_rag.expand_rule_refs(c, RULES)
    assert expanded["must_not"] == [r"\b(?:24)\b hours is wrong"]
    assert expanded["must_not_template"] == c["must_not"] and expanded["must_include"] == [["x"]]


def test_a_case_without_references_is_unchanged():
    c = case(r"\b24\b")
    assert eval_rag.expand_rule_refs(c, RULES) is c


@pytest.mark.parametrize("pattern,keys,error", [
    ("{{rule:off_campus_work.missing}}", ["off_campus_work"], "no rule"),
    ("{{rule:%s}}" % HOURS, ["proof_of_funds"], "not covered by its rules_keys"),   # the gate would miss the change
    ("{{rule:pgwp.label}}", ["pgwp"], "not a number"),
    ("{{rule:%s|weeks}}" % HOURS, [HOURS], "unknown filter"),
])
def test_a_reference_that_cannot_be_checked_fails_when_the_cases_load(pattern, keys, error):
    with pytest.raises(ValueError, match=error):
        eval_rag.expand_rule_refs(case(pattern, keys=keys), RULES)


def test_every_case_in_the_eval_set_loads_against_the_real_rules():
    cases = eval_rag.load_cases()
    templated = [c for c in cases if "must_include_template" in c]
    assert len(templated) >= 12
    assert all("{{rule:" not in p for c in cases for g in c["must_include"] for p in g)


def test_the_gate_reads_rule_values_with_the_same_paths():
    key = "proof_of_funds.schedules[0].rates_by_family_size.1"
    assert eval_gate.rule_values([key])[key] == eval_rag.resolve_rule(eval_rag_rules(), key)


def eval_rag_rules():
    from app.services.rule_engine import load_ircc_rules
    return load_ircc_rules()
