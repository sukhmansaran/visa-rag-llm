"""
Study permit readiness check (2026-11-29): the student's own figures against the verified rules, item by item.

It replaces the "visa risk" score (app/api/v1/visa_risk.py, removed), whose thresholds had no source: a GPA under 6.5
cost 10 points on no stated scale, a fresh graduate's 0 years of work was "a major red flag", "financial readiness"
checked whether a tuition range was filled in and never compared money with IRCC's amounts, "SOP quality" never read
an SOP, and Low/Medium/High came from invented cut-offs.

Here every statement comes from app/data/ircc_rules.yaml (owner-verified, with its source page and date), through the
rule engine. There is no score and no risk label: no data supports one, and the parts IRCC weighs by judgement (the
study plan, ties to home) are named as such, not scored.

  check(profile) -> {"items": [...], "summary": {"met", "to_do", "to_check"}}
  each item: id, title, status, detail, source_url, last_verified
    met       the rule is satisfied with the student's figures (or doesn't apply to them)
    to_do     something the student must get or do
    to_check  a detail is missing, so the rule can't be applied yet
    info      true for everyone (not counted)
"""

from datetime import date
from typing import Any, Dict, List, Optional

from app.models.profile import Profile
from app.services.rule_engine import rule_engine

MET, TO_DO, TO_CHECK, INFO = "met", "to_do", "to_check", "info"

# How the exemptions in provincial_attestation_letter.exemptions read to a student (keys are the rules' own)
PAL_EXEMPTION_LABELS = {
    "k12_preschool_primary_secondary": "Preschool, primary or secondary school",
    "masters_doctoral_at_public_dli_from_2026_01_01": "Master's or doctoral degree at a public school",
    "in_canada_study_permit_extension_same_dli_and_level": "Extending my study permit in Canada, same school and level",
    "exchange_students_paying_no_tuition_to_dli": "Exchange student paying no tuition to the school",
    "global_affairs_canada_scholarship": "Global Affairs Canada scholarship",
    "federally_designated_military_college": "Federally designated military college",
    "francophone_minority_communities_student_pilot": "Francophone Minority Communities Student Pilot",
}


def _rules(section: str) -> Dict[str, Any]:
    return rule_engine.rules_data.get(section) or {}


def pal_exemptions() -> Dict[str, str]:
    """The exemptions the verified rules list, with their labels (only those set to true)."""
    listed = _rules("provincial_attestation_letter").get("exemptions") or {}
    return {key: PAL_EXEMPTION_LABELS.get(key, key.replace("_", " ")) for key, on in listed.items() if on}


def _item(item_id: str, title: str, status: str, detail: str, section: str, url_key: str = "source_url") -> Dict[str, Any]:
    rules = _rules(section)
    return {"id": item_id, "title": title, "status": status, "detail": detail,
            "source_url": rules.get(url_key) or rules.get("source_url"), "last_verified": rules.get("last_verified")}


def _money(amount: float) -> str:
    return f"CAD {amount:,.0f}"


def _day(value: Any) -> str:
    """A rule date as the page shows dates ("Sep 1, 2026"), not ISO; anything unparseable as it is."""
    try:
        day = value if isinstance(value, date) else date.fromisoformat(str(value))
    except ValueError:
        return str(value)
    return f"{day:%b} {day.day}, {day.year}"


# ---------------------------------------------------------------- the checks

def funds(profile: Profile) -> Dict[str, Any]:
    title = "Proof of funds"
    missing = [label for value, label in ((profile.first_year_tuition_cad, "your first-year tuition"),
                                          (profile.funds_available_cad, "the money you can show"))
               if value is None]
    in_quebec = (profile.study_province or "").upper() == "QC"
    result = rule_engine.calculate_proof_of_funds(
        family_members_count=profile.family_members or 1, tuition_cad=profile.first_year_tuition_cad or 0.0,
        transport_cad=profile.transport_cad or 0.0, in_quebec=in_quebec)
    item = _item("proof_of_funds", title, TO_CHECK, "", "proof_of_funds")
    item["source_url"] = result.source_url
    living = result.base_living_cad + result.additional_dependents_cad
    people = f"{result.family_count} {'person' if result.family_count == 1 else 'people'}"
    where = "Quebec's amounts" if in_quebec else f"the amounts in force from {_day(result.effective_from)}"
    if missing:
        item["detail"] = (f"Living costs alone for {people} are {_money(living)} ({where}). Add "
                          f"{' and '.join(missing)} to see whether you have enough: you need living costs plus "
                          "first-year tuition and travel.")
        return item
    needed = result.total_required_cad
    parts = f"living costs {_money(living)} for {people} ({where}) + tuition {_money(result.tuition_cad)}"
    if result.transport_cad:
        parts += f" + travel {_money(result.transport_cad)}"
    if profile.funds_available_cad >= needed:
        item.update(status=MET, detail=f"You can show {_money(profile.funds_available_cad)}; you need {_money(needed)}: "
                                       f"{parts}.")
    else:
        short = needed - profile.funds_available_cad
        item.update(status=TO_DO, detail=f"You need {_money(needed)} ({parts}) and can show "
                                         f"{_money(profile.funds_available_cad)}: {_money(short)} short.")
    if not result.schedule_verified:
        item["detail"] += " These amounts are not marked verified in the rules."
    return item


