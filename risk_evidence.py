"""Structural contracts for risk evidence collected before delegation."""

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType
from typing import TypeVar


class EvidenceState(StrEnum):
    YES = "YES"
    NO = "NO"
    UNKNOWN = "UNKNOWN"


class EvidenceFact(StrEnum):
    PERSISTENT_DATA_AFFECTED = "persistent_data_affected"
    PERSISTENT_DATA_CORRUPTION = "persistent_data_corruption"
    SILENT_DATA_LOSS = "silent_data_loss"
    CRITICAL_RECORDS_AFFECTED = "critical_records_affected"
    FINANCIAL_CONSEQUENCES = "financial_consequences"
    SEVERE_FINANCIAL_IMPACT = "severe_financial_impact"
    CREDENTIAL_COMPROMISE = "credential_compromise"
    CRITICAL_REGULATORY_VIOLATION = "critical_regulatory_violation"
    SEVERE_CAPABILITY_FAILURE = "severe_capability_failure"
    DATA_RECOVERY_IMPOSSIBLE = "data_recovery_impossible"
    DESTRUCTIVE_ACTION = "destructive_action"
    DESTRUCTIVE_ACTION_IRREVERSIBLE = "destructive_action_irreversible"
    CAPABILITY_RECOVERY_IMPOSSIBLE = "capability_recovery_impossible"
    EXTERNAL_SIDE_EFFECTS = "external_side_effects"
    PRODUCTION_EXPOSURE = "production_exposure"
    PUBLIC_CONTRACT = "public_contract"
    SHARED_DOWNSTREAM_CONSUMERS = "shared_downstream_consumers"
    SYSTEMIC_IMPACT = "systemic_impact"
    CREDENTIAL_ACCESS = "credential_access"


class Impact(StrEnum):
    I1 = "I1"
    I2 = "I2"
    I3 = "I3"
    I4 = "I4"


class Exposure(StrEnum):
    E1 = "E1"
    E2 = "E2"
    E3 = "E3"
    E4 = "E4"


_Enum = TypeVar("_Enum", bound=StrEnum)


def _object(
    payload: object, name: str, expected: set[str] | frozenset[str]
) -> Mapping[str, object]:
    if not isinstance(payload, Mapping):
        raise TypeError(f"{name} must be a mapping.")
    if any(type(key) is not str for key in payload):
        raise TypeError(f"{name} keys must be plain strings.")
    fields = set(payload)
    if fields != expected:
        missing, extra = sorted(expected - fields), sorted(fields - expected)
        raise ValueError(f"Invalid {name} fields: missing={missing}, extra={extra}.")
    return payload


def _parse_enum(value: object, enum_type: type[_Enum], field: str) -> _Enum:
    if type(value) is not str:
        raise TypeError(f"{field} must be a plain string.")
    try:
        return enum_type(value)
    except ValueError:
        raise ValueError(f"Invalid {field}: {value!r}.") from None


def _check_bounds(lower: StrEnum, upper: StrEnum, axis: type[StrEnum]) -> None:
    if type(lower) is not axis or type(upper) is not axis:
        raise TypeError(f"lower and upper must be {axis.__name__} members.")
    levels = tuple(axis)
    if levels.index(lower) > levels.index(upper):
        raise ValueError(f"{axis.__name__} lower must not exceed upper.")


@dataclass(frozen=True, slots=True)
class ImpactBounds:
    """Inclusive bounds on the potential severity of a failure."""

    lower: Impact
    upper: Impact

    def __post_init__(self) -> None:
        _check_bounds(self.lower, self.upper, Impact)

    def to_dict(self) -> dict[str, str]:
        return {"lower": self.lower.value, "upper": self.upper.value}

    @classmethod
    def from_dict(cls, payload: object) -> "ImpactBounds":
        fields = _object(payload, "impact_bounds", {"lower", "upper"})
        return cls(
            _parse_enum(fields["lower"], Impact, "impact_bounds.lower"),
            _parse_enum(fields["upper"], Impact, "impact_bounds.upper"),
        )


@dataclass(frozen=True, slots=True)
class ExposureBounds:
    """Inclusive bounds on the reach of a failure in the intended use."""

    lower: Exposure
    upper: Exposure

    def __post_init__(self) -> None:
        _check_bounds(self.lower, self.upper, Exposure)

    def to_dict(self) -> dict[str, str]:
        return {"lower": self.lower.value, "upper": self.upper.value}

    @classmethod
    def from_dict(cls, payload: object) -> "ExposureBounds":
        fields = _object(payload, "exposure_bounds", {"lower", "upper"})
        return cls(
            _parse_enum(fields["lower"], Exposure, "exposure_bounds.lower"),
            _parse_enum(fields["upper"], Exposure, "exposure_bounds.upper"),
        )


@dataclass(frozen=True, slots=True)
class RiskEvidence:
    """Declared bounds and explicit facts for one coherent context of use."""

    impact_bounds: ImpactBounds
    exposure_bounds: ExposureBounds
    facts: Mapping[EvidenceFact, EvidenceState]

    __hash__ = None

    def __post_init__(self) -> None:
        if type(self.impact_bounds) is not ImpactBounds:
            raise TypeError("impact_bounds must be ImpactBounds.")
        if type(self.exposure_bounds) is not ExposureBounds:
            raise TypeError("exposure_bounds must be ExposureBounds.")
        if not isinstance(self.facts, Mapping):
            raise TypeError("facts must be a mapping.")

        facts = {}
        for fact, state in self.facts.items():
            if type(fact) is not EvidenceFact:
                raise TypeError("facts keys must be EvidenceFact members.")
            if type(state) is not EvidenceState:
                raise TypeError(f"{fact.value} must be an EvidenceState member.")
            facts[fact] = state
        missing = set(EvidenceFact) - facts.keys()
        if missing:
            raise ValueError(f"Missing evidence facts: {sorted(fact.value for fact in missing)}.")
        object.__setattr__(
            self, "facts", MappingProxyType({fact: facts[fact] for fact in EvidenceFact})
        )

    def to_dict(self) -> dict[str, object]:
        """Return a fresh JSON-compatible representation in canonical order."""
        return {
            "impact_bounds": self.impact_bounds.to_dict(),
            "exposure_bounds": self.exposure_bounds.to_dict(),
            "facts": {fact.value: state.value for fact, state in self.facts.items()},
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, object]) -> "RiskEvidence":
        """Read a complete evidence record without evaluating its logical consistency."""
        fields = _object(payload, "risk_evidence", {"impact_bounds", "exposure_bounds", "facts"})
        facts = _object(fields["facts"], "facts", {fact.value for fact in EvidenceFact})
        return cls(
            impact_bounds=ImpactBounds.from_dict(fields["impact_bounds"]),
            exposure_bounds=ExposureBounds.from_dict(fields["exposure_bounds"]),
            facts={
                fact: _parse_enum(facts[fact.value], EvidenceState, f"facts.{fact.value}")
                for fact in EvidenceFact
            },
        )
