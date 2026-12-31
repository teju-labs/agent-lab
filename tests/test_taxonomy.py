import json
import subprocess
import sys
import unittest
from dataclasses import FrozenInstanceError
from enum import StrEnum
from pathlib import Path
from types import MappingProxyType

from taxonomy import (
    TAXONOMY_VERSION,
    Complexity,
    Domain,
    Language,
    Operation,
    Scope,
    TaskClassification,
)

REVIEW = {
    "taxonomy_version": "1.0.0",
    "domain": "software_engineering",
    "language": "python",
    "operation": "review",
    "complexity": "low",
    "scope": "function",
}
QUERY = {
    "taxonomy_version": "1.0.0",
    "domain": "data_engineering",
    "language": "sql",
    "operation": "implementation",
    "complexity": "medium",
    "scope": "module",
}
VOCABULARY = {
    "domain": (
        Domain,
        (
            "software_engineering",
            "data_engineering",
            "data_science",
            "automation",
            "other",
            "unknown",
        ),
    ),
    "language": (
        Language,
        ("python", "sql", "bash", "javascript", "typescript", "other", "unknown", "not_applicable"),
    ),
    "operation": (
        Operation,
        (
            "implementation",
            "review",
            "debugging",
            "bug_fix",
            "testing",
            "refactoring",
            "documentation",
            "other",
            "unknown",
        ),
    ),
    "complexity": (Complexity, ("low", "medium", "high", "unknown")),
    "scope": (Scope, ("function", "module", "multi_module", "project", "other", "unknown")),
}


class OtherLanguage(StrEnum):
    PYTHON = "python"


class Text(str):
    pass


