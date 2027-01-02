"""Deterministic feasibility and ordinal risk under policy 1.0.0."""

from dataclasses import dataclass, field
from enum import StrEnum
from typing import TypeVar

from risk_evidence import (
    EvidenceFact,
    EvidenceState,
    Exposure,
    ExposureBounds,
    Impact,
    ImpactBounds,
    RiskEvidence,
)

RISK_POLICY_VERSION = "1.0.0"


class RiskLevel(StrEnum):
    LOW = "LOW"
    MODERATE = "MODERATE"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


RISK_ORDER = (RiskLevel.LOW, RiskLevel.MODERATE, RiskLevel.HIGH, RiskLevel.CRITICAL)
IMPACT_ORDER = (Impact.I1, Impact.I2, Impact.I3, Impact.I4)
EXPOSURE_ORDER = (Exposure.E1, Exposure.E2, Exposure.E3, Exposure.E4)

# Rows and columns follow IMPACT_ORDER and EXPOSURE_ORDER, respectively.
RISK_MATRIX = (
    (RiskLevel.LOW, RiskLevel.LOW, RiskLevel.MODERATE, RiskLevel.MODERATE),
    (RiskLevel.LOW, RiskLevel.MODERATE, RiskLevel.MODERATE, RiskLevel.HIGH),
    (RiskLevel.MODERATE, RiskLevel.HIGH, RiskLevel.HIGH, RiskLevel.CRITICAL),
    (RiskLevel.HIGH, RiskLevel.CRITICAL, RiskLevel.CRITICAL, RiskLevel.CRITICAL),
)


class InconsistencyCode(StrEnum):
    EVIDENCE_CONFLICT = "EVIDENCE_CONFLICT"
    IMPACT_FLOOR_EXCEEDS_BOUND = "IMPACT_FLOOR_EXCEEDS_BOUND"
    EXPOSURE_FLOOR_EXCEEDS_BOUND = "EXPOSURE_FLOOR_EXCEEDS_BOUND"


@dataclass(frozen=True, slots=True)
class EvidenceIssue:
    code: InconsistencyCode
    fields: tuple[str, ...]


class InconsistentEvidenceError(ValueError):
    """Structurally valid evidence that admits no scenario under this policy."""

    def __init__(self, issues: tuple[EvidenceIssue, ...]) -> None:
        self.issues = issues
        super().__init__(
            "; ".join(f"{issue.code.value}: {', '.join(issue.fields)}" for issue in issues)
        )


