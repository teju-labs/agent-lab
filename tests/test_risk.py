import os
import subprocess
import sys
import tempfile
import unittest
from dataclasses import FrozenInstanceError, replace
from itertools import product
from pathlib import Path

from risk import (
    EXPOSURE_ORDER,
    IMPACT_ORDER,
    RISK_MATRIX,
    RISK_ORDER,
    InconsistencyCode,
    InconsistentEvidenceError,
    RiskEvaluation,
    RiskLevel,
    assess_risk,
)
from risk_evidence import (
    EvidenceFact as Fact,
)
from risk_evidence import (
    EvidenceState as State,
)
from risk_evidence import (
    Exposure,
    ExposureBounds,
    Impact,
    ImpactBounds,
    RiskEvidence,
)

REFERENCE_MATRIX = (
    ("LOW", "LOW", "MODERATE", "MODERATE"),
    ("LOW", "MODERATE", "MODERATE", "HIGH"),
    ("MODERATE", "HIGH", "HIGH", "CRITICAL"),
    ("HIGH", "CRITICAL", "CRITICAL", "CRITICAL"),
)
REFERENCE_RISK_ORDER = ("LOW", "MODERATE", "HIGH", "CRITICAL")
REFERENCE_IMPACTS = ("I1", "I2", "I3", "I4")
REFERENCE_EXPOSURES = ("E1", "E2", "E3", "E4")

P = Fact.PERSISTENT_DATA_AFFECTED
DC = Fact.PERSISTENT_DATA_CORRUPTION
L = Fact.SILENT_DATA_LOSS
K = Fact.CRITICAL_RECORDS_AFFECTED
RD = Fact.DATA_RECOVERY_IMPOSSIBLE
SF = Fact.SEVERE_FINANCIAL_IMPACT
F = Fact.FINANCIAL_CONSEQUENCES
SYS = Fact.SYSTEMIC_IMPACT
SH = Fact.SHARED_DOWNSTREAM_CONSUMERS
RA = Fact.DESTRUCTIVE_ACTION_IRREVERSIBLE
D = Fact.DESTRUCTIVE_ACTION
RS = Fact.CAPABILITY_RECOVERY_IMPOSSIBLE
CAP = Fact.SEVERE_CAPABILITY_FAILURE
CC = Fact.CREDENTIAL_COMPROMISE
REG = Fact.CRITICAL_REGULATORY_VIOLATION
PR = Fact.PRODUCTION_EXPOSURE
X = Fact.EXTERNAL_SIDE_EFFECTS
PUB = Fact.PUBLIC_CONTRACT
CA = Fact.CREDENTIAL_ACCESS


def declared(facts=(), impact=("I1", "I4"), exposure=("E1", "E4"), default=State.NO):
    return RiskEvidence(
        ImpactBounds(*(Impact(level) for level in impact)),
        ExposureBounds(*(Exposure(level) for level in exposure)),
        dict.fromkeys(Fact, default) | dict(facts),
    )


def oracle_scenarios(evidence):
    """Enumerate complete Boolean worlds directly against the policy predicates."""
    required = frozenset(fact for fact, state in evidence.facts.items() if state is State.YES)
    unknown = tuple(fact for fact, state in evidence.facts.items() if state is State.UNKNOWN)
    i_low = REFERENCE_IMPACTS.index(evidence.impact_bounds.lower.value)
    i_high = REFERENCE_IMPACTS.index(evidence.impact_bounds.upper.value)
    e_low = REFERENCE_EXPOSURES.index(evidence.exposure_bounds.lower.value)
    e_high = REFERENCE_EXPOSURES.index(evidence.exposure_bounds.upper.value)
    scenarios = set()
    for values in product((False, True), repeat=len(unknown)):
        world = required.union(fact for fact, value in zip(unknown, values, strict=True) if value)
        if P not in world and (DC in world or L in world or K in world or RD in world):
            continue
        if (RA in world and D not in world) or (RS in world and CAP not in world):
            continue
        if (SF in world and F not in world) or (SYS in world and SH not in world):
            continue
        for i in range(i_low, i_high + 1):
            if i < 1 and (DC in world or F in world):
                continue
            if i < 2 and (L in world or SYS in world):
                continue
            if i < 3 and (
                CC in world
                or SF in world
                or REG in world
                or CAP in world
                or (K in world and RD in world and (DC in world or L in world))
            ):
                continue
            for e in range(e_low, e_high + 1):
                if e < 1 and (X in world or PR in world):
                    continue
                if e < 2 and SH in world:
                    continue
                scenarios.add((world, i, e))
    return scenarios


