import json
import subprocess
import sys
import tempfile
import unittest
from dataclasses import FrozenInstanceError, replace
from enum import StrEnum
from itertools import product
from pathlib import Path

from test_risk import (
    CA,
    CAP,
    CC,
    DC,
    ORACLE_GROUPS,
    RA,
    RD,
    REFERENCE_RISK_ORDER,
    REG,
    RS,
    SF,
    SH,
    SYS,
    D,
    F,
    K,
    L,
    P,
    State,
    declared,
    oracle_scenarios,
)

from risk import InconsistencyCode, InconsistentEvidenceError
from risk_assessment import (
    AssessmentReasonCode,
    ClauseDecision,
    ConditionDecision,
    ConditionState,
    ControlCode,
    ControlReadiness,
    ControlReason,
    ControlReasonCode,
    EvidenceResolution,
    ExceptionalHazard,
    ReadinessState,
    RiskAssessment,
    SupervisionLevel,
    _merge_controls,
)

# Independent expectations expressed over complete Boolean worlds.
REFERENCE_HAZARDS = (
    ("SEVERE_FINANCIAL_IMPACT", lambda world: SF in world),
    (
        "IRREVERSIBLE_CRITICAL_DATA_LOSS_OR_CORRUPTION",
        lambda world: K in world and RD in world and (DC in world or L in world),
    ),
    ("CREDENTIAL_COMPROMISE", lambda world: CC in world),
    ("CRITICAL_REGULATORY_VIOLATION", lambda world: REG in world),
    ("SYSTEMIC_IMPACT", lambda world: SYS in world),
    ("UNRECOVERABLE_SEVERE_FAILURE", lambda world: CAP in world and RS in world),
)
REFERENCE_CONTROLS = (
    (("ADDITIONAL_DATA_INTEGRITY_VERIFICATION",), lambda world: DC in world or L in world),
    (
        (
            "DESTRUCTIVE_CHANGE_PLAN",
            "INDEPENDENT_PRECONDITION_VERIFICATION",
            "EXPLICIT_IRREVERSIBILITY_APPROVAL",
            "SEPARATE_DESTRUCTIVE_STAGE",
        ),
        lambda world: D in world and RA in world,
    ),
    (("SECRET_HANDLING_REVIEW", "RESTRICT_REAL_CREDENTIALS"), lambda world: CC in world),
    (("INDEPENDENT_FINANCIAL_RECONCILIATION",), lambda world: SF in world),
    (("INDEPENDENT_REGULATORY_VERIFICATION",), lambda world: REG in world),
    (("CROSS_CONSUMER_INTEGRATION_SCENARIOS",), lambda world: SYS in world),
    (("INDEPENDENT_FAILURE_CONTAINMENT_REVIEW",), lambda world: CAP in world and RS in world),
)
REFERENCE_SUPERVISION = (
    ("AUTOMATED_VALIDATION", "DIFF_INSPECTION"),
    ("TARGETED_TESTS", "COORDINATOR_REVIEW"),
    ("FULL_REGRESSION_SUITE", "INDEPENDENT_REVIEW"),
    ("EXPLICIT_INVARIANT_VERIFICATION", "ADVERSARIAL_SCENARIOS", "REINFORCED_HUMAN_APPROVAL"),
)


def reference_state(worlds, predicate):
    values = {predicate(world) for world in worlds}
    if values == {True}:
        return "CONFIRMED"
    if values == {False}:
        return "EXCLUDED"
    return "UNKNOWN"


def hazards_by_code(assessment):
    return {decision.code: decision for decision in assessment.exceptional_hazards}


def controls_by_code(assessment):
    return {requirement.code: requirement for requirement in assessment.required_controls}


