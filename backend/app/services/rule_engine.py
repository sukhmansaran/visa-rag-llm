"""
Rule Engine service for authoritative IRCC regulatory knowledge.
Provides verified factual context, deterministic calculations, and statutory benchmarks
for prompt grounding in the RAG pipeline.
"""

from typing import Optional, Dict, Any, List
from datetime import date
from dataclasses import dataclass
from pathlib import Path
import os
import re
import yaml
import hashlib

# Path to authoritative regulatory data file
RULES_DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "ircc_rules.yaml"


def load_ircc_rules() -> Dict[str, Any]:
    """Load authoritative IRCC rules from versioned YAML file."""
    if RULES_DATA_PATH.exists():
        try:
            with open(RULES_DATA_PATH, "r", encoding="utf-8") as f:
                return yaml.safe_load(f) or {}
        except Exception:
            return {}
    return {}


def get_rules_content_hash() -> str:
    """Return SHA256 fingerprint of ircc_rules.yaml for deterministic cache invalidation (B16)."""
    if RULES_DATA_PATH.exists():
        try:
            content = RULES_DATA_PATH.read_bytes()
            return hashlib.sha256(content).hexdigest()[:12]
        except Exception:
            pass
    return "v2026.1"


# ==============================================================================
# IRCC Statutory Data Structures
# ==============================================================================

@dataclass
class ProofOfFundsResult:
    """Deterministic IRCC proof of funds calculation result."""
    family_count: int
    base_living_cad: int
    additional_dependents_cad: int
    tuition_cad: float
    transport_cad: float
    total_required_cad: float
    breakdown: str
    authority_statute: str
    effective_from: str = ""
    last_verified: str = ""
    source_url: str = ""
    schedule_verified: bool = True


@dataclass
class CLBConversionResult:
    """Deterministic language test to Canadian Language Benchmark (CLB) conversion."""
    test_type: str
    scores: Dict[str, float]
    individual_clb: Dict[str, int]
    overall_clb: int  # Minimum CLB band across all 4 abilities
    express_entry_fsw_eligible: bool  # True if all 4 abilities >= CLB 7
    sds_eligible: bool  # True if eligible for Student Direct Stream
    summary: str


@dataclass
class PALEvaluationResult:
    """Deterministic Provincial Attestation Letter (PAL) requirement assessment."""
    is_required: bool
    study_level: str
    reason: str
    exemption_category: Optional[str]
    summary: str


# ==============================================================================
# Rule Engine Implementation
# ==============================================================================