@dataclass(frozen=True, slots=True)
class RiskEvaluation:
    """Immutable projection calculated from one original evidence record."""

    evidence: RiskEvidence = field(repr=False, compare=False)
    feasible_cells: tuple[tuple[Impact, Exposure], ...] = field(init=False)
    impact_floor: Impact = field(init=False)
    exposure_floor: Exposure = field(init=False)
    declared_unknown_facts: tuple[EvidenceFact, ...] = field(init=False)
    inferred_yes_facts: tuple[EvidenceFact, ...] = field(init=False)
    impact_floor_fields: tuple[str, ...] = field(init=False, repr=False, compare=False)
    exposure_floor_fields: tuple[str, ...] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        evidence = self.evidence
        if type(evidence) is not RiskEvidence:
            raise TypeError("evidence must be RiskEvidence.")

        declared_yes = {
            fact for fact, state in evidence.facts.items() if state is EvidenceState.YES
        }
        forced_yes = _positive_closure(declared_yes)
        impact_floor, impact_causes = _floor(forced_yes, IMPACT_ORDER, _IMPACT_FLOORS)
        exposure_floor, exposure_causes = _floor(forced_yes, EXPOSURE_ORDER, _EXPOSURE_FLOORS)
        impact_lower = IMPACT_ORDER.index(evidence.impact_bounds.lower)
        impact_upper = IMPACT_ORDER.index(evidence.impact_bounds.upper)
        exposure_lower = EXPOSURE_ORDER.index(evidence.exposure_bounds.lower)
        exposure_upper = EXPOSURE_ORDER.index(evidence.exposure_bounds.upper)
        impact_floor_index = IMPACT_ORDER.index(impact_floor)
        exposure_floor_index = EXPOSURE_ORDER.index(exposure_floor)

        issues = [
            EvidenceIssue(
                InconsistencyCode.EVIDENCE_CONFLICT,
                (f"facts.{source.value}", f"facts.{target.value}"),
            )
            for source, target in _IMPLICATIONS
            if source in forced_yes and evidence.facts[target] is EvidenceState.NO
        ]
        if impact_floor_index > impact_upper:
            issues.append(
                EvidenceIssue(
                    InconsistencyCode.IMPACT_FLOOR_EXCEEDS_BOUND,
                    ("impact_bounds.upper", *impact_causes),
                )
            )
        if exposure_floor_index > exposure_upper:
            issues.append(
                EvidenceIssue(
                    InconsistencyCode.EXPOSURE_FLOOR_EXCEEDS_BOUND,
                    ("exposure_bounds.upper", *exposure_causes),
                )
            )
        if issues:
            raise InconsistentEvidenceError(tuple(issues))

        # All rules have positive antecedents. Every witness contains the closure, and
        # assigning false to the remaining facts witnesses every cell above its floors.
        feasible_cells = tuple(
            (impact, exposure)
            for impact in IMPACT_ORDER[max(impact_lower, impact_floor_index) : impact_upper + 1]
            for exposure in EXPOSURE_ORDER[
                max(exposure_lower, exposure_floor_index) : exposure_upper + 1
            ]
        )
        declared_unknown_facts = tuple(
            fact for fact in EvidenceFact if evidence.facts[fact] is EvidenceState.UNKNOWN
        )
        inferred_yes_facts = tuple(
            fact for fact in EvidenceFact if fact in forced_yes and fact not in declared_yes
        )
        object.__setattr__(self, "feasible_cells", feasible_cells)
        object.__setattr__(self, "impact_floor", impact_floor)
        object.__setattr__(self, "exposure_floor", exposure_floor)
        object.__setattr__(self, "declared_unknown_facts", declared_unknown_facts)
        object.__setattr__(self, "inferred_yes_facts", inferred_yes_facts)
        object.__setattr__(self, "impact_floor_fields", impact_causes)
        object.__setattr__(self, "exposure_floor_fields", exposure_causes)

    def inference_sources(self, fact: EvidenceFact) -> tuple[EvidenceFact, ...]:
        """Return the active antecedents directly supporting an inferred fact."""
        if type(fact) is not EvidenceFact:
            raise TypeError("fact must be EvidenceFact.")
        if fact not in self.inferred_yes_facts:
            return ()
        sources = {
            source
            for source, target in _IMPLICATIONS
            if target is fact
            and (
                self.evidence.facts[source] is EvidenceState.YES
                or source in self.inferred_yes_facts
            )
        }
        return tuple(source for source in EvidenceFact if source in sources)

    @property
    def risk_policy_version(self) -> str:
        return RISK_POLICY_VERSION

    @property
    def impact_bounds(self) -> ImpactBounds:
        impacts = tuple(impact for impact, _ in self.feasible_cells)
        return ImpactBounds(
            min(impacts, key=IMPACT_ORDER.index), max(impacts, key=IMPACT_ORDER.index)
        )

    @property
    def exposure_bounds(self) -> ExposureBounds:
        exposures = tuple(exposure for _, exposure in self.feasible_cells)
        return ExposureBounds(
            min(exposures, key=EXPOSURE_ORDER.index), max(exposures, key=EXPOSURE_ORDER.index)
        )

    def _risk_levels(self) -> tuple[RiskLevel, ...]:
        return tuple(
            RISK_MATRIX[IMPACT_ORDER.index(impact)][EXPOSURE_ORDER.index(exposure)]
            for impact, exposure in self.feasible_cells
        )

    @property
    def minimum_possible_risk(self) -> RiskLevel:
        return min(self._risk_levels(), key=RISK_ORDER.index)

    @property
    def maximum_possible_risk(self) -> RiskLevel:
        return max(self._risk_levels(), key=RISK_ORDER.index)

    @property
    def effective_risk(self) -> RiskLevel:
        return self.maximum_possible_risk

    @property
    def uncertainty_expanded_risk_range(self) -> bool:
        return self.minimum_possible_risk != self.maximum_possible_risk

    @property
    def confirmed_critical(self) -> bool:
        return self.minimum_possible_risk is RiskLevel.CRITICAL

    @property
    def potentially_critical(self) -> bool:
        return self.maximum_possible_risk is RiskLevel.CRITICAL and not self.confirmed_critical


