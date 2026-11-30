"""
Study permit readiness check (app/services/readiness.py): each requirement from the verified rules applied to the
student's own figures; no score. Expected figures are read from ircc_rules.yaml, so a rule update can't break them.
"""

from datetime import date

import pytest
from pydantic import ValidationError

from app.api.v1.profile_schemas import ProfileUpdateRequest
from app.models.profile import Profile
from app.services import readiness
from app.services.rule_engine import rule_engine

RULES = rule_engine.rules_data
SINGLE = int(rule_engine.get_pof_schedule()["rates_by_family_size"][1])
QUEBEC_3 = int(RULES["proof_of_funds"]["quebec_guidelines"]["rates_by_family_size"][3])
YOUNG, OLD = RULES["biometrics"]["exempt_under_age"], RULES["biometrics"]["exempt_over_age"]


def profile(**fields) -> Profile:
    return Profile(user_id=1, **fields)


def item(result, item_id):
    return next(i for i in result["items"] if i["id"] == item_id)


# ---------------------------------------------------------------- proof of funds

def test_enough_money_is_met_with_the_sum_shown():
    p = profile(family_members=1, first_year_tuition_cad=30000, funds_available_cad=SINGLE + 30000)
    funds = item(readiness.check(p), "proof_of_funds")
    assert funds["status"] == readiness.MET
    assert f"CAD {SINGLE + 30000:,}" in funds["detail"] and funds["source_url"].startswith("https://www.canada.ca/")


def test_too_little_money_says_how_much_is_missing():
    p = profile(family_members=1, first_year_tuition_cad=30000, funds_available_cad=SINGLE + 30000 - 1)
    funds = item(readiness.check(p), "proof_of_funds")
    assert funds["status"] == readiness.TO_DO and "CAD 1 short" in funds["detail"]


def test_quebec_uses_quebecs_own_amounts_and_travel_is_added():
    p = profile(family_members=3, first_year_tuition_cad=20000, transport_cad=2000, funds_available_cad=0,
                study_province="QC")
    funds = item(readiness.check(p), "proof_of_funds")
    assert f"CAD {QUEBEC_3:,} for 3 people (Quebec's amounts)" in funds["detail"]
    assert f"CAD {QUEBEC_3 + 22000:,}" in funds["detail"]
    assert funds["source_url"] == RULES["proof_of_funds"]["quebec_guidelines"]["source_url"]


def test_without_tuition_or_funds_the_check_asks_for_them():
    funds = item(readiness.check(profile(family_members=1)), "proof_of_funds")
    assert funds["status"] == readiness.TO_CHECK
    assert "first-year tuition" in funds["detail"] and "money you can show" in funds["detail"]


def test_the_schedules_date_reads_like_the_pages_other_dates():
    start = date.fromisoformat(str(rule_engine.calculate_proof_of_funds(family_members_count=1).effective_from))
    funds = item(readiness.check(profile(family_members=1)), "proof_of_funds")
    assert f"in force from {start:%b} {start.day}, {start.year}" in funds["detail"]
    assert start.isoformat() not in funds["detail"]


# ---------------------------------------------------------------- provincial attestation letter

def test_a_masters_at_a_public_school_needs_no_letter_but_proof_of_the_exemption():
    pal = item(readiness.check(profile(education_level="Masters", school_type="public")), "pal")
    assert pal["status"] == readiness.MET and "proof of the exemption" in pal["detail"]


def test_a_masters_at_a_private_school_needs_one():
    pal = item(readiness.check(profile(education_level="Masters", school_type="private")), "pal")
    assert pal["status"] == readiness.TO_DO


def test_a_masters_without_the_school_type_is_asked_for_it():
    pal = item(readiness.check(profile(education_level="PhD")), "pal")
    assert pal["status"] == readiness.TO_CHECK and "public or private" in pal["detail"]


def test_a_bachelors_needs_one_until_the_student_has_it():
    assert item(readiness.check(profile(education_level="Bachelors")), "pal")["status"] == readiness.TO_DO
    assert item(readiness.check(profile(education_level="Bachelors", has_pal=True)), "pal")["status"] == readiness.MET


def test_a_listed_exemption_is_met_and_only_listed_ones_are_accepted():
    exemption = next(iter(readiness.pal_exemptions()))
    pal = item(readiness.check(profile(education_level="Bachelors", pal_exemption=exemption)), "pal")
    assert pal["status"] == readiness.MET
    assert ProfileUpdateRequest(pal_exemption=exemption).pal_exemption == exemption
    with pytest.raises(ValidationError):
        ProfileUpdateRequest(pal_exemption="my_cousin_said_so")


# ---------------------------------------------------------------- biometrics

