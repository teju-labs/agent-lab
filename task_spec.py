"""Versioned task contracts with the original classification and risk evidence."""

import re
from collections.abc import Mapping
from dataclasses import dataclass

from risk_evidence import RiskEvidence
from taxonomy import TaskClassification

TASK_CONTRACT_VERSION = "1.0.0"

_PAYLOAD_FIELDS = frozenset(
    (
        "task_contract_version",
        "task_id",
        "objective",
        "classification",
        "allowed_paths",
        "invariants",
        "acceptance_criteria",
        "risk_evidence",
    )
)
_TASK_ID = re.compile(r"[A-Za-z0-9._-]+")
_DRIVE_PREFIX = re.compile(r"[A-Za-z]:")


def _text(value: object, field: str) -> str:
    if type(value) is not str:
        raise TypeError(f"{field} must be a plain string.")
    if not value or value.strip() != value or "\x00" in value:
        raise ValueError(f"{field} must be nonempty, trimmed text without NUL.")
    return value


def _text_tuple(value: object, field: str) -> None:
    if type(value) is not tuple:
        raise TypeError(f"{field} must be a tuple.")
    for item in value:
        _text(item, field)
    if len(set(value)) != len(value):
        raise ValueError(f"{field} must not contain duplicates.")


def _read_tuple(payload: Mapping[str, object], field: str) -> tuple[str, ...]:
    value = payload[field]
    if type(value) is not list:
        raise TypeError(f"{field} must be a list in the payload.")
    return tuple(_text(item, field) for item in value)


def _read_mapping(payload: Mapping[str, object], field: str) -> Mapping[str, object]:
    value = payload[field]
    if not isinstance(value, Mapping):
        raise TypeError(f"{field} must be a mapping.")
    return value


@dataclass(frozen=True, slots=True)
class TaskSpec:
    """A task as specified before its first delegation."""

    task_id: str
    objective: str
    classification: TaskClassification
    allowed_paths: tuple[str, ...]
    invariants: tuple[str, ...]
    acceptance_criteria: tuple[str, ...]
    risk_evidence: RiskEvidence

    __hash__ = None

    def __post_init__(self) -> None:
        task_id = _text(self.task_id, "task_id")
        if not _TASK_ID.fullmatch(task_id):
            raise ValueError("task_id must contain only ASCII letters, digits, '.', '_' or '-'.")
        _text(self.objective, "objective")
        if type(self.classification) is not TaskClassification:
            raise TypeError("classification must be TaskClassification.")
        if type(self.risk_evidence) is not RiskEvidence:
            raise TypeError("risk_evidence must be RiskEvidence.")
        _text_tuple(self.allowed_paths, "allowed_paths")
        _text_tuple(self.invariants, "invariants")
        _text_tuple(self.acceptance_criteria, "acceptance_criteria")
        if not self.acceptance_criteria:
            raise ValueError("acceptance_criteria must contain at least one item.")

        for path in self.allowed_paths:
            if (
                _DRIVE_PREFIX.match(path)
                or any(segment in ("", ".", "..") for segment in path.split("/"))
                or any(char in "\\*?[]" or ord(char) < 32 or ord(char) == 127 for char in path)
            ):
                raise ValueError(f"Invalid relative path in allowed_paths: {path!r}.")

    def to_dict(self) -> dict[str, object]:
        """Return a detached JSON-compatible payload for this contract."""
        return {
            "task_contract_version": TASK_CONTRACT_VERSION,
            "task_id": self.task_id,
            "objective": self.objective,
            "classification": self.classification.to_dict(),
            "allowed_paths": list(self.allowed_paths),
            "invariants": list(self.invariants),
            "acceptance_criteria": list(self.acceptance_criteria),
            "risk_evidence": self.risk_evidence.to_dict(),
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, object]) -> "TaskSpec":
        """Read the exact structure of the supported task contract version."""
        if not isinstance(payload, Mapping):
            raise TypeError("Task contract must be a mapping.")
        if any(type(key) is not str for key in payload):
            raise TypeError("Task contract keys must be plain strings.")
        fields = set(payload)
        if fields != _PAYLOAD_FIELDS:
            missing = sorted(_PAYLOAD_FIELDS - fields)
            extra = sorted(fields - _PAYLOAD_FIELDS)
            raise ValueError(f"Invalid task contract fields: missing={missing}, extra={extra}.")

        version = _text(payload["task_contract_version"], "task_contract_version")
        if version != TASK_CONTRACT_VERSION:
            raise ValueError(
                f"Unsupported task_contract_version {version!r}. Expected {TASK_CONTRACT_VERSION!r}."
            )

        return cls(
            task_id=_text(payload["task_id"], "task_id"),
            objective=_text(payload["objective"], "objective"),
            classification=TaskClassification.from_dict(_read_mapping(payload, "classification")),
            allowed_paths=_read_tuple(payload, "allowed_paths"),
            invariants=_read_tuple(payload, "invariants"),
            acceptance_criteria=_read_tuple(payload, "acceptance_criteria"),
            risk_evidence=RiskEvidence.from_dict(_read_mapping(payload, "risk_evidence")),
        )
