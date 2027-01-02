import json
import subprocess
import sys
import unittest
from dataclasses import FrozenInstanceError, fields, replace
from enum import StrEnum
from pathlib import Path
from types import MappingProxyType

from risk_evidence import EvidenceFact, EvidenceState, Exposure, Impact, RiskEvidence
from task_spec import TASK_CONTRACT_VERSION, TaskSpec
from taxonomy import Complexity, Domain, Language, Operation, Scope, TaskClassification

TASK_PAYLOAD = {
    "task_contract_version": "1.0.0",
    "task_id": "demo.01",
    "objective": "Document the specified release process.",
    "classification": {
        "taxonomy_version": "1.0.0",
        "domain": "software_engineering",
        "language": "not_applicable",
        "operation": "documentation",
        "complexity": "low",
        "scope": "project",
    },
    "allowed_paths": ["docs/release guide.md", "docs/reference"],
    "invariants": ["Preserve the release steps.", "Preserve the order."],
    "acceptance_criteria": ["Cover each step of the checklist.", "Use the supplied terms."],
    "risk_evidence": {
        "impact_bounds": {"lower": "I1", "upper": "I2"},
        "exposure_bounds": {"lower": "E1", "upper": "E1"},
        "facts": {
            "persistent_data_affected": "NO",
            "persistent_data_corruption": "NO",
            "silent_data_loss": "NO",
            "critical_records_affected": "NO",
            "financial_consequences": "NO",
            "severe_financial_impact": "NO",
            "credential_compromise": "NO",
            "critical_regulatory_violation": "NO",
            "severe_capability_failure": "NO",
            "data_recovery_impossible": "NO",
            "destructive_action": "NO",
            "destructive_action_irreversible": "NO",
            "capability_recovery_impossible": "NO",
            "external_side_effects": "NO",
            "production_exposure": "NO",
            "public_contract": "UNKNOWN",
            "shared_downstream_consumers": "NO",
            "systemic_impact": "NO",
            "credential_access": "NO",
        },
    },
}


class EqualText(StrEnum):
    TASK_ID = "demo.01"
    VERSION = "1.0.0"
    PATH = "docs/reference"


