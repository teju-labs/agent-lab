import json
import unittest
from dataclasses import FrozenInstanceError, replace
from enum import StrEnum
from types import MappingProxyType

from risk_evidence import (
    EvidenceFact,
    EvidenceState,
    Exposure,
    ExposureBounds,
    Impact,
    ImpactBounds,
    RiskEvidence,
)

UNKNOWN_FACTS = {
    "persistent_data_affected": "UNKNOWN",
    "persistent_data_corruption": "UNKNOWN",
    "silent_data_loss": "UNKNOWN",
    "critical_records_affected": "UNKNOWN",
    "financial_consequences": "UNKNOWN",
    "severe_financial_impact": "UNKNOWN",
    "credential_compromise": "UNKNOWN",
    "critical_regulatory_violation": "UNKNOWN",
    "severe_capability_failure": "UNKNOWN",
    "data_recovery_impossible": "UNKNOWN",
    "destructive_action": "UNKNOWN",
    "destructive_action_irreversible": "UNKNOWN",
    "capability_recovery_impossible": "UNKNOWN",
    "external_side_effects": "UNKNOWN",
    "production_exposure": "UNKNOWN",
    "public_contract": "UNKNOWN",
    "shared_downstream_consumers": "UNKNOWN",
    "systemic_impact": "UNKNOWN",
    "credential_access": "UNKNOWN",
}
UNKNOWN_PAYLOAD = {
    "impact_bounds": {"lower": "I1", "upper": "I4"},
    "exposure_bounds": {"lower": "E1", "upper": "E4"},
    "facts": UNKNOWN_FACTS,
}


class EqualText(StrEnum):
    NO = "NO"
    I1 = "I1"
    FACT = "silent_data_loss"


