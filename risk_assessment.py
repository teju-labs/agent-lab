"""Exceptional hazards, supervision, and control requirements for risk policy 1.0.0."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from itertools import chain

from risk import (
    IRREVERSIBLE_CRITICAL_DATA_CONDITION,
    RISK_POLICY_VERSION,
    EvidenceIssue,
    InconsistencyCode,
    InconsistentEvidenceError,
    RiskEvaluation,
    RiskLevel,
    assess_risk,
)
from risk_evidence import (
    EvidenceFact,
    EvidenceState,
    Exposure,
    ExposureBounds,
    Impact,
    ImpactBounds,
    RiskEvidence,
)


class ConditionState(StrEnum):
    CONFIRMED = "CONFIRMED"
    EXCLUDED = "EXCLUDED"
    UNKNOWN = "UNKNOWN"


class ExceptionalHazard(StrEnum):
    SEVERE_FINANCIAL_IMPACT = "SEVERE_FINANCIAL_IMPACT"
    IRREVERSIBLE_CRITICAL_DATA_LOSS_OR_CORRUPTION = "IRREVERSIBLE_CRITICAL_DATA_LOSS_OR_CORRUPTION"
    CREDENTIAL_COMPROMISE = "CREDENTIAL_COMPROMISE"
    CRITICAL_REGULATORY_VIOLATION = "CRITICAL_REGULATORY_VIOLATION"
    SYSTEMIC_IMPACT = "SYSTEMIC_IMPACT"
    UNRECOVERABLE_SEVERE_FAILURE = "UNRECOVERABLE_SEVERE_FAILURE"


class SupervisionLevel(StrEnum):
    S1 = "S1"
    S2 = "S2"
    S3 = "S3"
    S4 = "S4"


class ControlCode(StrEnum):
    AUTOMATED_VALIDATION = "AUTOMATED_VALIDATION"
    DIFF_INSPECTION = "DIFF_INSPECTION"
    TARGETED_TESTS = "TARGETED_TESTS"
    COORDINATOR_REVIEW = "COORDINATOR_REVIEW"
    FULL_REGRESSION_SUITE = "FULL_REGRESSION_SUITE"
    INDEPENDENT_REVIEW = "INDEPENDENT_REVIEW"
    EXPLICIT_INVARIANT_VERIFICATION = "EXPLICIT_INVARIANT_VERIFICATION"
    ADVERSARIAL_SCENARIOS = "ADVERSARIAL_SCENARIOS"
    REINFORCED_HUMAN_APPROVAL = "REINFORCED_HUMAN_APPROVAL"
    HUMAN_INTEGRATION_APPROVAL = "HUMAN_INTEGRATION_APPROVAL"
    ADDITIONAL_DATA_INTEGRITY_VERIFICATION = "ADDITIONAL_DATA_INTEGRITY_VERIFICATION"
    DESTRUCTIVE_CHANGE_PLAN = "DESTRUCTIVE_CHANGE_PLAN"
    INDEPENDENT_PRECONDITION_VERIFICATION = "INDEPENDENT_PRECONDITION_VERIFICATION"
    EXPLICIT_IRREVERSIBILITY_APPROVAL = "EXPLICIT_IRREVERSIBILITY_APPROVAL"
    SEPARATE_DESTRUCTIVE_STAGE = "SEPARATE_DESTRUCTIVE_STAGE"
    SECRET_HANDLING_REVIEW = "SECRET_HANDLING_REVIEW"
    RESTRICT_REAL_CREDENTIALS = "RESTRICT_REAL_CREDENTIALS"
    INDEPENDENT_FINANCIAL_RECONCILIATION = "INDEPENDENT_FINANCIAL_RECONCILIATION"
    INDEPENDENT_REGULATORY_VERIFICATION = "INDEPENDENT_REGULATORY_VERIFICATION"
    CROSS_CONSUMER_INTEGRATION_SCENARIOS = "CROSS_CONSUMER_INTEGRATION_SCENARIOS"
    INDEPENDENT_FAILURE_CONTAINMENT_REVIEW = "INDEPENDENT_FAILURE_CONTAINMENT_REVIEW"


class ControlReasonCode(StrEnum):
    SUPERVISION_LEVEL = "SUPERVISION_LEVEL"
    INTEGRATION_APPROVAL_POLICY = "INTEGRATION_APPROVAL_POLICY"
    DATA_INTEGRITY = "DATA_INTEGRITY"
    IRREVERSIBLE_DESTRUCTIVE_ACTION = "IRREVERSIBLE_DESTRUCTIVE_ACTION"
    CREDENTIAL_COMPROMISE = "CREDENTIAL_COMPROMISE"
    SEVERE_FINANCIAL_IMPACT = "SEVERE_FINANCIAL_IMPACT"
    CRITICAL_REGULATORY_VIOLATION = "CRITICAL_REGULATORY_VIOLATION"
    SYSTEMIC_IMPACT = "SYSTEMIC_IMPACT"
    UNRECOVERABLE_SEVERE_FAILURE = "UNRECOVERABLE_SEVERE_FAILURE"


class ReadinessState(StrEnum):
    AVAILABLE = "AVAILABLE"
    UNAVAILABLE = "UNAVAILABLE"
    UNKNOWN = "UNKNOWN"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class EvidenceResolution(StrEnum):
    INFERRED = "INFERRED"
    IMPOSSIBLE = "IMPOSSIBLE"
    UNDETERMINED = "UNDETERMINED"


class AssessmentReasonCode(StrEnum):
    MAXIMUM_POSSIBLE_RISK_SELECTED = "MAXIMUM_POSSIBLE_RISK_SELECTED"
    IMPACT_FLOOR_SUPPORTED = "IMPACT_FLOOR_SUPPORTED"
    EXPOSURE_FLOOR_SUPPORTED = "EXPOSURE_FLOOR_SUPPORTED"
    IMPACT_LOWER_BOUND_RAISED = "IMPACT_LOWER_BOUND_RAISED"
    EXPOSURE_LOWER_BOUND_RAISED = "EXPOSURE_LOWER_BOUND_RAISED"
    RISK_RANGE_UNCERTAIN = "RISK_RANGE_UNCERTAIN"
    EXCEPTIONAL_HAZARD_UNCERTAIN = "EXCEPTIONAL_HAZARD_UNCERTAIN"
    CONDITIONAL_CONTROL_REQUIRED = "CONDITIONAL_CONTROL_REQUIRED"


@dataclass(frozen=True, slots=True)
class ControlReadiness:
    control: ControlCode
    state: ReadinessState
    justification: str | None = None

    def __post_init__(self) -> None:
        if type(self.control) is not ControlCode or type(self.state) is not ReadinessState:
            raise TypeError("Readiness requires a ControlCode and a ReadinessState.")
        text = self.justification
        if text is not None:
            if type(text) is not str:
                raise TypeError("Readiness justification must be a plain string or null.")
            if not text or text.strip() != text or "\x00" in text:
                raise ValueError(
                    "Readiness justification must be nonempty and trimmed, without NUL."
                )
        if self.state is ReadinessState.NOT_APPLICABLE and text is None:
            raise ValueError("NOT_APPLICABLE requires an explicit justification.")


@dataclass(frozen=True, slots=True)
class ClauseDecision:
    facts: tuple[EvidenceFact, ...]
    state: ConditionState
    blockers: tuple[EvidenceIssue, ...] = ()


@dataclass(frozen=True, slots=True)
class ConditionDecision:
    alternatives: tuple[ClauseDecision, ...]

    @property
    def state(self) -> ConditionState:
        if any(clause.state is ConditionState.CONFIRMED for clause in self.alternatives):
            return ConditionState.CONFIRMED
        if any(clause.state is ConditionState.UNKNOWN for clause in self.alternatives):
            return ConditionState.UNKNOWN
        return ConditionState.EXCLUDED


@dataclass(frozen=True, slots=True)
class HazardDecision:
    code: ExceptionalHazard
    condition: ConditionDecision

    @property
    def state(self) -> ConditionState:
        return self.condition.state


@dataclass(frozen=True, slots=True)
class ControlReason:
    code: ControlReasonCode
    condition: ConditionDecision | None = None
    minimum_level: SupervisionLevel | None = None


@dataclass(frozen=True, slots=True)
class ControlRequirement:
    code: ControlCode
    reasons: tuple[ControlReason, ...]

    @property
    def conditional(self) -> bool:
        return all(
            reason.condition is not None and reason.condition.state is ConditionState.UNKNOWN
            for reason in self.reasons
        )

    @property
    def declarative(self) -> bool:
        return self.code in (
            ControlCode.SEPARATE_DESTRUCTIVE_STAGE,
            ControlCode.RESTRICT_REAL_CREDENTIALS,
        )


@dataclass(frozen=True, slots=True)
class EvidenceGap:
    fact: EvidenceFact
    resolution: EvidenceResolution
    inferred_from: tuple[EvidenceFact, ...] = ()
    blockers: tuple[EvidenceIssue, ...] = ()
    risk_range_relevant: bool = False
    hazards: tuple[ExceptionalHazard, ...] = ()
    controls: tuple[ControlCode, ...] = ()


_Condition = tuple[tuple[EvidenceFact, ...], ...]

_SEVERE_FINANCIAL = ((EvidenceFact.SEVERE_FINANCIAL_IMPACT,),)
_CREDENTIAL_COMPROMISE = ((EvidenceFact.CREDENTIAL_COMPROMISE,),)
_REGULATORY_VIOLATION = ((EvidenceFact.CRITICAL_REGULATORY_VIOLATION,),)
_SYSTEMIC_IMPACT = ((EvidenceFact.SYSTEMIC_IMPACT,),)
_UNRECOVERABLE_FAILURE = (
    (EvidenceFact.SEVERE_CAPABILITY_FAILURE, EvidenceFact.CAPABILITY_RECOVERY_IMPOSSIBLE),
)

_HAZARDS = (
    (ExceptionalHazard.SEVERE_FINANCIAL_IMPACT, _SEVERE_FINANCIAL),
    (
        ExceptionalHazard.IRREVERSIBLE_CRITICAL_DATA_LOSS_OR_CORRUPTION,
        IRREVERSIBLE_CRITICAL_DATA_CONDITION,
    ),
    (ExceptionalHazard.CREDENTIAL_COMPROMISE, _CREDENTIAL_COMPROMISE),
    (ExceptionalHazard.CRITICAL_REGULATORY_VIOLATION, _REGULATORY_VIOLATION),
    (ExceptionalHazard.SYSTEMIC_IMPACT, _SYSTEMIC_IMPACT),
    (ExceptionalHazard.UNRECOVERABLE_SEVERE_FAILURE, _UNRECOVERABLE_FAILURE),
)

_ADDITIONAL_CONTROLS = (
    (
        ControlReasonCode.DATA_INTEGRITY,
        ((EvidenceFact.PERSISTENT_DATA_CORRUPTION,), (EvidenceFact.SILENT_DATA_LOSS,)),
        (ControlCode.ADDITIONAL_DATA_INTEGRITY_VERIFICATION,),
    ),
    (
        ControlReasonCode.IRREVERSIBLE_DESTRUCTIVE_ACTION,
        ((EvidenceFact.DESTRUCTIVE_ACTION, EvidenceFact.DESTRUCTIVE_ACTION_IRREVERSIBLE),),
        (
            ControlCode.DESTRUCTIVE_CHANGE_PLAN,
            ControlCode.INDEPENDENT_PRECONDITION_VERIFICATION,
            ControlCode.EXPLICIT_IRREVERSIBILITY_APPROVAL,
            ControlCode.SEPARATE_DESTRUCTIVE_STAGE,
        ),
    ),
    (
        ControlReasonCode.CREDENTIAL_COMPROMISE,
        _CREDENTIAL_COMPROMISE,
        (ControlCode.SECRET_HANDLING_REVIEW, ControlCode.RESTRICT_REAL_CREDENTIALS),
    ),
    (
        ControlReasonCode.SEVERE_FINANCIAL_IMPACT,
        _SEVERE_FINANCIAL,
        (ControlCode.INDEPENDENT_FINANCIAL_RECONCILIATION,),
    ),
    (
        ControlReasonCode.CRITICAL_REGULATORY_VIOLATION,
        _REGULATORY_VIOLATION,
        (ControlCode.INDEPENDENT_REGULATORY_VERIFICATION,),
    ),
    (
        ControlReasonCode.SYSTEMIC_IMPACT,
        _SYSTEMIC_IMPACT,
        (ControlCode.CROSS_CONSUMER_INTEGRATION_SCENARIOS,),
    ),
    (
        ControlReasonCode.UNRECOVERABLE_SEVERE_FAILURE,
        _UNRECOVERABLE_FAILURE,
        (ControlCode.INDEPENDENT_FAILURE_CONTAINMENT_REVIEW,),
    ),
)

_SUPERVISION_REQUIREMENTS = (
    (
        RiskLevel.LOW,
        SupervisionLevel.S1,
        (ControlCode.AUTOMATED_VALIDATION, ControlCode.DIFF_INSPECTION),
    ),
    (
        RiskLevel.MODERATE,
        SupervisionLevel.S2,
        (ControlCode.TARGETED_TESTS, ControlCode.COORDINATOR_REVIEW),
    ),
    (
        RiskLevel.HIGH,
        SupervisionLevel.S3,
        (ControlCode.FULL_REGRESSION_SUITE, ControlCode.INDEPENDENT_REVIEW),
    ),
    (
        RiskLevel.CRITICAL,
        SupervisionLevel.S4,
        (
            ControlCode.EXPLICIT_INVARIANT_VERIFICATION,
            ControlCode.ADVERSARIAL_SCENARIOS,
            ControlCode.REINFORCED_HUMAN_APPROVAL,
        ),
    ),
)

_CONDITIONS: tuple[_Condition, ...] = tuple(
    dict.fromkeys(
        [condition for _, condition in _HAZARDS]
        + [condition for _, condition, _ in _ADDITIONAL_CONTROLS]
    )
)


def _probe(
    evaluation: RiskEvaluation, assumptions: Mapping[EvidenceFact, EvidenceState]
) -> RiskEvaluation | tuple[EvidenceIssue, ...]:
    evidence = evaluation.evidence
    contradictions = tuple(
        EvidenceIssue(InconsistencyCode.EVIDENCE_CONFLICT, (f"facts.{fact.value}",))
        for fact, assumed in assumptions.items()
        if evidence.facts[fact] not in (EvidenceState.UNKNOWN, assumed)
    )
    if contradictions:
        return contradictions
    if all(evidence.facts[fact] is state for fact, state in assumptions.items()):
        return evaluation
    try:
        return assess_risk(
            RiskEvidence(
                evidence.impact_bounds, evidence.exposure_bounds, {**evidence.facts, **assumptions}
            )
        )
    except InconsistentEvidenceError as error:
        return error.issues


def _clause(evaluation: RiskEvaluation, facts: tuple[EvidenceFact, ...]) -> ClauseDecision:
    facts = tuple(fact for fact in EvidenceFact if fact in facts)
    if all(
        evaluation.evidence.facts[fact] is EvidenceState.YES
        or fact in evaluation.inferred_yes_facts
        for fact in facts
    ):
        return ClauseDecision(facts, ConditionState.CONFIRMED)
    probe = _probe(evaluation, dict.fromkeys(facts, EvidenceState.YES))
    if isinstance(probe, RiskEvaluation):
        return ClauseDecision(facts, ConditionState.UNKNOWN)
    return ClauseDecision(facts, ConditionState.EXCLUDED, probe)


def _conditions(evaluation: RiskEvaluation) -> dict[_Condition, ConditionDecision]:
    clauses = {
        facts: _clause(evaluation, facts)
        for facts in dict.fromkeys(chain.from_iterable(_CONDITIONS))
    }
    return {
        condition: ConditionDecision(tuple(clauses[facts] for facts in condition))
        for condition in _CONDITIONS
    }


def _merge_controls(
    contributions: Iterable[tuple[ControlCode, ControlReason]],
) -> tuple[ControlRequirement, ...]:
    by_control: dict[ControlCode, list[ControlReason]] = {}
    for control, reason in contributions:
        reasons = by_control.setdefault(control, [])
        if reason not in reasons:
            reasons.append(reason)
    return tuple(
        ControlRequirement(code, tuple(by_control[code]))
        for code in ControlCode
        if code in by_control
    )


def _control_requirements(
    risk: RiskLevel, decisions: Mapping[_Condition, ConditionDecision]
) -> tuple[SupervisionLevel, tuple[ControlRequirement, ...]]:
    contributions = [
        (
            ControlCode.HUMAN_INTEGRATION_APPROVAL,
            ControlReason(ControlReasonCode.INTEGRATION_APPROVAL_POLICY),
        )
    ]
    # Each tier adds its requirements to the lower tiers.
    for tier_risk, level, controls in _SUPERVISION_REQUIREMENTS:
        contributions.extend(
            (code, ControlReason(ControlReasonCode.SUPERVISION_LEVEL, minimum_level=level))
            for code in controls
        )
        if tier_risk is risk:
            break
    for rule, condition, controls in _ADDITIONAL_CONTROLS:
        decision = decisions[condition]
        if decision.state is not ConditionState.EXCLUDED:
            contributions.extend((code, ControlReason(rule, decision)) for code in controls)
    return level, _merge_controls(contributions)


def _risk_range(evaluation: RiskEvaluation) -> tuple[RiskLevel, RiskLevel]:
    return evaluation.minimum_possible_risk, evaluation.maximum_possible_risk


def _resolve_gap(evaluation: RiskEvaluation, fact: EvidenceFact) -> EvidenceGap:
    if fact in evaluation.inferred_yes_facts:
        return EvidenceGap(fact, EvidenceResolution.INFERRED, evaluation.inference_sources(fact))

    positive = _probe(evaluation, {fact: EvidenceState.YES})
    if not isinstance(positive, RiskEvaluation):
        return EvidenceGap(fact, EvidenceResolution.IMPOSSIBLE, blockers=positive)

    # The current least witness makes each originally unknown, uninferred fact false.
    negative = _probe(evaluation, {fact: EvidenceState.NO})
    assert isinstance(negative, RiskEvaluation)
    yes, no = _conditions(positive), _conditions(negative)
    changed = {
        condition for condition in _CONDITIONS if yes[condition].state != no[condition].state
    }
    hazards = tuple(code for code, condition in _HAZARDS if condition in changed)
    controls = {
        control
        for _, condition, codes in _ADDITIONAL_CONTROLS
        if condition in changed
        for control in codes
    }
    return EvidenceGap(
        fact,
        EvidenceResolution.UNDETERMINED,
        risk_range_relevant=_risk_range(positive) != _risk_range(negative),
        hazards=hazards,
        controls=tuple(code for code in ControlCode if code in controls),
    )


def _wire_object(payload: object, expected: set[str]) -> Mapping[str, object]:
    if not isinstance(payload, Mapping) or any(type(key) is not str for key in payload):
        raise TypeError("Expected an object with plain string keys.")
    if payload.keys() != expected:
        raise ValueError(f"Expected exactly these fields: {', '.join(sorted(expected))}.")
    return payload


@dataclass(frozen=True, slots=True)
class RiskAssessment:
    """Complete assessment constructed from original evidence and declared readiness."""

    evidence: RiskEvidence
    readiness: tuple[ControlReadiness, ...] = ()
    evaluation: RiskEvaluation = field(init=False, compare=False)
    supervision_level: SupervisionLevel = field(init=False, compare=False)
    exceptional_hazards: tuple[HazardDecision, ...] = field(init=False, compare=False)
    required_controls: tuple[ControlRequirement, ...] = field(init=False, compare=False)

    __hash__ = None

    def __post_init__(self) -> None:
        if type(self.readiness) is not tuple or any(
            type(entry) is not ControlReadiness for entry in self.readiness
        ):
            raise TypeError("readiness must be a tuple of ControlReadiness entries.")
        by_control = {entry.control: entry for entry in self.readiness}
        if len(by_control) != len(self.readiness):
            raise ValueError("A control must have at most one readiness declaration.")
        evaluation = assess_risk(self.evidence)
        decisions = _conditions(evaluation)
        level, requirements = _control_requirements(evaluation.effective_risk, decisions)
        object.__setattr__(
            self, "readiness", tuple(by_control[c] for c in ControlCode if c in by_control)
        )
        object.__setattr__(self, "evaluation", evaluation)
        object.__setattr__(self, "supervision_level", level)
        object.__setattr__(
            self,
            "exceptional_hazards",
            tuple(HazardDecision(code, decisions[condition]) for code, condition in _HAZARDS),
        )
        object.__setattr__(self, "required_controls", requirements)

    @property
    def risk_policy_version(self) -> str:
        return self.evaluation.risk_policy_version

    @property
    def impact_bounds(self) -> ImpactBounds:
        return self.evaluation.impact_bounds

    @property
    def exposure_bounds(self) -> ExposureBounds:
        return self.evaluation.exposure_bounds

    @property
    def minimum_possible_risk(self) -> RiskLevel:
        return self.evaluation.minimum_possible_risk

    @property
    def maximum_possible_risk(self) -> RiskLevel:
        return self.evaluation.maximum_possible_risk

    @property
    def effective_risk(self) -> RiskLevel:
        return self.evaluation.effective_risk

    @property
    def confirmed_critical(self) -> bool:
        return self.evaluation.confirmed_critical

    @property
    def potentially_critical(self) -> bool:
        return self.evaluation.potentially_critical

    @property
    def uncertainty_expanded_risk_range(self) -> bool:
        return self.evaluation.uncertainty_expanded_risk_range

    @property
    def impact_floor(self) -> Impact:
        return self.evaluation.impact_floor

    @property
    def exposure_floor(self) -> Exposure:
        return self.evaluation.exposure_floor

    @property
    def confirmed_exceptional_hazards(self) -> tuple[ExceptionalHazard, ...]:
        return self._hazard_codes(ConditionState.CONFIRMED)

    @property
    def excluded_exceptional_hazards(self) -> tuple[ExceptionalHazard, ...]:
        return self._hazard_codes(ConditionState.EXCLUDED)

    @property
    def unknown_exceptional_hazards(self) -> tuple[ExceptionalHazard, ...]:
        return self._hazard_codes(ConditionState.UNKNOWN)

    def _hazard_codes(self, state: ConditionState) -> tuple[ExceptionalHazard, ...]:
        return tuple(hazard.code for hazard in self.exceptional_hazards if hazard.state is state)

    @property
    def conditional_controls(self) -> tuple[ControlRequirement, ...]:
        return tuple(control for control in self.required_controls if control.conditional)

    @property
    def additional_restrictions(self) -> tuple[ControlRequirement, ...]:
        return tuple(control for control in self.required_controls if control.declarative)

    @property
    def missing_evidence(self) -> tuple[EvidenceGap, ...]:
        return tuple(
            _resolve_gap(self.evaluation, fact) for fact in self.evaluation.declared_unknown_facts
        )

    @property
    def reason_codes(self) -> tuple[AssessmentReasonCode, ...]:
        applicable = (
            (True, AssessmentReasonCode.MAXIMUM_POSSIBLE_RISK_SELECTED),
            (
                bool(self.evaluation.impact_floor_fields),
                AssessmentReasonCode.IMPACT_FLOOR_SUPPORTED,
            ),
            (
                bool(self.evaluation.exposure_floor_fields),
                AssessmentReasonCode.EXPOSURE_FLOOR_SUPPORTED,
            ),
            (
                self.impact_bounds.lower is not self.evidence.impact_bounds.lower,
                AssessmentReasonCode.IMPACT_LOWER_BOUND_RAISED,
            ),
            (
                self.exposure_bounds.lower is not self.evidence.exposure_bounds.lower,
                AssessmentReasonCode.EXPOSURE_LOWER_BOUND_RAISED,
            ),
            (self.uncertainty_expanded_risk_range, AssessmentReasonCode.RISK_RANGE_UNCERTAIN),
            (
                bool(self.unknown_exceptional_hazards),
                AssessmentReasonCode.EXCEPTIONAL_HAZARD_UNCERTAIN,
            ),
            (bool(self.conditional_controls), AssessmentReasonCode.CONDITIONAL_CONTROL_REQUIRED),
        )
        return tuple(code for active, code in applicable if active)

    def readiness_for(self, control: ControlCode) -> ControlReadiness:
        if type(control) is not ControlCode:
            raise TypeError("control must be ControlCode.")
        return next(
            (entry for entry in self.readiness if entry.control is control),
            ControlReadiness(control, ReadinessState.UNKNOWN),
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "risk_policy_version": self.risk_policy_version,
            "evidence": self.evidence.to_dict(),
            "readiness": [
                {
                    "control": entry.control.value,
                    "state": entry.state.value,
                    "justification": entry.justification,
                }
                for entry in self.readiness
            ],
        }

    @classmethod
    def from_dict(cls, payload: object) -> "RiskAssessment":
        data = _wire_object(payload, {"risk_policy_version", "evidence", "readiness"})
        version = data["risk_policy_version"]
        if type(version) is not str:
            raise TypeError("Risk policy version must be a plain string.")
        if version != RISK_POLICY_VERSION:
            raise ValueError(f"Unsupported risk policy version: {version!r}.")
        readiness = data["readiness"]
        if type(readiness) is not list:
            raise TypeError("Wire readiness must be a list.")
        entries = []
        for item in readiness:
            fields = _wire_object(item, {"control", "state", "justification"})
            control, state = fields["control"], fields["state"]
            if type(control) is not str or type(state) is not str:
                raise TypeError("Wire control and readiness state must be plain strings.")
            entries.append(
                ControlReadiness(
                    ControlCode(control), ReadinessState(state), fields["justification"]
                )
            )
        return cls(RiskEvidence.from_dict(data["evidence"]), tuple(entries))