class TaskSpecTests(unittest.TestCase):
    def setUp(self):
        self.spec = TaskSpec.from_dict(TASK_PAYLOAD)

    def test_literal_contract_and_composed_taxonomy(self):
        self.assertEqual(TASK_CONTRACT_VERSION, "1.0.0")
        self.assertEqual(
            tuple(field.name for field in fields(TaskSpec)),
            (
                "task_id",
                "objective",
                "classification",
                "allowed_paths",
                "invariants",
                "acceptance_criteria",
                "risk_evidence",
            ),
        )
        classification = TaskClassification(
            Domain.SOFTWARE_ENGINEERING,
            Language.NOT_APPLICABLE,
            Operation.DOCUMENTATION,
            Complexity.LOW,
            Scope.PROJECT,
        )
        self.assertIs(type(self.spec.classification), TaskClassification)
        self.assertEqual(self.spec.classification, classification)
        self.assertIs(type(self.spec.risk_evidence), RiskEvidence)
        self.assertIs(self.spec.risk_evidence.impact_bounds.upper, Impact.I2)
        self.assertIs(self.spec.risk_evidence.exposure_bounds.upper, Exposure.E1)
        self.assertIs(
            self.spec.risk_evidence.facts[EvidenceFact.PUBLIC_CONTRACT], EvidenceState.UNKNOWN
        )
        self.assertIs(
            replace(self.spec, classification=classification).classification, classification
        )
        self.assertEqual(self.spec.to_dict(), TASK_PAYLOAD)
        self.assertEqual(
            TaskSpec.from_dict(json.loads(json.dumps(self.spec.to_dict()))),
            self.spec,
        )

    def test_structural_equality_and_detachment(self):
        source = json.loads(json.dumps(TASK_PAYLOAD))
        spec = TaskSpec.from_dict(MappingProxyType(source))
        source["classification"]["scope"] = "unknown"
        source["risk_evidence"]["facts"]["public_contract"] = "YES"
        source["allowed_paths"].clear()

        exported = spec.to_dict()
        exported["invariants"].clear()
        exported["classification"]["language"] = "other"
        exported["risk_evidence"]["facts"]["public_contract"] = "NO"
        with self.assertRaises(FrozenInstanceError):
            spec.objective = "Different"
        with self.assertRaises(FrozenInstanceError):
            spec.classification.scope = Scope.UNKNOWN
        with self.assertRaises(TypeError):
            spec.allowed_paths[0] = "changed"
        self.assertFalse(hasattr(spec, "__dict__"))
        self.assertEqual(spec, self.spec)
        self.assertNotEqual(replace(spec, task_id="demo.02"), self.spec)
        self.assertEqual(spec.to_dict(), TASK_PAYLOAD)
        self.assertEqual(
            json.dumps(spec.to_dict()),
            json.dumps(TaskSpec.from_dict(dict(reversed(TASK_PAYLOAD.items()))).to_dict()),
        )

    def test_required_fields_and_forbidden_execution_data(self):
        for field in TASK_PAYLOAD:
            payload = {name: value for name, value in TASK_PAYLOAD.items() if name != field}
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, field):
                TaskSpec.from_dict(payload)
        for field in ("attempt_id", "model", "result", "tokens", "elapsed_time", "authorization"):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, field):
                TaskSpec.from_dict(TASK_PAYLOAD | {field: None})

    def test_wrong_types_and_versions(self):
        for payload in (None, "{}", [], TASK_PAYLOAD | {1: "invalid"}):
            with self.subTest(payload=payload), self.assertRaises(TypeError):
                TaskSpec.from_dict(payload)
        for field in (
            "task_contract_version",
            "task_id",
            "objective",
            "classification",
            "risk_evidence",
        ):
            with self.subTest(field=field), self.assertRaisesRegex(TypeError, field):
                TaskSpec.from_dict(TASK_PAYLOAD | {field: None})
        with self.assertRaisesRegex(TypeError, "task_id"):
            replace(self.spec, task_id=EqualText.TASK_ID)
        with self.assertRaisesRegex(TypeError, "task_contract_version"):
            TaskSpec.from_dict(TASK_PAYLOAD | {"task_contract_version": EqualText.VERSION})
        with self.assertRaisesRegex(TypeError, "classification"):
            replace(self.spec, classification=TASK_PAYLOAD["classification"])
        with self.assertRaisesRegex(TypeError, "risk_evidence"):
            replace(self.spec, risk_evidence=TASK_PAYLOAD["risk_evidence"])
        for version in ("0.3.2", "1.0.1", "2.0.0", " 1.0.0"):
            with (
                self.subTest(version=version),
                self.assertRaisesRegex(ValueError, "task_contract_version"),
            ):
                TaskSpec.from_dict(TASK_PAYLOAD | {"task_contract_version": version})
        with self.assertRaisesRegex(ValueError, "taxonomy_version"):
            TaskSpec.from_dict(
                TASK_PAYLOAD
                | {"classification": TASK_PAYLOAD["classification"] | {"taxonomy_version": "2.0.0"}}
            )
        with self.assertRaisesRegex(TypeError, "language"):
            TaskSpec.from_dict(
                TASK_PAYLOAD
                | {
                    "classification": TASK_PAYLOAD["classification"]
                    | {"language": Language.NOT_APPLICABLE}
                }
            )

    def test_allowed_empty_collections_and_required_acceptance_criteria(self):
        spec = TaskSpec.from_dict(TASK_PAYLOAD | {"allowed_paths": [], "invariants": []})
        self.assertEqual(spec.allowed_paths, ())
        self.assertEqual(spec.invariants, ())
        with self.assertRaisesRegex(ValueError, "acceptance_criteria"):
            TaskSpec.from_dict(TASK_PAYLOAD | {"acceptance_criteria": []})

    def test_collection_types_duplicates_and_whitespace(self):
        for field in ("allowed_paths", "invariants", "acceptance_criteria"):
            for value in ([], "item", {"item"}, (["nested"],), (None,)):
                with (
                    self.subTest(field=field, direct=value),
                    self.assertRaisesRegex(TypeError, field),
                ):
                    replace(self.spec, **{field: value})
            for value in (None, ("item",), [True], [["nested"]]):
                with (
                    self.subTest(field=field, payload=value),
                    self.assertRaisesRegex(TypeError, field),
                ):
                    TaskSpec.from_dict(TASK_PAYLOAD | {field: value})
            for value in (["same", "same"], [""], ["\t"], [" leading"], ["trailing\n"], ["x\x00y"]):
                with (
                    self.subTest(field=field, payload=value),
                    self.assertRaisesRegex(ValueError, field),
                ):
                    TaskSpec.from_dict(TASK_PAYLOAD | {field: value})
        with self.assertRaisesRegex(TypeError, "allowed_paths"):
            replace(self.spec, allowed_paths=(EqualText.PATH,))

    def test_objective_and_identifier_text(self):
        for value in ("", "  ", " goal", "goal\n", "go\x00al"):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "objective"):
                replace(self.spec, objective=value)
        for identifier in ("", " demo", "task/1", "task 1", "versão"):
            with self.subTest(identifier=identifier), self.assertRaisesRegex(ValueError, "task_id"):
                replace(self.spec, task_id=identifier)
        self.assertEqual(replace(self.spec, task_id="RUN-1_v2.0").task_id, "RUN-1_v2.0")

    def test_paths_are_lexical_relative_entries(self):
        for path in (
            "/absolute",
            "C:/drive",
            "C:drive-relative",
            r"docs\escape",
            ".",
            "..",
            "./docs",
            "docs/.",
            "docs/../x",
            "docs//x",
            "docs/",
            "docs/*.md",
            "docs/x?",
            "docs/[xy]",
            "docs/control\tname",
        ):
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, "allowed_paths"):
                replace(self.spec, allowed_paths=(path,))
        paths = ("src/api", "src/api/helpers.py", "src/api_old", "docs/release guide.md")
        self.assertEqual(replace(self.spec, allowed_paths=paths).allowed_paths, paths)

    def test_isolated_import_requires_only_standard_library_and_taxonomy(self):
        code = """
import sys
import task_spec
import risk_evidence

local = {"taxonomy", "task_spec", "risk_evidence", "__main__"}
unexpected = {
    name for name in sys.modules
    if name.partition(".")[0] not in sys.stdlib_module_names | local
}
assert not unexpected, unexpected
assert task_spec.TASK_CONTRACT_VERSION == "1.0.0"
assert risk_evidence.Impact.I1.value == "I1"
"""
        result = subprocess.run(
            [sys.executable, "-ES", "-c", code],
            cwd=Path(__file__).resolve().parents[1],
            check=False,
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "")