class TaxonomyTests(unittest.TestCase):
    def test_literal_examples(self):
        examples = (
            (
                REVIEW,
                TaskClassification(
                    Domain.SOFTWARE_ENGINEERING,
                    Language.PYTHON,
                    Operation.REVIEW,
                    Complexity.LOW,
                    Scope.FUNCTION,
                ),
            ),
            (
                QUERY,
                TaskClassification(
                    Domain.DATA_ENGINEERING,
                    Language.SQL,
                    Operation.IMPLEMENTATION,
                    Complexity.MEDIUM,
                    Scope.MODULE,
                ),
            ),
        )
        self.assertEqual(TAXONOMY_VERSION, "1.0.0")
        for payload, classification in examples:
            with self.subTest(payload=payload):
                self.assertEqual(classification.to_dict(), payload)
                self.assertEqual(TaskClassification.from_dict(payload), classification)
                self.assertEqual(
                    TaskClassification.from_dict(json.loads(json.dumps(classification.to_dict()))),
                    classification,
                )
                self.assertTrue(
                    all(type(value) is str for value in classification.to_dict().values())
                )

    def test_all_canonical_values(self):
        for field, (enum, values) in VOCABULARY.items():
            with self.subTest(field=field):
                self.assertTrue(issubclass(enum, StrEnum))
                self.assertEqual({member.value for member in enum}, set(values))
                self.assertEqual(len(enum.__members__), len(values))
            for value in values:
                with self.subTest(field=field, value=value):
                    payload = REVIEW | {field: value}
                    expected = {
                        name: dimension(payload[name])
                        for name, (dimension, _) in VOCABULARY.items()
                    }
                    classification = TaskClassification(**expected)
                    self.assertIs(getattr(classification, field), enum(value))
                    decoded = TaskClassification.from_dict(payload)
                    self.assertIs(getattr(decoded, field), enum(value))
                    self.assertEqual(decoded, classification)
                    self.assertEqual(classification.to_dict(), payload)

    def test_direct_construction_requires_each_dimension(self):
        valid = {
            "domain": Domain.SOFTWARE_ENGINEERING,
            "language": Language.PYTHON,
            "operation": Operation.REVIEW,
            "complexity": Complexity.LOW,
            "scope": Scope.FUNCTION,
        }
        for field, member in valid.items():
            with self.subTest(missing=field), self.assertRaises(TypeError):
                TaskClassification(
                    **{name: value for name, value in valid.items() if name != field}
                )
            for bad in (member.value, None, 1, True):
                with self.subTest(field=field, bad=bad), self.assertRaisesRegex(TypeError, field):
                    TaskClassification(**(valid | {field: bad}))

    def test_direct_construction_rejects_equal_members_of_other_dimensions(self):
        valid = {
            "domain": Domain.UNKNOWN,
            "language": Language.UNKNOWN,
            "operation": Operation.UNKNOWN,
            "complexity": Complexity.UNKNOWN,
            "scope": Scope.UNKNOWN,
        }
        for field, expected in valid.items():
            for other_field, wrong in valid.items():
                if field == other_field:
                    continue
                with self.subTest(field=field, other_field=other_field):
                    self.assertEqual(expected, wrong)
                    with self.assertRaisesRegex(TypeError, field):
                        TaskClassification(**(valid | {field: wrong}))

        self.assertEqual(Domain.OTHER, Operation.OTHER)
        with self.assertRaisesRegex(TypeError, "operation"):
            TaskClassification(**(valid | {"operation": Domain.OTHER}))

    def test_mapping_input_and_independent_output(self):
        source = REVIEW.copy()
        classification = TaskClassification.from_dict(MappingProxyType(source))
        source["domain"] = "automation"
        exported = classification.to_dict()
        exported["domain"] = "data_science"
        self.assertIs(classification.domain, Domain.SOFTWARE_ENGINEERING)
        self.assertEqual(classification.to_dict(), REVIEW)

    def test_frozen_slots_and_structural_equality(self):
        classification = TaskClassification.from_dict(REVIEW)
        copy = TaskClassification.from_dict(REVIEW)
        self.assertIsNot(classification, copy)
        self.assertEqual(classification, copy)
        self.assertFalse(hasattr(classification, "__dict__"))
        for field, (enum, _) in VOCABULARY.items():
            with self.subTest(field=field):
                with self.assertRaises(FrozenInstanceError):
                    setattr(classification, field, enum.UNKNOWN)
                with self.assertRaises(FrozenInstanceError):
                    delattr(classification, field)
                self.assertNotEqual(
                    classification, TaskClassification.from_dict(REVIEW | {field: "unknown"})
                )

    def test_distinct_sentinels_and_independent_dimensions(self):
        for payload in (
            {
                "taxonomy_version": "1.0.0",
                "domain": "unknown",
                "language": "unknown",
                "operation": "unknown",
                "complexity": "unknown",
                "scope": "unknown",
            },
            {
                "taxonomy_version": "1.0.0",
                "domain": "other",
                "language": "other",
                "operation": "other",
                "complexity": "low",
                "scope": "other",
            },
            REVIEW | {"language": "not_applicable", "operation": "bug_fix", "complexity": "high"},
        ):
            with self.subTest(payload=payload):
                self.assertEqual(TaskClassification.from_dict(payload).to_dict(), payload)

    def test_rejects_missing_and_extra_fields(self):
        for field in REVIEW:
            with self.subTest(missing=field), self.assertRaisesRegex(ValueError, field):
                TaskClassification.from_dict(
                    {key: value for key, value in REVIEW.items() if key != field}
                )
        with self.assertRaisesRegex(ValueError, "confidence"):
            TaskClassification.from_dict(REVIEW | {"confidence": "high"})

    def test_rejects_incorrect_payload_and_field_types(self):
        for bad in (None, "{}", list(REVIEW.items())):
            with self.subTest(payload=bad), self.assertRaises(TypeError):
                TaskClassification.from_dict(bad)
        with self.assertRaises(TypeError):
            TaskClassification.from_dict(REVIEW | {1: "extra"})
        for field, value in REVIEW.items():
            for bad in (None, True, 1, [value], Text(value)):
                with self.subTest(field=field, bad=bad), self.assertRaisesRegex(TypeError, field):
                    TaskClassification.from_dict(REVIEW | {field: bad})
        for wrong in (Language.PYTHON, OtherLanguage.PYTHON):
            with self.subTest(enum=type(wrong)), self.assertRaisesRegex(TypeError, "language"):
                TaskClassification.from_dict(REVIEW | {"language": wrong})

    def test_rejects_noncanonical_values_and_incompatible_versions(self):
        for field in VOCABULARY:
            value = REVIEW[field]
            for bad in ("", value.upper(), f" {value}", "unrecognized"):
                with self.subTest(field=field, bad=bad), self.assertRaisesRegex(ValueError, field):
                    TaskClassification.from_dict(REVIEW | {field: bad})
        for version in ("0.3.2", "1.0", "1.0.1", "1.1.0", "2.0.0", " 1.0.0"):
            with self.subTest(version=version), self.assertRaisesRegex(ValueError, "1.0.0"):
                TaskClassification.from_dict(REVIEW | {"taxonomy_version": version})
        for field in ("domain", "operation", "complexity", "scope"):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, field):
                TaskClassification.from_dict(REVIEW | {field: "not_applicable"})
        with self.assertRaisesRegex(ValueError, "complexity"):
            TaskClassification.from_dict(REVIEW | {"complexity": "other"})

    def test_standalone_import_without_site_packages(self):
        code = """
import sys
import taxonomy

local = {"taxonomy", "__main__"}
unexpected = {
    name for name in sys.modules
    if name.partition(".")[0] not in sys.stdlib_module_names | local
}
assert not unexpected, unexpected
assert taxonomy.TAXONOMY_VERSION == "1.0.0"
"""
        subprocess.run(
            [sys.executable, "-ES", "-c", code],
            cwd=Path(__file__).resolve().parents[1],
            check=True,
            capture_output=True,
            text=True,
            timeout=10,
        )