class RiskAssessmentTests(unittest.TestCase):
    def test_six_hazards_each_in_three_states(self):
        for code, facts in (
            (ExceptionalHazard.SEVERE_FINANCIAL_IMPACT, (SF, F)),
            (ExceptionalHazard.IRREVERSIBLE_CRITICAL_DATA_LOSS_OR_CORRUPTION, (K, RD, DC, P)),
            (ExceptionalHazard.CREDENTIAL_COMPROMISE, (CC,)),
            (ExceptionalHazard.CRITICAL_REGULATORY_VIOLATION, (REG,)),
            (ExceptionalHazard.SYSTEMIC_IMPACT, (SYS, SH)),
            (ExceptionalHazard.UNRECOVERABLE_SEVERE_FAILURE, (CAP, RS)),
        ):
            for declared_state, expected in (
                (State.YES, ConditionState.CONFIRMED),
                (State.NO, ConditionState.EXCLUDED),
                (State.UNKNOWN, ConditionState.UNKNOWN),
            ):
                with self.subTest(code=code, declared_state=declared_state):
                    assessment = RiskAssessment(declared(dict.fromkeys(facts, declared_state)))
                    self.assertIs(hazards_by_code(assessment)[code].state, expected)

    def test_possible_requires_feasibility_and_reports_blocking_fields(self):
        result = RiskAssessment(
            declared(
                {CC: State.UNKNOWN, SYS: State.UNKNOWN, SH: State.UNKNOWN},
                impact=("I1", "I3"),
                exposure=("E1", "E2"),
            )
        )
        hazard = hazards_by_code(result)[ExceptionalHazard.CREDENTIAL_COMPROMISE]
        self.assertIs(hazard.state, ConditionState.EXCLUDED)
        (issue,) = hazard.condition.alternatives[0].blockers
        self.assertIs(issue.code, InconsistencyCode.IMPACT_FLOOR_EXCEEDS_BOUND)
        self.assertEqual(issue.fields, ("impact_bounds.upper", "facts.credential_compromise"))
        systemic = hazards_by_code(result)[ExceptionalHazard.SYSTEMIC_IMPACT]
        self.assertIs(systemic.state, ConditionState.EXCLUDED)
        (issue,) = systemic.condition.alternatives[0].blockers
        self.assertIs(issue.code, InconsistencyCode.EXPOSURE_FLOOR_EXCEEDS_BOUND)
        self.assertEqual(
            issue.fields, ("exposure_bounds.upper", "facts.shared_downstream_consumers")
        )
        self.assertNotIn(ControlCode.SECRET_HANDLING_REVIEW, controls_by_code(result))
        self.assertIs(result.evidence.facts[CC], State.UNKNOWN)
        gaps = {gap.fact: gap for gap in result.missing_evidence}
        self.assertIs(gaps[CC].resolution, EvidenceResolution.IMPOSSIBLE)
        self.assertIs(gaps[SYS].resolution, EvidenceResolution.IMPOSSIBLE)
        self.assertIn(SH, gaps)

    def test_compound_data_hazard_both_alternatives_and_multiple_hazards(self):
        code = ExceptionalHazard.IRREVERSIBLE_CRITICAL_DATA_LOSS_OR_CORRUPTION
        for fact in (L, DC):
            with self.subTest(fact=fact):
                result = RiskAssessment(
                    declared(
                        {
                            K: State.YES,
                            RD: State.YES,
                            P: State.UNKNOWN,
                            fact: State.YES,
                            CC: State.YES,
                            REG: State.YES,
                        }
                    )
                )
                self.assertIn(code, result.confirmed_exceptional_hazards)
                self.assertIn(
                    ExceptionalHazard.CREDENTIAL_COMPROMISE, result.confirmed_exceptional_hazards
                )
                self.assertIn(
                    ExceptionalHazard.CRITICAL_REGULATORY_VIOLATION,
                    result.confirmed_exceptional_hazards,
                )
                hazard = hazards_by_code(result)[code]
                self.assertEqual(
                    {clause.state for clause in hazard.condition.alternatives},
                    {ConditionState.CONFIRMED, ConditionState.EXCLUDED},
                )
        unresolved = RiskAssessment(
            declared({K: State.YES, RD: State.YES, P: State.YES, L: State.UNKNOWN})
        )
        self.assertIn(code, unresolved.unknown_exceptional_hazards)
        self.assertEqual(len(unresolved.confirmed_exceptional_hazards), 0)
        gapped = RiskAssessment(
            declared({K: State.NO, RD: State.YES, P: State.YES, L: State.UNKNOWN})
        )
        self.assertIn(code, gapped.excluded_exceptional_hazards)
        self.assertIn(
            ControlCode.ADDITIONAL_DATA_INTEGRITY_VERIFICATION,
            {control.code for control in gapped.conditional_controls},
        )

    def test_fully_unknown_evidence_uses_conservative_requirements(self):
        result = RiskAssessment(declared(default=State.UNKNOWN))
        self.assertIs(result.supervision_level, SupervisionLevel.S4)
        self.assertTrue(result.potentially_critical)
        self.assertFalse(result.confirmed_critical)
        self.assertEqual(result.unknown_exceptional_hazards, tuple(ExceptionalHazard))
        self.assertEqual(
            tuple(control.code for control in result.required_controls), tuple(ControlCode)
        )
        self.assertEqual(len(result.conditional_controls), 11)
        self.assertTrue(all(control.conditional for control in result.additional_restrictions))
        self.assertIn(AssessmentReasonCode.RISK_RANGE_UNCERTAIN, result.reason_codes)

    def test_supervision_controls_are_exact_and_cumulative(self):
        previous = set()
        expected = {"HUMAN_INTEGRATION_APPROVAL"}
        for index, (i, e) in enumerate((("I1", "E1"), ("I1", "E3"), ("I3", "E2"), ("I4", "E2"))):
            expected.update(REFERENCE_SUPERVISION[index])
            result = RiskAssessment(declared(impact=(i, i), exposure=(e, e)))
            self.assertIs(result.supervision_level, tuple(SupervisionLevel)[index])
            actual = {control.code.value for control in result.required_controls}
            self.assertEqual(actual, expected)
            self.assertLess(previous, actual)
            self.assertFalse(result.conditional_controls)
            for requirement in result.required_controls:
                (reason,) = requirement.reasons
                if requirement.code is ControlCode.HUMAN_INTEGRATION_APPROVAL:
                    self.assertIs(reason.code, ControlReasonCode.INTEGRATION_APPROVAL_POLICY)
                else:
                    self.assertIs(reason.code, ControlReasonCode.SUPERVISION_LEVEL)
            previous = actual

    def test_conditional_and_confirmed_controls_with_point_risk(self):
        evidence = declared(
            {
                RA: State.UNKNOWN,
                D: State.UNKNOWN,
                CC: State.YES,
                SF: State.UNKNOWN,
                F: State.UNKNOWN,
            },
            impact=("I4", "I4"),
            exposure=("E2", "E2"),
        )
        result = RiskAssessment(evidence)
        self.assertTrue(result.confirmed_critical)
        self.assertFalse(result.uncertainty_expanded_risk_range)
        requirements = controls_by_code(result)
        credential = requirements[ControlCode.SECRET_HANDLING_REVIEW]
        self.assertFalse(credential.conditional)
        (reason,) = credential.reasons
        self.assertIs(reason.condition.state, ConditionState.CONFIRMED)
        financial = requirements[ControlCode.INDEPENDENT_FINANCIAL_RECONCILIATION]
        self.assertTrue(financial.conditional)
        self.assertIs(financial.reasons[0].condition.state, ConditionState.UNKNOWN)
        self.assertTrue(requirements[ControlCode.EXPLICIT_IRREVERSIBILITY_APPROVAL].conditional)
        self.assertEqual(
            {control.code for control in result.additional_restrictions},
            {ControlCode.SEPARATE_DESTRUCTIVE_STAGE, ControlCode.RESTRICT_REAL_CREDENTIALS},
        )
        gaps = {gap.fact: gap for gap in result.missing_evidence}
        self.assertFalse(gaps[RA].risk_range_relevant)
        self.assertIn(ControlCode.DESTRUCTIVE_CHANGE_PLAN, gaps[RA].controls)
        self.assertEqual(gaps[SF].hazards, (ExceptionalHazard.SEVERE_FINANCIAL_IMPACT,))
        self.assertEqual(gaps[SF].controls, (ControlCode.INDEPENDENT_FINANCIAL_RECONCILIATION,))
        self.assertEqual(result.impact_floor.value, "I4")
        self.assertIn(AssessmentReasonCode.IMPACT_FLOOR_SUPPORTED, result.reason_codes)
        self.assertNotIn(AssessmentReasonCode.IMPACT_LOWER_BOUND_RAISED, result.reason_codes)
        self.assertIn(AssessmentReasonCode.CONDITIONAL_CONTROL_REQUIRED, result.reason_codes)

    def test_merge_keeps_distinct_reasons_and_deduplicates_controls(self):
        code = ControlCode.INDEPENDENT_REVIEW
        possible = ConditionDecision((ClauseDecision((CC,), ConditionState.UNKNOWN),))
        contingent = ControlReason(ControlReasonCode.CREDENTIAL_COMPROMISE, possible)
        unconditional = ControlReason(
            ControlReasonCode.SUPERVISION_LEVEL, minimum_level=SupervisionLevel.S3
        )
        (control,) = _merge_controls(
            ((code, contingent), (code, unconditional), (code, contingent))
        )
        self.assertIs(control.code, code)
        self.assertEqual(control.reasons, (contingent, unconditional))
        self.assertFalse(control.conditional)

    def test_explains_inferred_impossible_and_undetermined_facts(self):
        result = RiskAssessment(
            declared(
                {
                    SF: State.YES,
                    F: State.UNKNOWN,
                    K: State.UNKNOWN,
                    P: State.NO,
                    CA: State.UNKNOWN,
                    RA: State.UNKNOWN,
                    D: State.UNKNOWN,
                }
            )
        )
        gaps = {gap.fact: gap for gap in result.missing_evidence}
        self.assertEqual(tuple(gaps), result.evaluation.declared_unknown_facts)
        self.assertIs(gaps[F].resolution, EvidenceResolution.INFERRED)
        self.assertEqual(gaps[F].inferred_from, (SF,))
        self.assertIs(gaps[K].resolution, EvidenceResolution.IMPOSSIBLE)
        self.assertEqual(
            gaps[K].blockers[0].fields,
            ("facts.critical_records_affected", "facts.persistent_data_affected"),
        )
        self.assertIs(gaps[CA].resolution, EvidenceResolution.UNDETERMINED)
        self.assertFalse(gaps[CA].risk_range_relevant)
        self.assertFalse(gaps[CA].hazards)
        self.assertFalse(gaps[CA].controls)
        self.assertFalse(gaps[RA].risk_range_relevant)
        self.assertIn(ControlCode.SEPARATE_DESTRUCTIVE_STAGE, gaps[RA].controls)
        self.assertEqual(result.evaluation.impact_floor_fields, ("facts.severe_financial_impact",))
        self.assertIn(AssessmentReasonCode.IMPACT_LOWER_BOUND_RAISED, result.reason_codes)
        risk_gap = RiskAssessment(declared({CC: State.UNKNOWN})).missing_evidence[0]
        self.assertTrue(risk_gap.risk_range_relevant)

    def test_readiness_cannot_change_risk_or_waive_human_approvals(self):
        original = RiskAssessment(declared(impact=("I4", "I4"), exposure=("E2", "E2")))
        changed = replace(
            original,
            readiness=(
                ControlReadiness(
                    ControlCode.HUMAN_INTEGRATION_APPROVAL,
                    ReadinessState.NOT_APPLICABLE,
                    "Declared by owner",
                ),
                ControlReadiness(ControlCode.REINFORCED_HUMAN_APPROVAL, ReadinessState.UNAVAILABLE),
                ControlReadiness(ControlCode.AUTOMATED_VALIDATION, ReadinessState.AVAILABLE),
            ),
        )
        self.assertEqual(original.evaluation, changed.evaluation)
        self.assertEqual(original.required_controls, changed.required_controls)
        self.assertEqual(original.effective_risk, changed.effective_risk)
        self.assertIs(
            changed.readiness_for(ControlCode.HUMAN_INTEGRATION_APPROVAL).state,
            ReadinessState.NOT_APPLICABLE,
        )
        self.assertIs(
            changed.readiness_for(ControlCode.REINFORCED_HUMAN_APPROVAL).state,
            ReadinessState.UNAVAILABLE,
        )
        self.assertIs(
            changed.readiness_for(ControlCode.INDEPENDENT_REVIEW).state, ReadinessState.UNKNOWN
        )
        self.assertNotEqual(original, changed)
        for justification in (None, "", " ", " padded", "\x00"):
            with self.subTest(justification=justification), self.assertRaises(ValueError):
                ControlReadiness(
                    ControlCode.INDEPENDENT_REVIEW, ReadinessState.NOT_APPLICABLE, justification
                )
        with self.assertRaises(ValueError):
            RiskAssessment(changed.evidence, (changed.readiness[0], changed.readiness[0]))
        with self.assertRaises(TypeError):
            RiskAssessment(changed.evidence, list(changed.readiness))

    def test_m10_same_projection_distinct_original_evidence_and_outcomes(self):
        credential = RiskAssessment(declared({CC: State.YES}))
        regulatory = RiskAssessment(declared({REG: State.YES}))
        self.assertEqual(credential.evaluation, regulatory.evaluation)
        self.assertEqual(hash(credential.evaluation), hash(regulatory.evaluation))
        self.assertNotEqual(credential, regulatory)
        self.assertNotEqual(credential.to_dict(), regulatory.to_dict())
        self.assertEqual(
            credential.confirmed_exceptional_hazards, (ExceptionalHazard.CREDENTIAL_COMPROMISE,)
        )
        self.assertEqual(
            regulatory.confirmed_exceptional_hazards,
            (ExceptionalHazard.CRITICAL_REGULATORY_VIOLATION,),
        )
        self.assertNotEqual(credential.required_controls, regulatory.required_controls)
        self.assertIn(ControlCode.SECRET_HANDLING_REVIEW, controls_by_code(credential))
        self.assertIn(ControlCode.INDEPENDENT_REGULATORY_VERIFICATION, controls_by_code(regulatory))
        self.assertEqual(replace(credential, evidence=regulatory.evidence), regulatory)

    def test_canonical_wire_round_trip_recomputes_and_detaches(self):
        result = RiskAssessment(
            declared({SF: State.YES, F: State.UNKNOWN, CC: State.UNKNOWN}),
            (
                ControlReadiness(ControlCode.INDEPENDENT_REVIEW, ReadinessState.UNKNOWN),
                ControlReadiness(ControlCode.AUTOMATED_VALIDATION, ReadinessState.AVAILABLE),
            ),
        )
        wire = result.to_dict()
        self.assertEqual(tuple(wire), ("risk_policy_version", "evidence", "readiness"))
        self.assertEqual(wire["readiness"][0]["control"], "AUTOMATED_VALIDATION")
        restored = RiskAssessment.from_dict(json.loads(json.dumps(wire)))
        self.assertEqual(restored, result)
        self.assertEqual(restored.to_dict(), wire)
        self.assertEqual(restored.required_controls, result.required_controls)
        self.assertEqual(restored.exceptional_hazards, result.exceptional_hazards)
        self.assertEqual(restored.evaluation.inferred_yes_facts, (F,))
        wire["evidence"]["facts"][F.value] = "NO"
        wire["readiness"][0]["state"] = "UNAVAILABLE"
        self.assertIs(result.evidence.facts[F], State.UNKNOWN)
        self.assertIs(
            restored.readiness_for(ControlCode.AUTOMATED_VALIDATION).state, ReadinessState.AVAILABLE
        )
        with self.assertRaises(InconsistentEvidenceError):
            RiskAssessment.from_dict(wire)

    def test_wire_rejects_injected_derivations_and_missing_fields(self):
        payload = RiskAssessment(declared({CC: State.YES})).to_dict()
        for key, value in (
            ("effective_risk", "LOW"),
            ("supervision_level", "S1"),
            ("confirmed_exceptional_hazards", []),
            ("exceptional_hazards", ["SYSTEMIC_IMPACT"]),
            ("required_controls", []),
            ("inferred_yes_facts", ["systemic_impact"]),
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                RiskAssessment.from_dict(payload | {key: value})
        for key in payload:
            with self.subTest(missing=key), self.assertRaises(ValueError):
                RiskAssessment.from_dict(
                    {name: value for name, value in payload.items() if name != key}
                )
        with self.assertRaises(ValueError):
            RiskAssessment.from_dict(payload | {"risk_policy_version": "2.0.0"})
        with self.assertRaises(TypeError):
            RiskAssessment.from_dict(payload | {"risk_policy_version": 1})
        with self.assertRaises(TypeError):
            RiskAssessment.from_dict(payload | {"readiness": ()})
        entry = {"control": "DIFF_INSPECTION", "state": "UNKNOWN", "justification": None}
        with self.assertRaises(ValueError):
            RiskAssessment.from_dict(payload | {"readiness": [entry | {"result": "PASS"}]})
        with self.assertRaises(TypeError):
            RiskAssessment.from_dict(
                payload | {"readiness": [entry | {"state": ReadinessState.UNKNOWN}]}
            )
        with self.assertRaises(ValueError):
            RiskAssessment.from_dict(payload | {"readiness": [entry | {"control": "OTHER"}]})
        with self.assertRaises(ValueError):
            RiskAssessment.from_dict(payload | {"readiness": [entry | {"state": "NOT_APPLICABLE"}]})
        with self.assertRaises(TypeError):
            RiskAssessment.from_dict(payload | {"readiness": [entry | {"justification": False}]})

    def test_constructor_has_immutable_inputs_and_rejects_output_injection(self):
        assessment = RiskAssessment(declared({CC: State.UNKNOWN}))
        with self.assertRaises(FrozenInstanceError):
            assessment.supervision_level = SupervisionLevel.S1
        with self.assertRaises(FrozenInstanceError):
            assessment.required_controls[0].reasons = ()
        with self.assertRaises(FrozenInstanceError):
            assessment.exceptional_hazards[0].condition.alternatives[
                0
            ].state = ConditionState.CONFIRMED
        with self.assertRaises(TypeError):
            assessment.evidence.facts[CC] = State.NO
        with self.assertRaises(TypeError):
            RiskAssessment(assessment.evidence, required_controls=())
        with self.assertRaises((ValueError, TypeError)):
            replace(assessment, exceptional_hazards=())
        with self.assertRaises((ValueError, TypeError)):
            replace(assessment, evaluation=RiskAssessment(declared()).evaluation)
        with self.assertRaises(TypeError):
            RiskAssessment(assessment.evaluation)

    def test_plain_wire_keys_and_canonical_readiness_order(self):
        class TextKey(StrEnum):
            EVIDENCE = "evidence"

        payload = RiskAssessment(declared()).to_dict()
        aliased = {
            TextKey.EVIDENCE if key == "evidence" else key: value for key, value in payload.items()
        }
        with self.assertRaises(TypeError):
            RiskAssessment.from_dict(aliased)
        a = ControlReadiness(ControlCode.DIFF_INSPECTION, ReadinessState.AVAILABLE)
        b = ControlReadiness(ControlCode.AUTOMATED_VALIDATION, ReadinessState.UNKNOWN)
        self.assertEqual(RiskAssessment(declared(), (a, b)), RiskAssessment(declared(), (b, a)))

    def test_extended_independent_oracle(self):
        groups = ORACLE_GROUPS + (
            ((REG, CC), ((("I1", "I4"), ("E1", "E4")), (("I1", "I3"), ("E1", "E4")))),
        )
        seen = set()
        count = compatible = 0
        for facts, bounds in groups:
            for values in product(tuple(State), repeat=len(facts)):
                for impact, exposure in bounds:
                    evidence = declared(zip(facts, values, strict=True), impact, exposure)
                    worlds = {world for world, _, _ in oracle_scenarios(evidence)}
                    seen.add(json.dumps(evidence.to_dict(), sort_keys=True))
                    count += 1
                    with self.subTest(values=values, facts=facts, impact=impact, exposure=exposure):
                        if not worlds:
                            with self.assertRaises(InconsistentEvidenceError):
                                RiskAssessment(evidence)
                            continue
                        compatible += 1
                        result = RiskAssessment(evidence)
                        self.assertEqual(
                            {
                                decision.code.value: decision.state.value
                                for decision in result.exceptional_hazards
                            },
                            {
                                code: reference_state(worlds, predicate)
                                for code, predicate in REFERENCE_HAZARDS
                            },
                        )
                        expected_additional = {}
                        for codes, predicate in REFERENCE_CONTROLS:
                            state = reference_state(worlds, predicate)
                            if state != "EXCLUDED":
                                expected_additional.update(dict.fromkeys(codes, state == "UNKNOWN"))
                        actual = {
                            row.code.value: row.conditional
                            for row in result.required_controls
                            if any(reason.condition is not None for reason in row.reasons)
                        }
                        self.assertEqual(actual, expected_additional)
        self.assertEqual(count, 3879)
        self.assertEqual(len(seen), 3769)
        self.assertEqual(compatible, 2059)

    def test_refinement_preserves_resolved_hazards_and_shrinks_possible_conditions(self):
        earlier = declared(
            {
                CC: State.UNKNOWN,
                REG: State.YES,
                SYS: State.UNKNOWN,
                SH: State.UNKNOWN,
                SF: State.NO,
                F: State.UNKNOWN,
                D: State.UNKNOWN,
                RA: State.UNKNOWN,
                CAP: State.UNKNOWN,
                RS: State.UNKNOWN,
            }
        )
        replacements = (
            {CC: State.NO, SYS: State.NO, RA: State.NO},
            {CC: State.YES, RA: State.YES},
            {SYS: State.YES, CAP: State.NO},
        )
        cases = [
            (earlier, replace(earlier, facts=dict(earlier.facts) | change))
            for change in replacements
        ]
        uncapped = declared({CC: State.UNKNOWN, REG: State.UNKNOWN})
        cases.append((uncapped, declared(dict(uncapped.facts), ("I1", "I3"), ("E1", "E3"))))
        narrowed = RiskAssessment(cases[-1][1])
        self.assertIn(
            ExceptionalHazard.CREDENTIAL_COMPROMISE, narrowed.excluded_exceptional_hazards
        )
        self.assertIs(narrowed.supervision_level, SupervisionLevel.S3)
        for original, refined in cases:
            self.assertLessEqual(oracle_scenarios(refined), oracle_scenarios(original))
            self.assertTrue(oracle_scenarios(refined))
            before, after = RiskAssessment(original), RiskAssessment(refined)
            self.assertLessEqual(
                set(before.confirmed_exceptional_hazards), set(after.confirmed_exceptional_hazards)
            )
            self.assertLessEqual(
                set(before.excluded_exceptional_hazards), set(after.excluded_exceptional_hazards)
            )
            self.assertLessEqual(
                set(after.unknown_exceptional_hazards), set(before.unknown_exceptional_hazards)
            )
            self.assertLessEqual(set(controls_by_code(after)), set(controls_by_code(before)))
            self.assertLessEqual(
                REFERENCE_RISK_ORDER.index(after.effective_risk.value),
                REFERENCE_RISK_ORDER.index(before.effective_risk.value),
            )

    def test_import_and_assessment_without_site_packages_or_side_effects(self):
        root = Path(__file__).resolve().parents[1]
        script = """
import sys
sys.path.insert(0, sys.argv[1])
def guard(event, args):
    if event in {'socket.connect', 'socket.bind', 'subprocess.Popen', 'os.system', 'os.chdir'}:
        raise AssertionError(event)
    if event == 'open' and args[2] & 3:
        raise AssertionError('write during import or assessment')
sys.addaudithook(guard)
from risk_assessment import RiskAssessment
from risk_evidence import *
evidence = RiskEvidence(
    ImpactBounds(Impact.I1, Impact.I4),
    ExposureBounds(Exposure.E1, Exposure.E4),
    dict.fromkeys(EvidenceFact, EvidenceState.UNKNOWN)
)
result = RiskAssessment(evidence)
assert 'site' not in sys.modules
assert all('site-packages' not in path for path in sys.path)
assert result.effective_risk.value == 'CRITICAL'
assert result.missing_evidence
assert RiskAssessment.from_dict(result.to_dict()) == result
"""
        with tempfile.TemporaryDirectory() as workspace:
            process = subprocess.run(
                [sys.executable, "-I", "-S", "-B", "-c", script, str(root)],
                cwd=workspace,
                capture_output=True,
                check=False,
                text=True,
                timeout=10,
            )
            self.assertEqual(process.returncode, 0, process.stderr)
            self.assertEqual(process.stdout, "")
            self.assertEqual(process.stderr, "")
            self.assertEqual(list(Path(workspace).iterdir()), [])