def test_biometrics_by_age_from_the_rules():
    year = date.today().year
    assert item(readiness.check(profile(birth_year=year - 30)), "biometrics")["status"] == readiness.TO_DO
    assert item(readiness.check(profile(birth_year=year - YOUNG + 3)), "biometrics")["status"] == readiness.MET
    assert item(readiness.check(profile(birth_year=year - OLD - 3)), "biometrics")["status"] == readiness.MET
    near = item(readiness.check(profile(birth_year=year - YOUNG)), "biometrics")   # 13 or 14 depending on the day
    assert near["status"] == readiness.TO_CHECK
    assert item(readiness.check(profile()), "biometrics")["status"] == readiness.TO_CHECK


# ---------------------------------------------------------------- the whole check

def test_no_score_and_judgement_is_named_not_scored():
    result = readiness.check(profile())
    assert set(result["summary"]) == {"met", "to_do", "to_check", "checked"}
    assert not any(key in str(result).lower() for key in ("overall_risk", "low risk", "high risk", "/ 100"))
    judgement = item(result, "study_plan")
    assert judgement["status"] == readiness.INFO and "can't score" in judgement["detail"]
    assert item(result, "sds")["detail"] == RULES["student_direct_stream"]["termination_notice"]


def test_every_counted_item_names_its_official_source():
    for entry in readiness.check(profile(education_level="Bachelors", birth_year=2000))["items"]:
        if entry["status"] != readiness.INFO or entry["id"] == "sds":
            assert entry["source_url"].startswith("https://")


@pytest.mark.parametrize("field,value", [("study_province", "XX"), ("school_type", "charter"),
                                         ("family_members", 0), ("funds_available_cad", -5), ("birth_year", 1800)])
def test_impossible_details_are_refused(field, value):
    with pytest.raises(ValidationError):
        ProfileUpdateRequest(**{field: value})


def test_a_province_is_stored_as_its_code():
    assert ProfileUpdateRequest(study_province=" on ").study_province == "ON"


# ---------------------------------------------------------------- the API (database)

@pytest.fixture
async def auth_headers(client):
    signup = await client.post("/api/v1/auth/signup", json={
        "email": "readiness@example.com", "password": "SecurePass123!", "full_name": "Ready Student"})
    assert signup.status_code == 201, signup.text
    return {"Authorization": f"Bearer {signup.json()['access_token']}"}


@pytest.mark.asyncio
async def test_the_api_saves_the_details_and_checks_them(client, auth_headers):
    saved = await client.put("/api/v1/profile", headers=auth_headers, json={
        "education_level": "Masters", "school_type": "public", "family_members": 1, "first_year_tuition_cad": 25000,
        "funds_available_cad": 10000, "study_province": "BC", "birth_year": 2001})
    assert saved.status_code == 200 and saved.json()["study_province"] == "BC"

    result = (await client.get("/api/v1/readiness", headers=auth_headers)).json()
    assert result["has_details"] is True
    assert item(result, "proof_of_funds")["status"] == readiness.TO_DO
    assert item(result, "pal")["status"] == readiness.MET
    assert result["summary"]["checked"] == len([i for i in result["items"] if i["status"] != readiness.INFO])


@pytest.mark.asyncio
async def test_the_old_risk_score_is_gone(client, auth_headers):
    assert (await client.get("/api/v1/visa-risk/1", headers=auth_headers)).status_code == 404


# ---------------------------------------------------------------- letter of acceptance (only once the owner adds the rule)

LOA_RULE = {"rule_id": "IRCC-LOA", "source_url": "https://www.canada.ca/en/immigration-refugees-citizenship/services/"
            "study-canada/study-permit/get-documents.html", "last_verified": "2026-11-29", "required": True,
            "must_be_from_dli": True, "exempt_family_member_of_approved_permit_holder": True}


@pytest.fixture
def with_loa_rule(monkeypatch):
    monkeypatch.setitem(rule_engine.rules_data, "letter_of_acceptance", LOA_RULE)


def test_without_the_owners_rule_there_is_no_letter_of_acceptance_item(monkeypatch):
    monkeypatch.delitem(rule_engine.rules_data, "letter_of_acceptance", raising=False)
    assert "loa" not in [i["id"] for i in readiness.check(profile())["items"]]


def test_with_the_rule_the_letter_is_to_do_until_the_student_has_it(with_loa_rule):
    loa = item(readiness.check(profile()), "loa")
    assert loa["status"] == readiness.TO_DO and loa["source_url"] == LOA_RULE["source_url"]
    assert "designated learning institution" in loa["detail"] and "family member" in loa["detail"]
    assert item(readiness.check(profile(has_loa=True)), "loa")["status"] == readiness.MET
    assert readiness.check(profile())["summary"]["checked"] == 4


def test_the_text_follows_the_rules_fields(with_loa_rule, monkeypatch):
    monkeypatch.setitem(rule_engine.rules_data, "letter_of_acceptance",
                        {**LOA_RULE, "must_be_from_dli": False, "exempt_family_member_of_approved_permit_holder": False})
    detail = item(readiness.check(profile()), "loa")["detail"]
    assert "DLI" not in detail and "family member" not in detail