# Exhaust each group's ternary declarations across several bound windows.
ORACLE_GROUPS = (
    ((DC, L, K, RD, P), ((("I1", "I4"), ("E1", "E4")), (("I2", "I3"), ("E1", "E1")))),
    ((SF, F, CC), ((("I1", "I4"), ("E1", "E1")), (("I1", "I3"), ("E2", "E4")))),
    (
        (SYS, SH, PR, X),
        (
            (("I1", "I4"), ("E1", "E4")),
            (("I2", "I4"), ("E1", "E2")),
            (("I1", "I2"), ("E2", "E4")),
        ),
    ),
    ((RA, D, RS, CAP), ((("I1", "I4"), ("E1", "E4")), (("I1", "I3"), ("E1", "E4")))),
    (
        (SF, F, SYS, SH, RS, CAP),
        ((("I1", "I4"), ("E1", "E4")), (("I2", "I3"), ("E1", "E2"))),
    ),
    (
        (L, K, RD, P, PR, X),
        ((("I1", "I4"), ("E1", "E4")), (("I1", "I3"), ("E1", "E1"))),
    ),
)
ORACLE_SCENARIO_COUNT = 3861


class RiskTests(unittest.TestCase):
    def test_literal_matrix_explicit_orders_and_monotonicity(self):
        self.assertEqual(tuple(level.value for level in IMPACT_ORDER), REFERENCE_IMPACTS)
        self.assertEqual(tuple(level.value for level in EXPOSURE_ORDER), REFERENCE_EXPOSURES)
        self.assertEqual(tuple(level.value for level in RISK_ORDER), REFERENCE_RISK_ORDER)
        self.assertEqual(
            tuple(tuple(level.value for level in row) for row in RISK_MATRIX), REFERENCE_MATRIX
        )
        self.assertIsInstance(RISK_MATRIX, tuple)
        for row in RISK_MATRIX:
            self.assertIsInstance(row, tuple)
        for i, impact in enumerate(REFERENCE_IMPACTS):
            for e, exposure in enumerate(REFERENCE_EXPOSURES):
                with self.subTest(impact=impact, exposure=exposure):
                    result = assess_risk(
                        declared(impact=(impact, impact), exposure=(exposure, exposure))
                    )
                    self.assertEqual(result.feasible_cells, ((Impact(impact), Exposure(exposure)),))
                    rank = REFERENCE_RISK_ORDER.index(REFERENCE_MATRIX[i][e])
                    self.assertEqual(result.effective_risk.value, REFERENCE_RISK_ORDER[rank])
                    self.assertEqual(result.minimum_possible_risk, result.effective_risk)
                    if i:
                        self.assertGreaterEqual(
                            rank, REFERENCE_RISK_ORDER.index(REFERENCE_MATRIX[i - 1][e])
                        )
                    if e:
                        self.assertGreaterEqual(
                            rank, REFERENCE_RISK_ORDER.index(REFERENCE_MATRIX[i][e - 1])
                        )

    def test_risk_extrema_use_policy_order_instead_of_enum_text(self):
        result = assess_risk(declared(impact=("I1", "I4"), exposure=("E1", "E1")))
        self.assertIs(result.minimum_possible_risk, RiskLevel.LOW)
        self.assertIs(result.maximum_possible_risk, RiskLevel.HIGH)
        self.assertIs(result.effective_risk, RiskLevel.HIGH)

    def test_all_unknown_admits_all_cells_and_only_potential_critical(self):
        evidence = declared(default=State.UNKNOWN)
        result = assess_risk(evidence)
        expected = tuple(
            (Impact(i), Exposure(e)) for i in REFERENCE_IMPACTS for e in REFERENCE_EXPOSURES
        )
        self.assertEqual(result.feasible_cells, expected)
        self.assertEqual(result.impact_bounds, evidence.impact_bounds)
        self.assertEqual(result.exposure_bounds, evidence.exposure_bounds)
        self.assertIs(result.minimum_possible_risk, RiskLevel.LOW)
        self.assertIs(result.maximum_possible_risk, RiskLevel.CRITICAL)
        self.assertIs(result.effective_risk, RiskLevel.CRITICAL)
        self.assertTrue(result.uncertainty_expanded_risk_range)
        self.assertFalse(result.confirmed_critical)
        self.assertTrue(result.potentially_critical)
        self.assertEqual(result.declared_unknown_facts, tuple(Fact))
        self.assertEqual(result.inferred_yes_facts, ())

    def test_bounded_result_and_irrelevant_unknown_fact(self):
        evidence = declared({CA: State.UNKNOWN}, ("I1", "I2"), ("E1", "E1"))
        result = assess_risk(evidence)
        self.assertEqual(result.impact_bounds, ImpactBounds(Impact.I1, Impact.I2))
        self.assertEqual(result.exposure_bounds, ExposureBounds(Exposure.E1, Exposure.E1))
        self.assertEqual(len(result.feasible_cells), 2)
        self.assertIs(result.effective_risk, RiskLevel.LOW)
        self.assertFalse(result.uncertainty_expanded_risk_range)
        self.assertFalse(result.confirmed_critical)
        self.assertFalse(result.potentially_critical)
        self.assertEqual(result.declared_unknown_facts, (CA,))
        fixed = assess_risk(replace(evidence, facts=dict(evidence.facts) | {CA: State.YES}))
        self.assertEqual(fixed.feasible_cells, result.feasible_cells)

    def test_confirmed_critical_with_unknown_facts_and_binding_lower_limits(self):
        evidence = declared(impact=("I4", "I4"), exposure=("E2", "E3"), default=State.UNKNOWN)
        result = assess_risk(evidence)
        self.assertEqual(
            result.feasible_cells, ((Impact.I4, Exposure.E2), (Impact.I4, Exposure.E3))
        )
        self.assertEqual(result.impact_bounds, evidence.impact_bounds)
        self.assertEqual(result.exposure_bounds, evidence.exposure_bounds)
        self.assertTrue(result.confirmed_critical)
        self.assertFalse(result.potentially_critical)
        self.assertFalse(result.uncertainty_expanded_risk_range)
        self.assertIs(result.minimum_possible_risk, RiskLevel.CRITICAL)

    def test_floors_individually_and_when_combined(self):
        for facts, minimum_impact, minimum_exposure in (
            ((P,), "I1", "E1"),
            ((DC, P), "I2", "E1"),
            ((F,), "I2", "E1"),
            ((L, P), "I3", "E1"),
            ((SYS, SH), "I3", "E3"),
            ((CC,), "I4", "E1"),
            ((SF, F), "I4", "E1"),
            ((REG,), "I4", "E1"),
            ((CAP,), "I4", "E1"),
            ((K, RD, P), "I1", "E1"),
            ((K, RD, DC, P), "I4", "E1"),
            ((K, RD, L, P), "I4", "E1"),
            ((K, DC, P), "I2", "E1"),
            ((RD, L, P), "I3", "E1"),
            ((X,), "I1", "E2"),
            ((PR,), "I1", "E2"),
            ((SH,), "I1", "E3"),
            ((PUB,), "I1", "E1"),
            ((PUB, SH), "I1", "E3"),
            ((RA, D), "I1", "E1"),
            ((DC, P, F, PR, X), "I2", "E2"),
            ((DC, P, SYS, SH, CC, X), "I4", "E3"),
        ):
            with self.subTest(facts=facts):
                result = assess_risk(declared(dict.fromkeys(facts, State.YES)))
                self.assertEqual(
                    (result.impact_floor.value, result.exposure_floor.value),
                    (minimum_impact, minimum_exposure),
                )
                self.assertEqual(result.impact_bounds.lower.value, minimum_impact)
                self.assertEqual(result.exposure_bounds.lower.value, minimum_exposure)

    def test_every_implication_preserves_declared_unknowns_and_reports_conflicts(self):
        for source, target in (
            (DC, P),
            (L, P),
            (K, P),
            (RD, P),
            (RA, D),
            (RS, CAP),
            (SF, F),
            (SYS, SH),
        ):
            with self.subTest(source=source, target=target):
                evidence = declared({source: State.YES, target: State.UNKNOWN})
                original = evidence.to_dict()
                result = assess_risk(evidence)
                self.assertEqual(result.inferred_yes_facts, (target,))
                self.assertEqual(evidence.to_dict(), original)
                self.assertIs(evidence.facts[target], State.UNKNOWN)
                affirmed = declared({source: State.YES, target: State.YES})
                self.assertEqual(assess_risk(affirmed).inferred_yes_facts, ())
                with self.assertRaises(InconsistentEvidenceError) as caught:
                    assess_risk(declared({source: State.YES}))
                (issue,) = caught.exception.issues
                self.assertIs(issue.code, InconsistencyCode.EVIDENCE_CONFLICT)
                self.assertEqual(issue.fields, (f"facts.{source.value}", f"facts.{target.value}"))

    def test_induced_floors_conflict_with_tight_upper_bounds(self):
        for fact, inferred, bounds, bound_field, code in (
            (
                RS,
                CAP,
                {"impact": ("I1", "I3")},
                "impact_bounds.upper",
                InconsistencyCode.IMPACT_FLOOR_EXCEEDS_BOUND,
            ),
            (
                SYS,
                SH,
                {"exposure": ("E1", "E2")},
                "exposure_bounds.upper",
                InconsistencyCode.EXPOSURE_FLOOR_EXCEEDS_BOUND,
            ),
        ):
            with self.subTest(fact=fact), self.assertRaises(InconsistentEvidenceError) as caught:
                assess_risk(declared({fact: State.YES, inferred: State.UNKNOWN}, **bounds))
            (issue,) = caught.exception.issues
            self.assertIs(issue.code, code)
            self.assertEqual(issue.fields, (bound_field, f"facts.{inferred.value}"))

    def test_simultaneous_issues_are_complete_and_ordered(self):
        facts = {DC: State.YES, L: State.YES, SYS: State.YES, CC: State.YES, REG: State.YES}
        evidence = declared(facts, ("I1", "I3"), ("E1", "E2"))
        with self.assertRaises(InconsistentEvidenceError) as caught:
            assess_risk(evidence)
        self.assertEqual(
            tuple((issue.code.value, issue.fields) for issue in caught.exception.issues),
            (
                (
                    "EVIDENCE_CONFLICT",
                    ("facts.persistent_data_corruption", "facts.persistent_data_affected"),
                ),
                ("EVIDENCE_CONFLICT", ("facts.silent_data_loss", "facts.persistent_data_affected")),
                (
                    "EVIDENCE_CONFLICT",
                    ("facts.systemic_impact", "facts.shared_downstream_consumers"),
                ),
                (
                    "IMPACT_FLOOR_EXCEEDS_BOUND",
                    (
                        "impact_bounds.upper",
                        "facts.credential_compromise",
                        "facts.critical_regulatory_violation",
                    ),
                ),
                (
                    "EXPOSURE_FLOOR_EXCEEDS_BOUND",
                    ("exposure_bounds.upper", "facts.shared_downstream_consumers"),
                ),
            ),
        )
        reversed_evidence = replace(evidence, facts=dict(reversed(tuple(evidence.facts.items()))))
        with self.assertRaises(InconsistentEvidenceError) as reordered:
            assess_risk(reversed_evidence)
        self.assertEqual(reordered.exception.issues, caught.exception.issues)
        self.assertEqual(str(reordered.exception), str(caught.exception))

    def test_result_is_immutable_and_deterministic(self):
        facts = {RD: State.YES, P: State.UNKNOWN, SF: State.YES, F: State.UNKNOWN}
        original = declared(facts)
        result = assess_risk(original)
        self.assertEqual(result.risk_policy_version, "1.0.0")
        self.assertEqual(result.inferred_yes_facts, (P, F))
        self.assertEqual(result, assess_risk(original))
        self.assertEqual(result, assess_risk(declared(dict(reversed(tuple(facts.items()))))))
        self.assertEqual(hash(result), hash(assess_risk(original)))
        with self.assertRaises(FrozenInstanceError):
            result.impact_floor = Impact.I1
        with self.assertRaises(TypeError):
            result.feasible_cells[0][0] = Impact.I1
        with self.assertRaises(TypeError):
            result.inferred_yes_facts[0] = DC

    def test_structural_errors_remain_separate(self):
        with self.assertRaises(TypeError):
            assess_risk({})
        with self.assertRaises(ValueError) as caught:
            declared(impact=("I4", "I1"))
        self.assertNotIsInstance(caught.exception, InconsistentEvidenceError)

    def test_result_rejects_internally_inconsistent_construction(self):
        result = assess_risk(declared({CA: State.UNKNOWN}))
        for fields in (
            {"feasible_cells": ()},
            {"impact_floor": Impact.I4},
            {"exposure_floor": Exposure.E3},
            {"feasible_cells": result.feasible_cells[1:]},
            {"feasible_cells": tuple(reversed(result.feasible_cells))},
            {"inferred_yes_facts": (CC,)},
            {"declared_unknown_facts": (CA, CA)},
            {"feasible_cells": (("I1", "E1"),)},
            {"impact_floor": "I1"},
        ):
            with self.subTest(fields=fields):
                with self.assertRaises((TypeError, ValueError)):
                    replace(result, **fields)
                with self.assertRaises(TypeError):
                    RiskEvaluation(result.evidence, **fields)

    def assert_rejects_injected_inference(self, fact):
        evidence = declared(impact=("I1", "I1"), exposure=("E1", "E1"), default=State.UNKNOWN)
        result = assess_risk(evidence)
        self.assertIs(result.effective_risk, RiskLevel.LOW)
        self.assertEqual(result.inferred_yes_facts, ())
        with self.assertRaisesRegex((TypeError, ValueError), "inferred_yes_facts"):
            replace(result, inferred_yes_facts=(fact,))
        with self.assertRaisesRegex(TypeError, "inferred_yes_facts"):
            RiskEvaluation(evidence, inferred_yes_facts=(fact,))

    def test_cannot_inject_credential_compromise_as_an_inference(self):
        self.assert_rejects_injected_inference(CC)

    def test_cannot_inject_financial_consequences_at_impact_i1(self):
        self.assert_rejects_injected_inference(F)

    def test_cannot_inject_shared_consumers_at_exposure_e1(self):
        self.assert_rejects_injected_inference(SH)

    def test_reconstruction_uses_confirmed_antecedent_and_its_stronger_floor(self):
        evidence = declared({SF: State.YES, F: State.UNKNOWN}, ("I1", "I4"), ("E1", "E1"))
        result = RiskEvaluation(evidence)
        self.assertIs(result.evidence, evidence)
        self.assertIs(evidence.facts[F], State.UNKNOWN)
        self.assertEqual(result, assess_risk(evidence))
        self.assertEqual(result, replace(result))
        self.assertEqual(result.inferred_yes_facts, (F,))
        self.assertEqual(result.feasible_cells, ((Impact.I4, Exposure.E1),))
        self.assertIs(result.impact_floor, Impact.I4)
        self.assertIs(result.effective_risk, RiskLevel.HIGH)

        # A floor of I2 would accommodate the consequent alone, but not its confirmed source.
        narrow = replace(evidence, impact_bounds=ImpactBounds(Impact.I2, Impact.I3))
        for evaluate in (RiskEvaluation, assess_risk, lambda item: replace(result, evidence=item)):
            with self.assertRaises(InconsistentEvidenceError) as caught:
                evaluate(narrow)
            (issue,) = caught.exception.issues
            self.assertIs(issue.code, InconsistencyCode.IMPACT_FLOOR_EXCEEDS_BOUND)
            self.assertEqual(issue.fields, ("impact_bounds.upper", "facts.severe_financial_impact"))

        # Even at a compatible cell an unknown antecedent cannot supply the inference.
        unsupported = declared({SF: State.UNKNOWN, F: State.UNKNOWN}, ("I4", "I4"), ("E1", "E1"))
        reconstructed = replace(result, evidence=unsupported)
        self.assertEqual(reconstructed, assess_risk(unsupported))
        self.assertEqual(reconstructed.feasible_cells, result.feasible_cells)
        self.assertEqual(reconstructed.inferred_yes_facts, ())
        self.assertIs(reconstructed.impact_floor, Impact.I1)

    def assert_matches_oracle(self, evidence, scenarios):
        if not scenarios:
            with self.assertRaises(InconsistentEvidenceError):
                assess_risk(evidence)
            return
        result = assess_risk(evidence)
        projected = {(i, e) for _, i, e in scenarios}
        cells = tuple(
            (Impact(REFERENCE_IMPACTS[i]), Exposure(REFERENCE_EXPOSURES[e]))
            for i, e in sorted(projected)
        )
        risks = [REFERENCE_RISK_ORDER.index(REFERENCE_MATRIX[i][e]) for i, e in projected]
        impact_min, impact_max = min(i for i, _ in projected), max(i for i, _ in projected)
        exposure_min, exposure_max = min(e for _, e in projected), max(e for _, e in projected)
        self.assertEqual(result.feasible_cells, cells)
        self.assertEqual(
            result.impact_bounds.to_dict(),
            {"lower": REFERENCE_IMPACTS[impact_min], "upper": REFERENCE_IMPACTS[impact_max]},
        )
        self.assertEqual(
            result.exposure_bounds.to_dict(),
            {
                "lower": REFERENCE_EXPOSURES[exposure_min],
                "upper": REFERENCE_EXPOSURES[exposure_max],
            },
        )
        self.assertEqual(result.minimum_possible_risk.value, REFERENCE_RISK_ORDER[min(risks)])
        self.assertEqual(result.maximum_possible_risk.value, REFERENCE_RISK_ORDER[max(risks)])
        self.assertEqual(result.effective_risk.value, REFERENCE_RISK_ORDER[max(risks)])

    def test_independent_boolean_oracle(self):
        count = 0
        for facts, bounds in ORACLE_GROUPS:
            for values in product((State.NO, State.YES, State.UNKNOWN), repeat=len(facts)):
                for impact, exposure in bounds:
                    evidence = declared(zip(facts, values, strict=True), impact, exposure)
                    with self.subTest(facts=facts, values=values, impact=impact, exposure=exposure):
                        self.assert_matches_oracle(evidence, oracle_scenarios(evidence))
                    count += 1
        self.assertEqual(count, ORACLE_SCENARIO_COUNT)

    def test_refinement_preserves_scenario_inclusion_and_narrows_risk(self):
        evidence = declared(dict.fromkeys((L, K, RD, P, SYS, SH, CC), State.UNKNOWN))
        steps = (
            (evidence, replace(evidence, facts=dict(evidence.facts) | {CC: State.NO})),
            (evidence, replace(evidence, facts=dict(evidence.facts) | {SYS: State.YES})),
            (evidence, replace(evidence, impact_bounds=ImpactBounds(Impact.I2, Impact.I3))),
            (evidence, replace(evidence, exposure_bounds=ExposureBounds(Exposure.E2, Exposure.E2))),
            (
                evidence,
                declared(
                    dict(evidence.facts) | {L: State.YES, P: State.YES, CC: State.NO, K: State.NO},
                    ("I2", "I3"),
                    ("E2", "E3"),
                ),
            ),
        )
        for earlier, refined in steps:
            with self.subTest(refined=refined.to_dict()):
                prior_worlds, new_worlds = oracle_scenarios(earlier), oracle_scenarios(refined)
                self.assertTrue(new_worlds)
                self.assertLessEqual(new_worlds, prior_worlds)
                self.assert_matches_oracle(earlier, prior_worlds)
                self.assert_matches_oracle(refined, new_worlds)
                before, after = assess_risk(earlier), assess_risk(refined)
                self.assertLessEqual(set(after.feasible_cells), set(before.feasible_cells))
                self.assertGreaterEqual(
                    REFERENCE_RISK_ORDER.index(after.minimum_possible_risk.value),
                    REFERENCE_RISK_ORDER.index(before.minimum_possible_risk.value),
                )
                self.assertLessEqual(
                    REFERENCE_RISK_ORDER.index(after.maximum_possible_risk.value),
                    REFERENCE_RISK_ORDER.index(before.maximum_possible_risk.value),
                )

    def test_correcting_a_declared_fact_can_expand_scenarios(self):
        stated = declared({CC: State.YES})
        corrected = declared({CC: State.NO})
        self.assertFalse(oracle_scenarios(corrected) <= oracle_scenarios(stated))
        self.assertGreater(
            len(assess_risk(corrected).feasible_cells), len(assess_risk(stated).feasible_cells)
        )

    def test_import_without_site_packages_or_io_side_effects(self):
        root = Path(__file__).resolve().parents[1]
        script = """
import sys
sys.path.insert(0, sys.argv[1])

forbidden = {'socket.connect', 'socket.bind', 'subprocess.Popen', 'os.system', 'os.chdir'}

def guard(event, args):
    if event in forbidden:
        raise AssertionError(event)
    if event == 'open':
        _, _, flags = args
        if flags & 3:
            raise AssertionError('write during import')

sys.addaudithook(guard)
import risk
assert risk.RISK_POLICY_VERSION == '1.0.0'
assert 'site' not in sys.modules
assert all('site-packages' not in path for path in sys.path)
"""
        with tempfile.TemporaryDirectory() as workspace:
            result = subprocess.run(
                [sys.executable, "-I", "-S", "-B", "-c", script, os.fspath(root)],
                cwd=workspace,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, "")
            self.assertEqual(result.stderr, "")
            self.assertEqual(list(Path(workspace).iterdir()), [])


if __name__ == "__main__":
    unittest.main()