_IMPLICATIONS = (
    (EvidenceFact.PERSISTENT_DATA_CORRUPTION, EvidenceFact.PERSISTENT_DATA_AFFECTED),
    (EvidenceFact.SILENT_DATA_LOSS, EvidenceFact.PERSISTENT_DATA_AFFECTED),
    (EvidenceFact.CRITICAL_RECORDS_AFFECTED, EvidenceFact.PERSISTENT_DATA_AFFECTED),
    (EvidenceFact.DATA_RECOVERY_IMPOSSIBLE, EvidenceFact.PERSISTENT_DATA_AFFECTED),
    (EvidenceFact.DESTRUCTIVE_ACTION_IRREVERSIBLE, EvidenceFact.DESTRUCTIVE_ACTION),
    (EvidenceFact.CAPABILITY_RECOVERY_IMPOSSIBLE, EvidenceFact.SEVERE_CAPABILITY_FAILURE),
    (EvidenceFact.SEVERE_FINANCIAL_IMPACT, EvidenceFact.FINANCIAL_CONSEQUENCES),
    (EvidenceFact.SYSTEMIC_IMPACT, EvidenceFact.SHARED_DOWNSTREAM_CONSUMERS),
)

IRREVERSIBLE_CRITICAL_DATA_CONDITION = (
    (
        EvidenceFact.CRITICAL_RECORDS_AFFECTED,
        EvidenceFact.DATA_RECOVERY_IMPOSSIBLE,
        EvidenceFact.PERSISTENT_DATA_CORRUPTION,
    ),
    (
        EvidenceFact.CRITICAL_RECORDS_AFFECTED,
        EvidenceFact.DATA_RECOVERY_IMPOSSIBLE,
        EvidenceFact.SILENT_DATA_LOSS,
    ),
)

_IMPACT_FLOORS = (
    (Impact.I2, (EvidenceFact.PERSISTENT_DATA_CORRUPTION,)),
    (Impact.I2, (EvidenceFact.FINANCIAL_CONSEQUENCES,)),
    (Impact.I3, (EvidenceFact.SILENT_DATA_LOSS,)),
    (Impact.I3, (EvidenceFact.SYSTEMIC_IMPACT,)),
    (Impact.I4, (EvidenceFact.CREDENTIAL_COMPROMISE,)),
    (Impact.I4, (EvidenceFact.SEVERE_FINANCIAL_IMPACT,)),
    (Impact.I4, (EvidenceFact.CRITICAL_REGULATORY_VIOLATION,)),
    (Impact.I4, (EvidenceFact.SEVERE_CAPABILITY_FAILURE,)),
    *((Impact.I4, clause) for clause in IRREVERSIBLE_CRITICAL_DATA_CONDITION),
)
_EXPOSURE_FLOORS = (
    (Exposure.E2, (EvidenceFact.EXTERNAL_SIDE_EFFECTS,)),
    (Exposure.E2, (EvidenceFact.PRODUCTION_EXPOSURE,)),
    (Exposure.E3, (EvidenceFact.SHARED_DOWNSTREAM_CONSUMERS,)),
)

_Level = TypeVar("_Level", Impact, Exposure)


def _positive_closure(declared_yes: set[EvidenceFact]) -> set[EvidenceFact]:
    forced_yes = declared_yes.copy()
    while True:
        implied = {target for source, target in _IMPLICATIONS if source in forced_yes}
        if implied <= forced_yes:
            return forced_yes
        forced_yes.update(implied)


def _floor(
    forced_yes: set[EvidenceFact],
    order: tuple[_Level, ...],
    rules: tuple[tuple[_Level, tuple[EvidenceFact, ...]], ...],
) -> tuple[_Level, tuple[str, ...]]:
    active = tuple((level, facts) for level, facts in rules if all(f in forced_yes for f in facts))
    highest = max((level for level, _ in active), default=order[0], key=order.index)
    causes = {fact for level, facts in active if level is highest for fact in facts}
    return highest, tuple(f"facts.{fact.value}" for fact in EvidenceFact if fact in causes)


def assess_risk(evidence: RiskEvidence) -> RiskEvaluation:
    """Project all compatible scenarios onto the policy's impact/exposure matrix."""
    return RiskEvaluation(evidence)