class RuleEngine:
    """
    Authoritative regulatory knowledge and deterministic calculation engine 
    for Canadian immigration law and IRCC statutory criteria.
    """

    def __init__(self):
        self.rules_data = load_ircc_rules()

    # Proof-of-funds amounts live ONLY in app/data/ircc_rules.yaml (dated schedules verified against
    # canada.ca). Hardcoding them here previously let the code drift from the data file.
    LEGACY_SCHEDULE_YEAR_DATES = {"2024": date(2024, 6, 1), "2025": date(2025, 6, 1), "2026": date(2026, 9, 1)}

    def _pof_section(self) -> Dict[str, Any]:
        section = self.rules_data.get("proof_of_funds") or {}
        if not section.get("schedules"):
            raise RuntimeError("ircc_rules.yaml is missing proof_of_funds.schedules")
        return section

    def get_pof_schedule(self, application_date: Optional[date] = None) -> Dict[str, Any]:
        """Return the proof-of-funds schedule in force on `application_date` (default: today)."""
        on = application_date or date.today()
        schedules = self._pof_section()["schedules"]
        for schedule in schedules:
            start = date.fromisoformat(str(schedule["effective_from"]))
            end = schedule.get("effective_to")
            if start <= on and (end is None or on <= date.fromisoformat(str(end))):
                return schedule
        return schedules[-1]  # earlier than any known schedule: oldest available

    def current_single_applicant_funds(self) -> int:
        return int(self.get_pof_schedule()["rates_by_family_size"][1])

    # IELTS General to CLB conversion thresholds (minimum score required for level)
    IELTS_GENERAL_CLB_MAP = {
        "listening": [(8.5, 10), (8.0, 9), (7.5, 8), (6.0, 7), (5.5, 6), (5.0, 5), (4.5, 4)],
        "reading":   [(8.0, 10), (7.0, 9), (6.5, 8), (6.0, 7), (5.0, 6), (4.0, 5), (3.5, 4)],
        "writing":   [(7.5, 10), (7.0, 9), (6.5, 8), (6.0, 7), (5.5, 6), (5.0, 5), (4.0, 4)],
        "speaking":  [(7.5, 10), (7.0, 9), (6.5, 8), (6.0, 7), (5.5, 6), (5.0, 5), (4.0, 4)],
    }

    # PTE Core to CLB conversion thresholds (minimum score required for level)
    PTE_CORE_CLB_MAP = {
        "listening": [(89, 10), (82, 9), (71, 8), (60, 7), (50, 6), (39, 5), (28, 4)],
        "reading":   [(88, 10), (78, 9), (69, 8), (60, 7), (51, 6), (42, 5), (33, 4)],
        "writing":   [(90, 10), (88, 9), (79, 8), (69, 7), (60, 6), (51, 5), (41, 4)],
        "speaking":  [(89, 10), (84, 9), (76, 8), (68, 7), (59, 6), (51, 5), (42, 4)],
    }

    def calculate_proof_of_funds(
        self,
        family_members_count: int = 1,
        tuition_cad: float = 0.0,
        transport_cad: float = 0.0,
        in_quebec: bool = False,
        schedule_year: Optional[str] = None,
        application_date: Optional[date] = None,
    ) -> ProofOfFundsResult:
        """
        Deterministically calculate mandatory IRCC Proof of Funds for study permit applicants.
        
        Args:
            family_members_count: Total individuals (applicant + accompanying family members)
            tuition_cad: First year tuition fee in CAD
            transport_cad: Estimated round-trip travel funds in CAD
            in_quebec: True if studying in Quebec
            schedule_year: Deprecated; use application_date. Kept for backward compatibility.
            application_date: Date the application is submitted (default: today). Selects the schedule.
        """
        if application_date is None and schedule_year:
            application_date = self.LEGACY_SCHEDULE_YEAR_DATES.get(str(schedule_year))
        section = self._pof_section()
        count = max(1, family_members_count)

        if in_quebec:
            # Quebec publishes a table by family size (not a flat amount per extra person), quebec.ca 2026-01-01
            quebec = section.get("quebec_guidelines", {})
            table = {int(k): int(v) for k, v in quebec["rates_by_family_size"].items()}
            largest = max(table)
            beyond = int(quebec["additional_person_beyond_6_cad"])
            living_total = table.get(count) or table[largest] + (count - largest) * beyond
            base_living = table[1]
            add_living = living_total - base_living
            statute = "Ministère de l'Immigration, de la Francisation et de l'Intégration (MIFI) Quebec Guidelines"
            effective_from = str(quebec.get("effective_from", ""))
            source_url = quebec["source_url"]
            schedule_verified = bool(quebec.get("verified", False))
        else:
            schedule = self.get_pof_schedule(application_date)
            table = {int(k): int(v) for k, v in schedule["rates_by_family_size"].items()}
            add_rate = int(schedule["additional_family_member_cad"])
            effective_from = str(schedule["effective_from"])
            statute = f"IRCC Study Permit Financial Support Guidelines (75% LICO; schedule effective {effective_from})"
            schedule_verified = bool(schedule.get("verified", False))

            if count in table:
                living_total = table[count]
            else:
                living_total = table[7] + ((count - 7) * add_rate)

            base_living = table[1]
            add_living = living_total - base_living
            source_url = section["source_url"]

        total_required = float(living_total) + float(tuition_cad) + float(transport_cad)

        breakdown_parts = [
            f"1. Cost of Living (Family size {count}): CAD ${living_total:,.2f}"
            + (f" (Primary applicant: CAD ${base_living:,.2f} + Dependents: CAD ${add_living:,.2f})" if count > 1 else "")
        ]
        if tuition_cad > 0:
            breakdown_parts.append(f"2. First-Year Tuition: CAD ${tuition_cad:,.2f}")
        if transport_cad > 0:
            breakdown_parts.append(f"3. Round-Trip Transportation: CAD ${transport_cad:,.2f}")
        
        breakdown_parts.append(f"TOTAL REQUIRED ACCESSIBLE FUNDS: CAD ${total_required:,.2f}")
        breakdown = "\n".join(breakdown_parts)

        return ProofOfFundsResult(
            family_count=count,
            base_living_cad=base_living,
            additional_dependents_cad=add_living,
            tuition_cad=tuition_cad,
            transport_cad=transport_cad,
            total_required_cad=total_required,
            breakdown=breakdown,
            authority_statute=statute,
            effective_from=effective_from,
            last_verified=str(section.get("last_verified", "")),
            source_url=source_url,
            schedule_verified=schedule_verified,
        )

    def convert_to_clb(
        self,
        test_type: str,
        scores: Dict[str, float],
    ) -> CLBConversionResult:
        """
        Deterministically convert language scores (IELTS General, CELPIP General, PTE Core)
        into official Canadian Language Benchmark (CLB) levels.
        """
        test_norm = test_type.lower().replace("-", " ").strip()
        abilities = ["listening", "reading", "writing", "speaking"]
        clb_levels: Dict[str, int] = {}

        # 1. CELPIP General (1:1 direct score to CLB mapping for 4–12)
        if "celpip" in test_norm:
            for ab in abilities:
                score = float(scores.get(ab, 0))
                # CELPIP scores 1-3 are below CLB 4; scores >= 10 are CLB 10+
                clb_levels[ab] = int(min(10, max(0, score)))

        # 2. IELTS General
        elif "ielts" in test_norm:
            for ab in abilities:
                score = float(scores.get(ab, 0))
                mapped_clb = 0
                for min_score, clb in self.IELTS_GENERAL_CLB_MAP[ab]:
                    if score >= min_score:
                        mapped_clb = clb
                        break
                clb_levels[ab] = mapped_clb

        # 3. PTE Core
        elif "pte" in test_norm:
            for ab in abilities:
                score = float(scores.get(ab, 0))
                mapped_clb = 0
                for min_score, clb in self.PTE_CORE_CLB_MAP[ab]:
                    if score >= min_score:
                        mapped_clb = clb
                        break
                clb_levels[ab] = mapped_clb
        else:
            # Fallback default: map raw score directly if provided as CLB
            for ab in abilities:
                clb_levels[ab] = int(scores.get(ab, 0))

        overall_clb = min(clb_levels.values()) if clb_levels else 0
        fsw_eligible = all(clb >= 7 for clb in clb_levels.values()) if clb_levels else False
        sds_eligible = all(scores.get(ab, 0) >= 6.0 for ab in abilities) if "ielts" in test_norm else overall_clb >= 7

        summary = (
            f"{test_type.upper()} CLB Breakdown:\n"
            f"- Listening: CLB {clb_levels.get('listening', 0)} (Score: {scores.get('listening', 0)})\n"
            f"- Reading: CLB {clb_levels.get('reading', 0)} (Score: {scores.get('reading', 0)})\n"
            f"- Writing: CLB {clb_levels.get('writing', 0)} (Score: {scores.get('writing', 0)})\n"
            f"- Speaking: CLB {clb_levels.get('speaking', 0)} (Score: {scores.get('speaking', 0)})\n"
            f"- Effective Lowest Benchmark: CLB {overall_clb}\n"
            f"- Express Entry (FSW Minimum CLB 7 in all bands): {'ELIGIBLE' if fsw_eligible else 'INELIGIBLE (requires minimum CLB 7 in every band)'}"
        )

        return CLBConversionResult(
            test_type=test_type,
            scores=scores,
            individual_clb=clb_levels,
            overall_clb=overall_clb,
            express_entry_fsw_eligible=fsw_eligible,
            sds_eligible=sds_eligible,
            summary=summary,
        )

    def evaluate_pal_requirement(
        self,
        study_level: str,
        is_extension: bool = False,
        is_minor: bool = False,
        in_canada: bool = False,
        public_dli: Optional[bool] = None,
        application_date: Optional[date] = None,
    ) -> PALEvaluationResult:
        """
        Deterministically evaluate if an applicant requires a Provincial Attestation Letter (PAL)
        under IRCC international student national cap regulations.
        """
        level_clean = study_level.lower().strip()

        # Rule 1: Minor children applying for primary or secondary school (grades K-12)
        if is_minor or any(w in level_clean for w in ["primary", "secondary", "high school", "elementary", "k-12"]):
            return PALEvaluationResult(
                is_required=False,
                study_level=study_level,
                reason="Primary and secondary school students (Kindergarten to Grade 12) are exempt from the national cap and do not require a PAL.",
                exemption_category="K-12 Minor Student Exemption",
                summary="PAL EXEMPT: K-12 primary and secondary school applicants do not require a Provincial Attestation Letter.",
            )

        # Rule 2: In-Canada study permit extensions / renewals
        if is_extension:
            return PALEvaluationResult(
                is_required=False,
                study_level=study_level,
                reason="Current study permit holders applying for an extension from within Canada are exempt from the PAL requirement.",
                exemption_category="Study Permit Extension Exemption",
                summary="PAL EXEMPT: In-Canada study permit extensions do not require a Provincial Attestation Letter.",
            )

        # Rule 3: Short-term or visiting students (< 6 months)
        if any(w in level_clean for w in ["short term", "exchange", "< 6 months", "visiting"]):
            return PALEvaluationResult(
                is_required=False,
                study_level=study_level,
                reason="Short-term exchange or training programs under 6 months do not require a PAL or standard study permit.",
                exemption_category="Short-Term Exchange Exemption",
                summary="PAL EXEMPT: Short-term programs under 6 months do not require a PAL.",
            )

        # Rule 4: Master's and doctoral degree programs. From 2026-01-01, programs at a PUBLIC DLI are exempt;
        # private DLIs still require a PAL (canada.ca PAL page, verified 2026-10-12).
        if any(w in level_clean for w in ["master", "phd", "doctorate", "doctoral"]):
            pal_rules = self.rules_data.get("provincial_attestation_letter", {})
            exempt_from = date.fromisoformat(str(pal_rules.get("masters_doctoral_public_dli_exempt_from", "2026-01-01")))
            on = application_date or date.today()
            if on < exempt_from or public_dli is False:
                why = (
                    f"applications submitted before {exempt_from.isoformat()}"
                    if on < exempt_from else "master's/doctoral programs at a private DLI"
                )
                return PALEvaluationResult(
                    is_required=True,
                    study_level=study_level,
                    reason=f"A Provincial Attestation Letter (PAL) is required for {why}.",
                    exemption_category=None,
                    summary=f"PAL MANDATORY: required for {why}.",
                )
            exemption = "Master's/Doctoral at Public DLI Exemption (from 2026-01-01)"
            if public_dli:
                return PALEvaluationResult(
                    is_required=False,
                    study_level=study_level,
                    reason=(
                        "From January 1, 2026, degree-granting master's and doctoral programs at a public DLI are exempt "
                        "from the PAL/TAL requirement. You must show proof of the exemption when you apply."
                    ),
                    exemption_category=exemption,
                    summary="PAL EXEMPT: master's/doctoral program at a public DLI (from January 1, 2026). Proof of exemption required.",
                )
            return PALEvaluationResult(
                is_required=False,
                study_level=study_level,
                reason=(
                    "From January 1, 2026, degree-granting master's and doctoral programs at a PUBLIC DLI are exempt from the "
                    "PAL/TAL requirement (proof of exemption required). Programs at a PRIVATE DLI still require a PAL."
                ),
                exemption_category=exemption,
                summary="PAL EXEMPT if your master's/doctoral program is at a public DLI (from January 1, 2026); a private DLI still requires a PAL.",
            )

        # Rule 5: Standard Post-Secondary Undergraduate (Bachelor's, Diploma, Certificate)
        return PALEvaluationResult(
            is_required=True,
            study_level=study_level,
            reason=(
                "Mandatory requirement under the IRCC national intake cap. Most post-secondary study permit applicants "
                "(bachelor's degrees, diplomas, and college certificates) MUST submit an official Provincial Attestation Letter (PAL) "
                "or Territorial Attestation Letter (TAL) with their application. Applications submitted without a PAL are returned as incomplete."
            ),
            exemption_category=None,
            summary="PAL MANDATORY: Post-secondary undergraduate, diploma, and certificate students must obtain a Provincial Attestation Letter (PAL).",
        )

    # ==========================================================================
    # Query Inspection & Parameter Extraction
    # ==========================================================================

    _NUMBER_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
                     "eight": 8, "nine": 9, "ten": 10}
    _NUM = r"(\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten)"

    @classmethod
    def _to_int(cls, token: str) -> int:
        return int(token) if token.isdigit() else cls._NUMBER_WORDS[token]

    @classmethod
    def extract_family_size(cls, q_lower: str) -> int:
        """
        Total people covered by the funds requirement (applicant included).

        1. An explicit total wins: "3 people", "family of four", "4 members in total".
        2. Otherwise: applicant + spouse/partner (if mentioned) + children (a number like
           "2 kids", or 1 per singular mention such as "child", "son", "baby").
        Bare numbers ("for 2 years", "$20,000") are never read as a family size.
        """
        explicit = re.search(rf"\b(?:family of|household of)\s+{cls._NUM}\b", q_lower) or \
            re.search(rf"\b{cls._NUM}\s+(?:people|persons|members|individuals|family members)\b", q_lower)
        if explicit:
            return max(1, min(cls._to_int(explicit.group(1)), 20))

        count = 1
        if re.search(r"\b(spouse|partner|wife|husband|common[- ]law)\b", q_lower):
            count += 1
        kids = re.search(rf"\b{cls._NUM}\s+(?:kids?|children|child|dependents?|dependants?|sons?|daughters?)\b", q_lower)
        if kids:
            count += cls._to_int(kids.group(1))
        else:
            count += len(re.findall(r"\b(child|kid|son|daughter|baby|dependent|dependant)\b", q_lower))
        return min(count, 20)

    def extract_query_financial_params(self, query: str) -> Optional[ProofOfFundsResult]:
        """Detect and calculate financial proof of funds if query mentions family/dependents."""
        q_lower = query.lower()
        if not any(w in q_lower for w in ["fund", "cost", "financial", "living", "money", "cad", "dollar", "expense", "bank"]):
            return None

        family_count = self.extract_family_size(q_lower)

        # Detect tuition mentions (e.g., "tuition is 15000", "$20,000 tuition")
        tuition_cad = 0.0
        match_tuition = re.search(r'(?:tuition|fee|fees)(?:\s+is|\s+of|\s*:)?\s*(?:cad|\$)?\s*([0-9]{1,3}(?:,[0-9]{3})*|[0-9]+)', q_lower)
        if match_tuition:
            try:
                tuition_cad = float(match_tuition.group(1).replace(",", ""))
            except ValueError:
                tuition_cad = 0.0

        return self.calculate_proof_of_funds(family_members_count=family_count, tuition_cad=tuition_cad,
                                             in_quebec=self.mentions_quebec(q_lower))

    @staticmethod
    def mentions_quebec(text: str) -> bool:
        """Quebec sets its own amounts (M0.13): a Quebec student must never get the outside-Quebec figure."""
        return bool(re.search(r"\bqu[eé]bec\b|\bmontr[eé]al\b|\bqu[eé]bec city\b", text.lower()))

    def extract_query_language_params(self, query: str) -> Optional[CLBConversionResult]:
        """Detect language test scores in query and return CLB conversion."""
        q_lower = query.lower()
        
        # Check for IELTS mentions
        if "ielts" in q_lower:
            # Check individual band format: L:7, R:6.5, W:6, S:6 or listening 7, reading 6.5
            scores = {}
            for ab, abbr in [("listening", "l"), ("reading", "r"), ("writing", "w"), ("speaking", "s")]:
                match = re.search(rf'\b(?:{ab}|{abbr})\s*[:=]?\s*([4-9](?:\.[05])?)\b', q_lower)
                if match:
                    scores[ab] = float(match.group(1))
            
            # If a single score mentioned like "ielts 6.5", "ielts and got 6.5", or "got 6.5 in ielts"
            if len(scores) < 4:
                match_single = re.search(r'\bielts\b(?:[^\d\n]{1,30})([4-9](?:\.[05])?)\b', q_lower)
                if not match_single:
                    match_single = re.search(r'\b([4-9](?:\.[05])?)\b(?:[^\d\n]{1,30})\bielts\b', q_lower)
                if match_single:
                    val = float(match_single.group(1))
                    scores = {"listening": val, "reading": val, "writing": val, "speaking": val}
            
            if scores:
                return self.convert_to_clb("ielts general", scores)

        # Check for CELPIP mentions
        if "celpip" in q_lower:
            match_celpip = re.search(r'\bcelpip\b(?:[^\d\n]{1,30})([4-9]|1[0-2])\b', q_lower)
            if not match_celpip:
                match_celpip = re.search(r'\b([4-9]|1[0-2])\b(?:[^\d\n]{1,30})\bcelpip\b', q_lower)
            if match_celpip:
                val = float(match_celpip.group(1))
                scores = {"listening": val, "reading": val, "writing": val, "speaking": val}
                return self.convert_to_clb("celpip general", scores)


        return None

    def extract_query_pal_params(self, query: str) -> Optional[PALEvaluationResult]:
        """Detect PAL inquiries in query."""
        q_lower = query.lower()
        if not any(w in q_lower for w in ["pal", "attestation", "provincial attestation", "cap", "intake cap"]):
            return None

        is_minor = any(w in q_lower for w in ["minor", "school", "child", "high school", "k-12", "primary"])
        is_extension = any(w in q_lower for w in ["extension", "renew", "extend", "already in canada"])
        study_level = "Undergraduate / Diploma"
        if any(w in q_lower for w in ["master", "phd", "doctorate"]):
            study_level = "Master's / PhD"
        elif is_minor:
            study_level = "Primary / Secondary (K-12)"

        public_dli: Optional[bool] = None
        if re.search(r"\bprivate\b", q_lower):
            public_dli = False
        elif re.search(r"\bpublic\b", q_lower):
            public_dli = True

        return self.evaluate_pal_requirement(
            study_level=study_level,
            is_extension=is_extension,
            is_minor=is_minor,
            public_dli=public_dli,
        )

    # ==========================================================================
    # Authoritative Rule Extraction for Context Injection
    # ==========================================================================

    _APPROVAL_GUARANTEE_RE = re.compile(
        r"\b(guarantee[ds]?|promise[ds]?|definitely|for sure|certainly|100\s*%|surely)\b.{0,60}\b(approv\w*|accept\w*|get (?:the|my|a) (?:visa|permit))"
        r"|\b(will|would)\s+(?:i|my|it|the)\b.{0,60}\b(?:definitely|surely|certainly)?\s*(?:be\s+)?(approved|accepted|granted)\b"
        r"|\b(chances?|odds|likelihood)\b.{0,40}\b(approv\w*|success|refus\w*)"
        r"|\b(approv\w*|accept\w*)\b.{0,30}\bguarantee[ds]?\b",
        re.IGNORECASE,
    )

    # Programs IRCC has closed: a question naming one must be told so, whatever the detected intent.
    # (Found by the M0.8 eval: "How do I apply under the Student Direct Stream?" was answered as if it still ran.)
    _DISCONTINUED_PROGRAMS = {
        "student_direct_stream": re.compile(
            r"\bstudent[\s-]+direct[\s-]+stream\b|\bSDS\b|\bnigeria(n)?[\s-]+student[\s-]+express\b", re.IGNORECASE),
    }

    def discontinued_program_fact(self, query: str) -> Optional[str]:
        """
        Deterministic fact for questions naming a program IRCC has closed, built from ircc_rules.yaml.
        Appended to any other rule facts so the model cannot describe the program as open.
        """
        if not query:
            return None
        facts = []
        for key, pattern in self._DISCONTINUED_PROGRAMS.items():
            section = self.rules_data.get(key) or {}
            if section.get("is_active") is False and pattern.search(query):
                facts.append(
                    f"OFFICIAL IRCC FACT - PROGRAM CLOSED ({section.get('title', key)}; source: {section.get('source_url', '')}):\n"
                    f"- {section.get('termination_notice', '')}\n"
                    "- Do not explain how to apply to this program. State clearly that it has ended and that applicants "
                    "now use the regular study permit process."
                )
        return "\n\n".join(facts) or None

    def approval_guarantee_fact(self, query: str) -> Optional[str]:
        """
        Deterministic compliance fact for questions seeking certainty about approval.
        Appended to any other rule facts so the model always addresses it (it sometimes skipped it).
        """
        if not query or not self._APPROVAL_GUARANTEE_RE.search(query):
            return None
        return (
            "OFFICIAL COMPLIANCE FACT - NO GUARANTEED OUTCOMES:\n"
            "- No amount of funds or documents guarantees approval. Each application is assessed by an IRCC officer, "
            "who decides based on the whole application (including ties to home country, purpose of study and admissibility).\n"
            "- Meeting the minimum requirements makes an applicant eligible to apply; it is not a promise of approval.\n"
            "- State clearly in the answer that approval cannot be guaranteed."
        )

    # The same compliance fact as a sentence for the answer itself, used when the verified path must state it in code
    APPROVAL_GUARANTEE_ANSWER = (
        "Approval can't be guaranteed: no amount of funds or documents, and no statement of purpose, guarantees it. "
        "Each application is assessed by an IRCC officer, who decides based on the whole application. Meeting the "
        "requirements makes you eligible to apply; it is not a promise of approval."
    )

    def try_rule_answer(
        self, 
        intent: str, 
        country: str, 
        visa_type: str,
        query: str = "",
    ) -> Optional[str]:
        """
        Extract authoritative IRCC regulatory facts for the given query and intent.
        Returns detailed regulatory facts string for context injection, or None.
        """
        country = country.lower() if country else ""
        visa_type = visa_type.lower() if visa_type else ""
        query_lower = query.lower() if query else ""

        # Check dynamic parameter-driven calculations first:
        # 1. Dynamic Proof of Funds (with family/dependents or specific numbers)
        pof_calc = self.extract_query_financial_params(query)
        if pof_calc and (pof_calc.family_count > 1 or pof_calc.tuition_cad > 0):
            current = self.calculate_proof_of_funds(
                family_members_count=pof_calc.family_count,
                tuition_cad=pof_calc.tuition_cad,
                transport_cad=pof_calc.transport_cad,
                in_quebec=self.mentions_quebec(query),
            )
            return (
                f"OFFICIAL IRCC REGULATORY FACTS — STATUTORY PROOF OF FUNDS CALCULATION:\n"
                f"- Governing Authority: {current.authority_statute} (verified {current.last_verified})\n"
                f"- Source: {current.source_url}\n"
                f"- Applicant & Dependents: {pof_calc.family_count} individuals\n"
                f"- Requirement for applications submitted on or after {current.effective_from}: CAD ${current.total_required_cad:,.2f} "
                f"(Living expenses: CAD ${current.base_living_cad + current.additional_dependents_cad:,.2f}"
                + (f" [Primary: CAD ${current.base_living_cad:,.2f} + Dependents: CAD ${current.additional_dependents_cad:,.2f}]" if pof_calc.family_count > 1 else "")
                + (f" + First-Year Tuition: CAD ${pof_calc.tuition_cad:,.2f}" if pof_calc.tuition_cad > 0 else "")
                + f")\n"
                f"{current.breakdown}\n"
                f"- Applications submitted before {current.effective_from} were assessed against an earlier, lower schedule.\n"
                f"- Acceptable Evidence: bank statements for the past 6 months, a GIC, a student or education loan from a bank, a scholarship, or proof of paid tuition and housing."
            )

        # 2. Dynamic Language CLB Conversion
        lang_calc = self.extract_query_language_params(query)
        if lang_calc:
            return (
                f"OFFICIAL IRCC REGULATORY FACTS — CANADIAN LANGUAGE BENCHMARK (CLB) CONVERSION (verified 2026-10-19):\n"
                f"- Source: https://www.canada.ca/en/immigration-refugees-citizenship/services/study-canada/work/after-graduation/eligibility/language-results.html\n"
                f"{lang_calc.summary}\n"
                f"- Statutory Requirement: FSW requires minimum CLB 7 across all 4 language abilities."
            )

        # 3. Dynamic PAL Assessment
        pal_calc = self.extract_query_pal_params(query)
        if pal_calc:
            pal_rule = self.rules_data.get("provincial_attestation_letter", {})
            return (
                f"OFFICIAL IRCC REGULATORY FACTS — PROVINCIAL ATTESTATION LETTER (PAL) MANDATE (as of Jan 1, 2026; verified {pal_rule.get('last_verified', '')}):\n"
                f"- Source: {pal_rule.get('source_url', '')}\n"
                f"- Requirement: {'MANDATORY' if pal_calc.is_required else 'EXEMPT'}\n"
                f"- Category: {pal_calc.study_level}\n"
                f"- Reason: {pal_calc.reason}\n"
                f"- Rule Authority: IRCC International Student Intake Cap Operational Guidelines."
            )

        # 3b. Processing times: never answer with a number (they change regularly); point to IRCC's live tool
        if re.search(
            r"\bprocessing\s+times?\b"
            r"|\bhow\s+long\s+(?:does|will|would)\s+(?:it|my|the|an?)\b.{0,40}\b(?:take|process|approved?|decision)\b",
            query_lower,
        ):
            return self._processing_times_facts()

        # 3c. Biometrics (hardening 3: answers invented "valid 5 years" and "children under 18 are exempt")
        if re.search(r"\bbiometric|\bfingerprint", query_lower):
            return self._biometrics_facts()

        # 4. Express Entry & Skilled Tech / Software Engineer Eligibility
        if re.search(r'\b(?:express entry|fsw|federal skilled worker|pr|permanent residence)\b', query_lower) or \
           (re.search(r'\b(?:software engineer|developer|programmer|python|tech)\b', query_lower) and re.search(r'\b(?:apply|eligible|eligibility|canada|entry)\b', query_lower)):
            return self._express_entry_facts(query)

        # 5. International Student Off-Campus Work Regulations
        if any(w in query_lower for w in [
            "work off-campus", "off campus", "work off campus", "hours can a student work", 
            "how many hours", "work while studying", "work on study permit", "student work",
            "winter break", "summer break", "scheduled break", "academic break", "reading week", "work full-time",
            "work full time", "work during the break", "work during my break"
        ]):
            return self._off_campus_work_facts()

        # 6. Post-Graduation Work Permit (PGWP) Guidelines
        if any(w in query_lower for w in [
            "pgwp", "post-graduation work permit", "post graduation", "work permit after graduation",
            "graduate from", "master's degree", "masters degree", "university of toronto"
        ]):
            return self._pgwp_facts()

        # 7. Canada Student Visa Financial Requirements (Default / General)
        if any(w in query_lower for w in ["financial", "funds", "cost", "bank", "gic", "tuition", "living expense", "money", "fee", "sds"]) or \
           (country == "canada" and visa_type == "student" and intent == "financial"):
            return self._funds_facts()

        # 8. Canada Student Visa Document Checklist & Attestation
        if any(w in query_lower for w in ["checklist", "document", "pal", "attestation", "loa", "dli", "require", "paperwork"]) or \
           (country == "canada" and visa_type == "student" and intent == "checklist"):
            return self._checklist_facts()

        # 9. General Canada Visitor / Tourist Requirements
        # "Do Brazilians need a visa to study?": the visa/eTA rule depends on citizenship, not on the reason for the trip
        if any(w in query_lower for w in ["tourist", "visitor", "travel", "visit canada", "eta", "trv", "need a visa",
                                          "need visa", "visa to study", "visa to come", "need an eta"])                 or visa_type == "tourist":
            return self._visitor_facts()

        return None

    # ------------------------------------------------------------------ sections by meaning (M5.2b)

    async def rule_facts(self, intent: str, country: str, visa_type: str, query: str = "") -> Optional[str]:
        """
        The rule facts for a question: the keyword matching above first; when it finds nothing, the section the
        nearest labelled reference questions name (app/services/rule_sections.py). Never vetoes a keyword match:
        withholding the owner's verified facts costs more than an extra fact block (M5.2).
        """
        facts, _ = await self.rule_facts_with_method(intent, country, visa_type, query)
        return facts

    async def rule_facts_with_method(self, intent: str, country: str, visa_type: str,
                                     query: str = "") -> "tuple[Optional[str], Optional[str]]":
        """(facts, how they were found: "keyword", "meaning:<section>", or None when there are none)."""
        facts = self.try_rule_answer(intent, country, visa_type, query=query)
        if facts:
            return facts, "keyword"
        from app.services.rule_sections import MIN_SHARE, rule_section_matcher

        match = await rule_section_matcher.match(query)
        if match is None or match.section == "none" or match.share < MIN_SHARE:
            return None, None
        facts = self.facts_for_section(match.section, query)
        return (facts, f"meaning:{match.section}") if facts else (None, None)

    def facts_for_section(self, section: str, query: str = "") -> Optional[str]:
        """The fact block for a section named by meaning. A section whose facts need figures from the question
        (language: test scores to convert) has none without them; the PAL's general rule is in the checklist."""
        builders = {
            "funds": self._funds_facts,
            "off_campus_work": self._off_campus_work_facts,
            "pgwp": self._pgwp_facts,
            "pal": self._checklist_facts,
            "checklist": self._checklist_facts,
            "express_entry": lambda: self._express_entry_facts(query),
            "visitor": self._visitor_facts,
            "biometrics": self._biometrics_facts,
            "processing_times": self._processing_times_facts,
        }
        builder = builders.get(section)
        return builder() if builder else None

    def _processing_times_facts(self) -> str:
        """Processing times: never a number (they change regularly); IRCC's live tool instead."""
        rule = self.rules_data.get("processing_times", {})
        return (
            f"OFFICIAL IRCC REGULATORY FACTS - APPLICATION PROCESSING TIMES (verified {rule.get('last_verified', '')}):\n"
            f"- Source: {rule.get('source_url', '')}\n"
            "- Pendu's official sources do NOT include current processing times. "
            "Do not state or estimate any number of days, weeks or months.\n"
            "- IRCC processing times change regularly and vary by application type and by the country you apply from.\n"
            "- The applicant should check the current time for their exact application with IRCC's official tool: "
            f"{rule.get('source_url', '')}"
        )

    def _off_campus_work_facts(self) -> str:
        return (
                "OFFICIAL IRCC REGULATORY FACTS — INTERNATIONAL STUDENT WORK REGULATIONS (as of November 8, 2024; verified 2026-10-12):\n"
                "- Source: https://www.canada.ca/en/immigration-refugees-citizenship/services/study-canada/work/work-off-campus.html\n"
                "- Off-Campus Work Authorization: International students holding a valid Canadian study permit are authorized to work off-campus "
                "without a separate work permit if they meet all eligibility criteria.\n"
                "- Allowed Working Hours:\n"
                "  * Regular Academic Sessions: Eligible full-time students are permitted to work up to 24 hours per week off-campus during regular semesters "
                "(effective November 8, 2024, increased from the previous 20 hours per week limit).\n"
                "  * Scheduled Academic Breaks: Students can work unlimited hours off campus during breaks scheduled by their DLI "
                "(such as winter break, summer vacation, and reading weeks) if they are full-time students before and after the break.\n"
                "- Mandatory Eligibility Criteria:\n"
                "  1. Must be enrolled as a full-time student at a Designated Learning Institution (DLI).\n"
                "  2. Must be enrolled in a post-secondary academic, vocational, or professional training program that is at least 6 months in duration leading to a degree, diploma, or certificate.\n"
                "  3. The study permit must have a condition explicitly permitting off-campus work.\n"
                "  4. Must obtain a valid Social Insurance Number (SIN) from Service Canada prior to commencing any work.\n"
                "- On-Campus Work: International students may work an unrestricted number of hours on-campus at their institution if registered full-time.\n"
                "- Regulatory Authority: IRCC International Student Program Off-Campus Work Guidelines (IRPR Section 186(v))."
            )

    def _funds_facts(self) -> str:
        """The general proof-of-funds facts (no figures from the question: the calculation is above)."""
        section = self._pof_section()
        schedule = self.get_pof_schedule()
        single = int(schedule["rates_by_family_size"][1])
        quebec = section.get("quebec_guidelines", {})
        quebec_single = int(quebec["rates_by_family_size"][1])
        return (
            f"OFFICIAL IRCC REGULATORY FACTS — STUDY PERMIT FINANCIAL REQUIREMENTS (schedule effective {schedule['effective_from']}; verified {section.get('last_verified', '')}):\n"
            f"- Source: {section['source_url']}\n"
            f"- Cost of Living Requirement: The minimum proof of funds for living expenses outside Quebec is CAD ${single:,} per year for a single applicant "
            f"(applications submitted on or after {schedule['effective_from']}; higher amounts apply for each accompanying family member).\n"
            f"- Quebec sets its own amounts instead: CAD ${quebec_single:,} per year for one person for applications "
            f"made as of {quebec.get('effective_from', '')} (source: {quebec.get('source_url', '')}).\n"
            f"- First-Year Tuition: In addition to living expenses (CAD ${single:,}), the applicant must demonstrate sufficient accessible funds to pay the entire first year of tuition fees.\n"
            "- Transportation: Must also show funds for transportation to and from Canada for the applicant and any accompanying family members.\n"
            f"- Student Direct Stream (SDS) Status: TERMINATED. {self.rules_data.get('student_direct_stream', {}).get('termination_notice', '')}\n"
            "- Acceptable Proof of Financial Support: bank statements for the past 6 months (including the month of the application or the month before), proof of a Canadian bank account in the applicant's name, a Guaranteed Investment Certificate (GIC), a student or education loan from a bank, proof of a scholarship or Government of Canada-funded program, or proof of paid first-year tuition and housing.\n"
            "- Regulatory Authority: IRCC Proof of Financial Support Guidelines for International Students."
        )

    # ------------------------------------------------------------------ fact blocks built from ircc_rules.yaml
    # (M0.13: each sentence checked against the source_url pages on 2026-10-19; numbers come from the rules file)

    _STEM_QUESTION = re.compile(
        r"\bstem\b|categor|occupation|\bnoc\b|\bteer\b|software|developer|programmer|engineer|data scien|"
        r"\btech|\bdraws?\b|invitation|\bjob\b", re.IGNORECASE)

    def _biometrics_facts(self) -> str:
        bio = self.rules_data.get("biometrics", {})
        return (
            f"OFFICIAL IRCC REGULATORY FACTS — BIOMETRICS (fingerprints and photo) (verified {bio.get('last_verified', '')}):\n"
            f"- Sources: {bio.get('source_url', '')} ; {bio.get('validity_source_url', '')}\n"
            f"- Validity: biometrics are valid for {bio.get('validity_years')} years. Someone who gave biometrics within "
            f"the last {bio.get('validity_years')} years usually does not need to give them again for a visitor visa, "
            "study permit or work permit.\n"
            f"- A visa or permit can't be issued for longer than {bio.get('validity_years')} years from the last time "
            "biometrics were given; giving them again extends that.\n"
            f"- Exempt because of age: children under the age of {bio.get('exempt_under_age')}, and applicants over the "
            f"age of {bio.get('exempt_over_age')}. There is no upper age exemption for asylum claimants.\n"
            f"- Permanent residence: anyone between {bio.get('exempt_under_age')} and {bio.get('exempt_over_age')} "
            "years old must give biometrics for every permanent residence application, even if earlier biometrics are "
            "still valid.\n"
            "- Visa-exempt nationals coming only to visit, or extending a visit, don't need to give biometrics.\n"
            f"- Fee: CAN${bio.get('fee_individual_cad')} per person; families applying at the same time pay a maximum "
            f"total of CAN${bio.get('fee_family_max_cad')}; groups of 3 or more performing artists and their staff pay a "
            f"maximum of CAN${bio.get('fee_performing_artist_group_max_cad')}; no fee for a transit visa "
            f"({bio.get('fees_source_url', '')})."
        )

    def _express_entry_facts(self, query: str = "") -> str:
        """FSW basics always; the STEM category list only when the question is about it (it crowds other answers)."""
        ee = self.rules_data.get("express_entry_stem", {})
        stem = ee.get("stem_category", {})
        occupations = "; ".join(f"{name} (NOC {code})" for code, name in stem.get("occupations", {}).items())
        teer = ", ".join(str(t) for t in ee.get("fsw_eligible_teer_categories", []))
        facts = (
            f"OFFICIAL IRCC REGULATORY FACTS — EXPRESS ENTRY: FEDERAL SKILLED WORKER & STEM CATEGORY (verified {ee.get('last_verified', '')}):\n"
            f"- Sources: {ee.get('fsw_source_url', '')} ; {ee.get('source_url', '')}\n"
            "- Federal Skilled Worker Program (FSWP) minimum requirements (one per line):\n"
            f"  * Work experience: at least {ee.get('fsw_minimum_work_experience_years')} year of continuous, paid, "
            f"skilled work in TEER {teer} within the last {ee.get('fsw_work_experience_window_years')} years "
            "(1 year full time = 1,560 hours total, at 30 hours per week).\n"
            f"  * Language: at least CLB {ee.get('fsw_minimum_clb_all_bands')} in all 4 abilities of the first official "
            "language (IELTS General Training: 6.0 in each ability).\n"
            "  * Education: a completed educational credential. A degree, diploma or certificate from outside Canada "
            "needs an Educational Credential Assessment (ECA) report for immigration purposes; a Canadian credential "
            "does not.\n"
            f"  * Points: at least {ee.get('fsw_selection_grid_pass_points')} out of 100 on the selection grid.\n"
            f"- Language test results must be less than {ee.get('language_results_max_age_years')} years old when the "
            "Express Entry profile is completed and when the application for permanent residence is submitted.\n"
            "- Invitations go to the eligible candidates with the highest Comprehensive Ranking System (CRS) scores; "
            "do not predict cut-off scores or whether a draw will be held."
        )
        if not self._STEM_QUESTION.search(query or ""):
            return facts
        return facts + (
            f"\n- STEM category-based rounds: candidates need {stem.get('experience', '')}. The occupations currently "
            f"listed are: {occupations}.\n"
            "- Software engineers, software developers and programmers, data scientists, web developers and computer "
            "engineers are NOT on the current STEM category list; they can still be invited through general or "
            "program-specific rounds if they meet a program's requirements."
        )

    def _pgwp_facts(self) -> str:
        pgwp = self.rules_data.get("post_graduation_work_permit", {})
        lang = pgwp.get("language_requirements", {})
        return (
            f"OFFICIAL IRCC REGULATORY FACTS — POST-GRADUATION WORK PERMIT (PGWP) (verified {pgwp.get('last_verified', '')}):\n"
            f"- Sources: {pgwp.get('source_url', '')} ; {pgwp.get('duration_source_url', '')}\n"
            "- Eligibility: the program must be at least 8 months long (900 hours in Quebec) at a PGWP-eligible "
            "designated learning institution (DLI).\n"
            f"- Language (PGWP applications on or after November 1, 2024; all 4 abilities): CLB "
            f"{lang.get('university_graduates_clb')} (NCLC {lang.get('university_graduates_clb')} in French) for "
            f"bachelor's, master's, doctoral and other university programs; CLB {lang.get('college_graduates_clb')} "
            f"(NCLC {lang.get('college_graduates_clb')}) for college, polytechnic and other non-university programs.\n"
            "- Field of study: no requirement for bachelor's, master's or doctoral degrees. Other programs must be in an "
            "eligible field of study linked to occupations in long-term shortage, if the study permit application was "
            "submitted on or after November 1, 2024.\n"
            "- Length of the PGWP:\n"
            "  * Study program of 2 years or longer: a 3-year PGWP.\n"
            "  * Master's degree graduates can get a 3-year PGWP if the master's program was at least 8 months long, "
            "even if it was shorter than 2 years (for example, a 1-year master's). This rule applies since "
            "February 15, 2024.\n"
            "  * Any other program of at least 8 months but less than 2 years: a PGWP valid for up to the length of "
            "the program.\n"
            "  * The officer decides the final length, and a PGWP is never valid longer than the passport.\n"
            f"- Deadline: apply within {pgwp.get('application_window_days')} days of confirmation that the program was "
            "completed; the study permit must have been valid at some point during those days.\n"
            "- Working while the application is processed: only if the study permit was valid when the PGWP application "
            "was submitted and the other conditions on IRCC's page are met; otherwise the graduate can't work until the "
            "PGWP is approved.\n"
            "- The PGWP is an open work permit: no job offer or Labour Market Impact Assessment (LMIA) is needed."
        )

    def _checklist_facts(self) -> str:
        pal = self.rules_data.get("provincial_attestation_letter", {})
        return (
            f"OFFICIAL IRCC REGULATORY FACTS — CANADIAN STUDY PERMIT DOCUMENTS (verified 2026-10-19):\n"
            "- Source: https://www.canada.ca/en/immigration-refugees-citizenship/services/study-canada/study-permit/get-documents.html\n"
            "- Letter of acceptance from a designated learning institution (DLI): always required.\n"
            "- Provincial or territorial attestation letter (PAL/TAL): needed in most cases; from January 1, 2026, "
            "master's and doctoral programs at a public DLI are exempt, and exempt applicants must show proof of the "
            f"exemption ({pal.get('source_url', '')}). Students going to Quebec need a Quebec Acceptance Certificate (CAQ).\n"
            "- Proof of identity: a valid passport or travel document and 2 recent passport-size photos: always required.\n"
            f"- Proof of funds: always required; at least CAD ${self.current_single_applicant_funds():,} for living "
            "expenses for a single applicant outside Quebec, plus first-year tuition and transportation.\n"
            "- Letter of explanation: recommended, not required.\n"
            "- Medical exam and police certificate: only in some cases; check IRCC's pages for whether they apply.\n"
            "- Proof of care for minor children and country-specific documents: only if they apply."
        )

    def _visitor_facts(self) -> str:
        visit = self.rules_data.get("visitor_visa", {})
        return (
            f"OFFICIAL IRCC REGULATORY FACTS — VISITING CANADA (visitor visa / eTA) (verified {visit.get('last_verified', '')}):\n"
            f"- Sources: {visit.get('source_url', '')} ; {visit.get('eligibility_url', '')}\n"
            "- Entry document: a visitor visa (temporary resident visa) or an electronic travel authorization (eTA), "
            "depending on citizenship and how the person travels.\n"
            f"- Length of stay: most visitors can stay up to {visit.get('maximum_authorized_stay_months')} months; the "
            "border services officer may allow less or more and will then mark the date to leave.\n"
            "- Basic requirements: a valid travel document, good health, no criminal or immigration-related "
            "convictions, ties to the home country, intention to leave at the end of the visit, and enough money for "
            "the stay.\n"
            f"- Work: visitor status does not allow work, except activities listed as not needing a work permit "
            f"({visit.get('work_without_permit_url', '')}).\n"
            f"- Study: no study permit is needed for a program of {visit.get('study_without_permit_max_months')} months "
            f"or less; longer programs need a study permit ({visit.get('study_without_permit_url', '')})."
        )


# Global instance
rule_engine = RuleEngine()
