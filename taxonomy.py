"""Canonical, versioned classifications for Agent Lab tasks."""

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import TypeVar

TAXONOMY_VERSION = "1.0.0"


class Domain(StrEnum):
    SOFTWARE_ENGINEERING = "software_engineering"
    DATA_ENGINEERING = "data_engineering"
    DATA_SCIENCE = "data_science"
    AUTOMATION = "automation"
    OTHER = "other"
    UNKNOWN = "unknown"


class Language(StrEnum):
    PYTHON = "python"
    SQL = "sql"
    BASH = "bash"
    JAVASCRIPT = "javascript"
    TYPESCRIPT = "typescript"
    OTHER = "other"
    UNKNOWN = "unknown"
    NOT_APPLICABLE = "not_applicable"


class Operation(StrEnum):
    IMPLEMENTATION = "implementation"
    REVIEW = "review"
    DEBUGGING = "debugging"
    BUG_FIX = "bug_fix"
    TESTING = "testing"
    REFACTORING = "refactoring"
    DOCUMENTATION = "documentation"
    OTHER = "other"
    UNKNOWN = "unknown"


class Complexity(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    UNKNOWN = "unknown"


class Scope(StrEnum):
    FUNCTION = "function"
    MODULE = "module"
    MULTI_MODULE = "multi_module"
    PROJECT = "project"
    OTHER = "other"
    UNKNOWN = "unknown"


_Enum = TypeVar("_Enum", bound=StrEnum)
_PAYLOAD_FIELDS = frozenset(
    ("taxonomy_version", "domain", "language", "operation", "complexity", "scope")
)


def _text(payload: Mapping[str, object], field: str) -> str:
    value = payload[field]
    if type(value) is not str:
        raise TypeError(f"{field} must be a plain string.")
    return value


def _member(payload: Mapping[str, object], field: str, dimension: type[_Enum]) -> _Enum:
    value = _text(payload, field)
    try:
        return dimension(value)
    except ValueError:
        raise ValueError(f"Invalid {field}: {value!r}.") from None


@dataclass(frozen=True, slots=True)
class TaskClassification:
    """Five independent classifications based on the task as specified."""

    domain: Domain
    language: Language
    operation: Operation
    complexity: Complexity
    scope: Scope

    def __post_init__(self) -> None:
        for field, dimension in (
            ("domain", Domain),
            ("language", Language),
            ("operation", Operation),
            ("complexity", Complexity),
            ("scope", Scope),
        ):
            if type(getattr(self, field)) is not dimension:
                raise TypeError(f"{field} must be a {dimension.__name__} member.")

    def to_dict(self) -> dict[str, str]:
        """Return a new JSON-compatible payload for this classification."""
        return {
            "taxonomy_version": TAXONOMY_VERSION,
            "domain": self.domain.value,
            "language": self.language.value,
            "operation": self.operation.value,
            "complexity": self.complexity.value,
            "scope": self.scope.value,
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, object]) -> "TaskClassification":
        """Read a payload with the exact fields and values of the current version."""
        if not isinstance(payload, Mapping):
            raise TypeError("Task classification payload must be a mapping.")
        if any(type(key) is not str for key in payload):
            raise TypeError("Task classification keys must be plain strings.")
        fields = set(payload)
        missing = _PAYLOAD_FIELDS - fields
        extra = fields - _PAYLOAD_FIELDS
        if missing or extra:
            raise ValueError(f"Invalid fields: missing={sorted(missing)}, extra={sorted(extra)}.")

        version = _text(payload, "taxonomy_version")
        if version != TAXONOMY_VERSION:
            raise ValueError(
                f"Unsupported taxonomy_version {version!r}. Expected {TAXONOMY_VERSION!r}."
            )

        return cls(
            domain=_member(payload, "domain", Domain),
            language=_member(payload, "language", Language),
            operation=_member(payload, "operation", Operation),
            complexity=_member(payload, "complexity", Complexity),
            scope=_member(payload, "scope", Scope),
        )