def acceptance_letter(profile: Profile) -> Optional[Dict[str, Any]]:
    """Only when the owner has added a letter_of_acceptance section to ircc_rules.yaml (the system never writes rules).
    Every statement comes from that section's fields."""
    rules = _rules("letter_of_acceptance")
    if not rules or not rules.get("required"):
        return None
    title = "Letter of acceptance"
    source = " from a designated learning institution (DLI)" if rules.get("must_be_from_dli") else ""
    exemption = (" Not needed if you are the family member of someone whose study or work permit was approved in "
                 "writing before you come to Canada." if rules.get("exempt_family_member_of_approved_permit_holder")
                 else "")
    item = _item("loa", title, TO_DO, f"Needed: a letter of acceptance{source}.{exemption}", "letter_of_acceptance")
    if profile.has_loa:
        item.update(status=MET, detail=f"You have your letter of acceptance{source}.")
    return item


def attestation_letter(profile: Profile) -> Dict[str, Any]:
    title = "Provincial attestation letter (PAL)"
    section = "provincial_attestation_letter"
    must_show = _rules(section).get("exempt_applicants_must_show_proof_of_exemption")
    if profile.pal_exemption:
        label = pal_exemptions().get(profile.pal_exemption, profile.pal_exemption)
        return _item("pal", title, MET, f"Not needed: {label}."
                     + (" You must show proof of the exemption when you apply." if must_show else ""), section)
    level = (profile.education_level or "").strip()
    if not level:
        return _item("pal", title, TO_CHECK, "Add the level of the program you are applying to.", section)
    graduate = any(word in level.lower() for word in ("master", "phd", "doctor"))
    if graduate and profile.school_type is None:
        return _item("pal", title, TO_CHECK, "For a master's or doctoral program it depends on the school: add whether "
                     "it is public or private.", section)
    result = rule_engine.evaluate_pal_requirement(level, public_dli=None if profile.school_type is None
                                                  else profile.school_type == "public")
    if not result.is_required:
        return _item("pal", title, MET, f"Not needed: {result.reason}", section)
    if profile.has_pal:
        return _item("pal", title, MET, f"Needed, and you have it. {result.reason}", section)
    return _item("pal", title, TO_DO, f"Needed: get it from the province or territory where you will study. "
                 f"{result.reason}", section)


def biometrics(profile: Profile) -> Dict[str, Any]:
    title = "Biometrics (fingerprints and photo)"
    rules = _rules("biometrics")
    young, old = rules.get("exempt_under_age"), rules.get("exempt_over_age")
    fee, family_max = rules.get("fee_individual_cad"), rules.get("fee_family_max_cad")
    fee_text = f" The fee is CAD {fee}" + (f" (CAD {family_max} at most for a family applying together)." if family_max
                                           else ".")
    if profile.birth_year is None:
        return _item("biometrics", title, TO_CHECK, f"Add your birth year. People aged {young} to {old} give "
                     f"biometrics.{fee_text}", "biometrics")
    year = date.today().year
    ages = {year - profile.birth_year - 1, year - profile.birth_year}   # before or after this year's birthday
    if all(age < young or age > old for age in ages):
        return _item("biometrics", title, MET, f"Not needed at your age (under {young} or over {old}).", "biometrics")
    if any(age < young or age > old for age in ages):
        return _item("biometrics", title, TO_CHECK, f"You are close to the age limit ({young} or {old}): it depends "
                     "on your age on the day you apply.", "biometrics")
    validity = rules.get("validity_years")
    detail = f"Needed at your age, unless you gave them in the last {validity} years."
    if rules.get("permit_cannot_outlast_biometrics"):
        detail += " A permit can't be valid for longer than your biometrics."
    return _item("biometrics", title, TO_DO, detail + fee_text, "biometrics")


def student_direct_stream() -> Dict[str, Any]:
    rules = _rules("student_direct_stream")
    return _item("sds", "Student Direct Stream", INFO,
                 rules.get("termination_notice") or "The Student Direct Stream has ended.", "student_direct_stream")


def officer_judgement() -> Dict[str, Any]:
    return {"id": "study_plan", "title": "Your study plan and ties to home", "status": INFO,
            "detail": "The officer judges these: whether the program fits your background and goals, and that you "
                      "will leave Canada when your stay ends. Pendu can't score them; your Statement of Purpose is "
                      "where you explain them.", "source_url": None, "last_verified": None}


def check(profile: Profile) -> Dict[str, Any]:
    items: List[Dict[str, Any]] = [item for item in (
        acceptance_letter(profile), funds(profile), attestation_letter(profile), biometrics(profile),
        student_direct_stream(), officer_judgement()) if item is not None]
    counted = [item["status"] for item in items if item["status"] != INFO]
    return {"items": items,
            "summary": {"met": counted.count(MET), "to_do": counted.count(TO_DO), "to_check": counted.count(TO_CHECK),
                        "checked": len(counted)},
            "rules_version": rule_engine.rules_data.get("version"),
            "pal_exemptions": pal_exemptions()}


def has_details(profile: Optional[Profile]) -> bool:
    return profile is not None and any(getattr(profile, f) is not None for f in (
        "family_members", "first_year_tuition_cad", "funds_available_cad", "study_province", "school_type",
        "birth_year", "pal_exemption", "has_pal", "has_loa"))