class RiskEvidenceTests(unittest.TestCase):
    def test_canonical_enum_values(self):
        expectations = (
            (EvidenceState, ("YES", "NO", "UNKNOWN")),
            (Impact, ("I1", "I2", "I3", "I4")),
            (Exposure, ("E1", "E2", "E3", "E4")),
            (EvidenceFact, tuple(UNKNOWN_FACTS)),
        )
        for enum, expected in expectations:
            with self.subTest(enum=enum):
                self.assertTrue(issubclass(enum, StrEnum))
                self.assertEqual(tuple(member.value for member in enum), expected)
                self.assertEqual(len(enum.__members__), len(expected))

    def test_all_unknown_with_full_bounds(self):
        evidence = RiskEvidence.from_dict(UNKNOWN_PAYLOAD)
        self.assertEqual(evidence.impact_bounds, ImpactBounds(Impact.I1, Impact.I4))
        self.assertEqual(evidence.exposure_bounds, ExposureBounds(Exposure.E1, Exposure.E4))
        self.assertEqual(set(evidence.facts.values()), {EvidenceState.UNKNOWN})
        self.assertEqual(evidence.to_dict(), UNKNOWN_PAYLOAD)
        self.assertEqual(
            RiskEvidence.from_dict(json.loads(json.dumps(evidence.to_dict()))), evidence
        )

    def test_partial_and_point_bounds_preserve_explicit_facts(self):
        payload = {
            "impact_bounds": {"lower": "I2", "upper": "I3"},
            "exposure_bounds": {"lower": "E3", "upper": "E3"},
            "facts": UNKNOWN_FACTS | {"silent_data_loss": "YES", "credential_compromise": "NO"},
        }
        evidence = RiskEvidence.from_dict(payload)
        self.assertEqual(evidence.impact_bounds, ImpactBounds(Impact.I2, Impact.I3))
        self.assertEqual(evidence.exposure_bounds, ExposureBounds(Exposure.E3, Exposure.E3))
        self.assertIs(evidence.facts[EvidenceFact.SILENT_DATA_LOSS], EvidenceState.YES)
        self.assertIs(evidence.facts[EvidenceFact.CREDENTIAL_COMPROMISE], EvidenceState.NO)
        self.assertEqual(evidence.to_dict(), payload)
        self.assertEqual(
            ExposureBounds.from_dict({"lower": "E2", "upper": "E4"}),
            ExposureBounds(Exposure.E2, Exposure.E4),
        )
        self.assertEqual(
            ImpactBounds.from_dict({"lower": "I1", "upper": "I1"}),
            ImpactBounds(Impact.I1, Impact.I1),
        )

    def test_semantic_conflict_is_structurally_representable(self):
        payload = UNKNOWN_PAYLOAD | {
            "impact_bounds": {"lower": "I1", "upper": "I1"},
            "facts": UNKNOWN_FACTS
            | {
                "persistent_data_affected": "NO",
                "silent_data_loss": "YES",
                "credential_compromise": "YES",
            },
        }
        self.assertEqual(RiskEvidence.from_dict(payload).to_dict(), payload)

    def test_direct_bounds_require_typed_ordered_endpoints(self):
        for kind, member, wrong_type, later in (
            (ImpactBounds, Impact.I1, Exposure.E1, Impact.I2),
            (ExposureBounds, Exposure.E1, Impact.I1, Exposure.E2),
        ):
            with self.subTest(kind=kind):
                for bad in (member.value, wrong_type, None, 1, True):
                    with self.subTest(bad=bad), self.assertRaises(TypeError):
                        kind(bad, later)
                    with self.subTest(bad=bad), self.assertRaises(TypeError):
                        kind(member, bad)
                with self.assertRaises(ValueError):
                    kind(later, member)
        self.assertEqual(Impact.I1, EqualText.I1)
        with self.assertRaises(TypeError):
            ImpactBounds(EqualText.I1, Impact.I4)

    def test_bound_payload_rejects_invalid_shape_types_and_values(self):
        for kind, low, high, wrong_axis in (
            (ImpactBounds, "I1", "I4", "E1"),
            (ExposureBounds, "E1", "E4", "I1"),
        ):
            with self.subTest(kind=kind):
                valid = {"lower": low, "upper": high}
                for bad in (None, [low, high], {"lower": None, "upper": high}, valid | {1: low}):
                    with self.subTest(bad=bad), self.assertRaises(TypeError):
                        kind.from_dict(bad)
                for bad in (
                    {"lower": low},
                    valid | {"units": "ordinal"},
                    valid | {"lower": wrong_axis},
                    valid | {"upper": high.lower()},
                    valid | {"lower": " " + low},
                    {"lower": high, "upper": low},
                ):
                    with self.subTest(bad=bad), self.assertRaises(ValueError):
                        kind.from_dict(bad)

    def test_evidence_payload_requires_exact_structure_and_explicit_states(self):
        for missing in UNKNOWN_PAYLOAD:
            payload = {key: value for key, value in UNKNOWN_PAYLOAD.items() if key != missing}
            with self.subTest(missing=missing), self.assertRaisesRegex(ValueError, missing):
                RiskEvidence.from_dict(payload)
        for bad in (None, [], UNKNOWN_PAYLOAD | {"facts": None}, UNKNOWN_PAYLOAD | {1: "extra"}):
            with self.subTest(bad=bad), self.assertRaises(TypeError):
                RiskEvidence.from_dict(bad)
        with self.assertRaisesRegex(ValueError, "attempts"):
            RiskEvidence.from_dict(UNKNOWN_PAYLOAD | {"attempts": 1})
        with self.assertRaisesRegex(ValueError, "silent_data_loss"):
            RiskEvidence.from_dict(
                UNKNOWN_PAYLOAD
                | {
                    "facts": {
                        key: value
                        for key, value in UNKNOWN_FACTS.items()
                        if key != "silent_data_loss"
                    }
                }
            )
        with self.assertRaisesRegex(ValueError, "unexpected"):
            RiskEvidence.from_dict(
                UNKNOWN_PAYLOAD | {"facts": UNKNOWN_FACTS | {"unexpected": "NO"}}
            )
        for bad in (None, True, 0, EvidenceState.NO, EqualText.NO):
            with self.subTest(bad=bad), self.assertRaisesRegex(TypeError, "silent_data_loss"):
                RiskEvidence.from_dict(
                    UNKNOWN_PAYLOAD | {"facts": UNKNOWN_FACTS | {"silent_data_loss": bad}}
                )
        for bad in ("no", " UNKNOWN", "maybe", ""):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "silent_data_loss"):
                RiskEvidence.from_dict(
                    UNKNOWN_PAYLOAD | {"facts": UNKNOWN_FACTS | {"silent_data_loss": bad}}
                )

    def test_constructor_rejects_equal_text_keys_states_and_wrong_bounds(self):
        valid = RiskEvidence.from_dict(UNKNOWN_PAYLOAD)
        fact = EvidenceFact.SILENT_DATA_LOSS
        facts = dict(valid.facts)
        del facts[fact]
        self.assertEqual(fact, EqualText.FACT)
        for key in (fact.value, EqualText.FACT):
            with self.subTest(key=key), self.assertRaisesRegex(TypeError, "keys"):
                replace(valid, facts=facts | {key: EvidenceState.NO})
        self.assertEqual(EvidenceState.NO, EqualText.NO)
        for value in ("NO", EqualText.NO, False, None):
            with self.subTest(value=value), self.assertRaisesRegex(TypeError, "silent_data_loss"):
                replace(valid, facts=facts | {fact: value})
        with self.assertRaisesRegex(ValueError, "silent_data_loss"):
            replace(valid, facts=facts)
        with self.assertRaisesRegex(TypeError, "impact_bounds"):
            replace(valid, impact_bounds=valid.exposure_bounds)
        with self.assertRaisesRegex(TypeError, "exposure_bounds"):
            replace(valid, exposure_bounds=valid.impact_bounds)
        with self.assertRaisesRegex(TypeError, "facts"):
            replace(valid, facts=list(valid.facts.items()))

    def test_mapping_snapshot_and_serialization_order(self):
        reversed_facts = dict(reversed(UNKNOWN_FACTS.items()))
        from_payload = RiskEvidence.from_dict(
            MappingProxyType(UNKNOWN_PAYLOAD | {"facts": reversed_facts})
        )
        self.assertEqual(tuple(from_payload.to_dict()["facts"]), tuple(UNKNOWN_FACTS))
        reversed_facts["silent_data_loss"] = "YES"

        typed_facts = dict(from_payload.facts)
        direct = RiskEvidence(from_payload.impact_bounds, from_payload.exposure_bounds, typed_facts)
        typed_facts[EvidenceFact.SILENT_DATA_LOSS] = EvidenceState.YES
        output = direct.to_dict()
        output["facts"]["silent_data_loss"] = "NO"
        output["impact_bounds"]["lower"] = "I4"
        with self.assertRaises(TypeError):
            direct.facts[EvidenceFact.SILENT_DATA_LOSS] = EvidenceState.YES
        with self.assertRaises(FrozenInstanceError):
            direct.impact_bounds.lower = Impact.I4
        with self.assertRaises(FrozenInstanceError):
            direct.exposure_bounds.upper = Exposure.E1
        with self.assertRaises(FrozenInstanceError):
            direct.facts = {}
        self.assertFalse(hasattr(direct, "__dict__"))
        self.assertEqual(direct, from_payload)
        self.assertEqual(direct.to_dict(), UNKNOWN_PAYLOAD)
