# Task contract and risk evidence

[Back to Agent Lab](../README.md) · [Task taxonomy](task-taxonomy.md)

AL04b.1 defines the task contract and the evidence available before the first delegation. AL04b.2
evaluates which risk levels are compatible with that evidence. Both stages use only the Python
standard library and compose the existing task taxonomy. The caller is responsible for evidence
quality and for relating the declaration to the intended use.

## Task contract

`TaskSpec` is a frozen, slotted dataclass with seven required fields.

| Field | Contract |
| --- | --- |
| `task_id` | A nonempty opaque identifier using ASCII letters, digits, periods, underscores and hyphens. A future registry can enforce uniqueness across tasks. |
| `objective` | A nonempty statement of the intended deliverable. |
| `classification` | The original `TaskClassification` from AL04a, including its independent taxonomy version on the wire. |
| `allowed_paths` | An ordered tuple of declarative repository-relative scope entries. An empty tuple declares an empty path scope. |
| `invariants` | An ordered tuple of explicit invariants. An empty tuple declares that no additional invariants were listed. |
| `acceptance_criteria` | A nonempty ordered tuple of criteria. |
| `risk_evidence` | A `RiskEvidence` record covering one coherent mechanism and context of use. |

Free text rejects empty values, leading or trailing whitespace and NUL. Collections reject exact
duplicates and preserve order. Direct construction requires tuples with plain strings and the
specified types for classification and evidence. The JSON reader accepts arrays for the three
collections and snapshots those arrays as tuples. A valid contract may still contain an incomplete
classification or unknown risk evidence. Structural validity provides no permission to delegate,
access resources, execute a change or integrate it.

Scope entries use POSIX separators and forbid empty segments, dot segments, backslashes, drive
prefixes, glob metacharacters and ASCII control characters. An entry describes itself and its
descendants by path segment. For example, `src/api` covers `src/api/handlers.py` and leaves
`src/api_old` outside the declared scope. This contract performs lexical validation only. Filesystem
existence, symlink resolution, case sensitivity and enforcement belong to the isolation layer.

The original classification and evidence use the information available before the first delegation.
A later reassessment needs its own record and a link to the original. The task identifier can support
that association. Attempt results, the chosen executor, elapsed time, generated tokens and operational
authorization are outside the task contract.

## Declared impact and exposure

Impact is the severity of a consequence if a failure occurs. Exposure is the reach of that
consequence in the intended use. A proposal generated or tested in an isolated environment may still
have broad production exposure. `ImpactBounds` and `ExposureBounds` hold inclusive `lower` and
`upper` endpoints of their exact enum type. Inverted intervals are structurally invalid.

| Impact | Observable anchor |
| --- | --- |
| `I1` · Insignificant | No material consequence for data, decisions, obligations or continuity. |
| `I2` · Limited | Local correction or material impact within documented tolerances. |
| `I3` · Serious | Material integrity loss, incorrect decision, substantial interruption or costly recovery. |
| `I4` · Severe | A consequence above an agreed critical threshold, such as severe financial impact or irrecoverable loss of critical records. |

| Exposure | Observable anchor |
| --- | --- |
| `E1` · Isolated | One contained target with no expected operational propagation. |
| `E2` · Localized | One bounded operating unit, workflow or asset. |
| `E3` · Shared | Multiple independent consumers or operating units may be affected. |
| `E4` · Broad | Cross-cutting or widely distributed consequences, or a scope without a demonstrably narrow boundary. |

Declared limits are assertions supported by contextual evidence. Use a point interval only when the
same level is supported as both lower and upper bound. Use a partial interval if only one boundary is
known. Use the outer endpoints of the scale where no tighter limits can be justified. The absence of
known exceptional hazards does not establish a restrictive upper bound. Structural validation checks
types and endpoint order and cannot verify whether the declaration is true.

## Facts and coherence of evidence

Every `EvidenceFact` has an explicit `EvidenceState`. `YES` denotes supporting evidence for the
defined proposition. `NO` denotes evidence against it in the stated context. `UNKNOWN` denotes
insufficient evidence to decide. Use `UNKNOWN` explicitly for every unknown fact. The constructor
copies the facts mapping and exposes it read-only. Availability of validation or reviewers will be
represented separately from inherent consequences.

| Fact | Operational definition |
| --- | --- |
| `persistent_data_affected` | The effect can reach stored records, including downstream outputs that are persisted. |
| `persistent_data_corruption` | The failure can create materially invalid persisted state or break a material data invariant. |
| `silent_data_loss` | The failure can lose or omit records that are persisted or intended for persistence without the failure signal required by the contract. |
| `critical_records_affected` | The affected records are authoritative or indispensable for an essential function or its reconstruction. |
| `financial_consequences` | The failure can cause a material financial loss, incorrect payment or undue obligation. |
| `severe_financial_impact` | A supported scenario crosses a severity threshold previously set by the accountable owner. |
| `credential_compromise` | A supported failure mechanism can expose usable credentials or enable their misuse. |
| `critical_regulatory_violation` | A supported scenario can violate an applicable requirement already designated critical by the accountable owner. |
| `severe_capability_failure` | An essential capability can be interrupted beyond its documented operational tolerance. |
| `data_recovery_impossible` | The affected persistent state cannot be restored or reconstructed in the same scenario. |
| `destructive_action` | A proposed operation deletes, overwrites or otherwise destroys a resource. |
| `destructive_action_irreversible` | The proposed destructive operation cannot be undone or compensated. |
| `capability_recovery_impossible` | The severe capability failure has no viable restoration, substitution or recovery in the same scenario. |
| `external_side_effects` | Intended use can change real external resources or affect third parties. Simulated effects do not qualify. |
| `production_exposure` | The artifact is intended for a production service or asset. |
| `public_contract` | A published interface or compatibility commitment is in scope. |
| `shared_downstream_consumers` | Independent consumers or operating units can suffer the same consequence. |
| `systemic_impact` | A supported propagation mechanism can compromise a shared capability across independent components or units. |
| `credential_access` | The work can require authorized credential access. Access alone does not establish compromise. |

Facts combined to support a derived condition must refer to the same harm mechanism, affected
resource and relevant context. For example, recoverable corruption of one resource and irreversible
loss of another do not jointly support irreversible corruption of critical records. Use `UNKNOWN` for
an assertion whose relationship to the rest of the evidence is unsupported, or split unrelated
scenarios into separate assessments. V1 stores no asset identity, provenance or causal links for
individual facts, so it cannot verify that the author respected this requirement.

Policy 1.0.0 applies the I4 floor for `critical_records_affected AND data_recovery_impossible AND
(persistent_data_corruption OR silent_data_loss)`. The coherence requirement applies to the entire
conjunction. The planned `IRREVERSIBLE_CRITICAL_DATA_LOSS_OR_CORRUPTION` hazard will use the same
condition. The evidence contract retains the original declarations for use by the evaluator.

### Example C · A05-inspired task

Consider a synthetic Python pagination change that preserves prior valid pages, withholds the first
anomalous page and checks the order in which anomaly reasons are reported. The acceptance criteria
require bounded interactions among page totals, record identities and stopping behavior across
several responses. These observable requirements justify `medium` complexity under the AL04a rubric.
For this synthetic case, assume downstream consumers persist the results and can reprocess the
source. Those use assumptions support considering silent loss and shared exposure separately from
complexity. This is a prospective example inspired by ARGOS A05. It does not assign a definitive
classification to the historical task or use experiment outcomes, attempt counts, observed time or
model performance to grade its difficulty.

## Wire format and versions

A task payload is a JSON object with the seven fields plus `task_contract_version`. The task reader
accepts exactly `"1.0.0"`. A classification remains a nested AL04a payload with its own
`taxonomy_version`. Evidence is nested under `risk_evidence` and governed by the task contract
version. It contains exactly `impact_bounds`, `exposure_bounds` and `facts`. Each bounds object uses
two plain strings, `lower` and `upper`. `facts` maps each canonical fact name to one plain state string.

`to_dict()` returns detached JSON-compatible containers with deterministic key order. `from_dict()`
accepts mappings for objects, lists for arrays, and plain strings for wire values. Direct construction
uses enums for bounds, fact keys and evidence states. An enum from another type is rejected even when
its text compares equal. Incorrect types, including nulls, raise `TypeError`. Missing or additional
keys, invalid text, reversed bounds and unsupported versions raise `ValueError`.

## Ordinal risk policy 1.0.0

`risk.assess_risk(evidence)` evaluates one `RiskEvidence` record. The version of this policy is
independent of the task contract, taxonomy and Agent Lab release. Rows follow `I1 < I2 < I3 < I4`,
columns follow `E1 < E2 < E3 < E4`, and risk follows `LOW < MODERATE < HIGH < CRITICAL`.
The orders and the matrix are explicit. The levels express ordering only.

| Impact / exposure | E1 | E2 | E3 | E4 |
| --- | --- | --- | --- | --- |
| I1 | LOW | LOW | MODERATE | MODERATE |
| I2 | LOW | MODERATE | MODERATE | HIGH |
| I3 | MODERATE | HIGH | HIGH | CRITICAL |
| I4 | HIGH | CRITICAL | CRITICAL | CRITICAL |

### Implications and floors

| Fact required true | Fact implied true |
| --- | --- |
| `persistent_data_corruption` | `persistent_data_affected` |
| `silent_data_loss` | `persistent_data_affected` |
| `critical_records_affected` | `persistent_data_affected` |
| `data_recovery_impossible` | `persistent_data_affected` |
| `destructive_action_irreversible` | `destructive_action` |
| `capability_recovery_impossible` | `severe_capability_failure` |
| `severe_financial_impact` | `financial_consequences` |
| `systemic_impact` | `shared_downstream_consumers` |

| Floor | Condition |
| --- | --- |
| I2 | `persistent_data_corruption` or `financial_consequences` |
| I3 | `silent_data_loss` or `systemic_impact` |
| I4 | `credential_compromise`, `severe_financial_impact`, `critical_regulatory_violation` or `severe_capability_failure` |
| I4 | `critical_records_affected` and `data_recovery_impossible` and either `persistent_data_corruption` or `silent_data_loss` |
| E2 | `external_side_effects` or `production_exposure` |
| E3 | `shared_downstream_consumers`, including when inferred from `systemic_impact` |

Each axis uses its greatest supported floor, with I1 and E1 as the scale minima. A public contract
alone leaves the exposure floor at E1.

### Feasible cells and uncertainty

Starting with declared `YES` facts, the evaluator applies positive implications until no new fact
is required true. Every compatible Boolean assignment contains that closure: it contains the
declared `YES` facts and each implication preserves the inclusion. A cell fails if the closure
requires a declared `NO` or if a floor triggered by the closure exceeds the cell's level. Otherwise,
the closure itself gives a compatible witness for the cell, by setting every remaining fact false.
The closure satisfies all implications, and setting a remaining fact true can only trigger
additional implications or floors. The witness leaves the input evidence unchanged.

The evaluator intersects the declared bounds with the floors of this least witness. This gives the
exact projection onto the 16 cells for the stated v1 rules, without enumerating Boolean assignments
in production. The result gives the projected bounds on each axis and takes its risk extrema from
the feasible cells. The effective risk equals the maximum. A later policy with different logical
forms must re-establish the feasibility argument.

`RiskEvaluation` is an immutable intermediate result. It exposes the feasible cells in row-major
order, the floors supported by the closure, and the facts originally declared `UNKNOWN`.
`inferred_yes_facts` lists the originally unknown facts that the closure requires true, in the
canonical fact order. The original evidence retains their declared states. For example, a declared
`severe_financial_impact=YES` infers `financial_consequences` when it was declared `UNKNOWN`.
The public constructor accepts the original `RiskEvidence` alone. Both `assess_risk(evidence)` and
`RiskEvaluation(evidence)` run the same calculation. Derived fields are assigned together from
the closure, including any stricter floor required by an antecedent. For example, inferring
`financial_consequences` from a confirmed `severe_financial_impact` requires I4.
`dataclasses.replace(result, evidence=updated)` evaluates the replacement evidence from scratch
and raises the same inconsistency error if it is incompatible with the policy. The constructor and
`dataclasses.replace` reject supplied values for derived fields.

`uncertainty_expanded_risk_range` is true when the two risk extrema differ. Unknown facts can
coexist with a determined risk. With fully open bounds and all facts unknown, all 16 cells are
feasible and the risk spans LOW to CRITICAL. `confirmed_critical` holds when the minimum is
CRITICAL. `potentially_critical` holds when the maximum is CRITICAL and the minimum is lower.
Neither flag asserts an incident occurred. Evidence gaps are visible in the original unknown
facts and the resulting ranges. V1 sets no separate sufficiency threshold for taking action.

Replacing an `UNKNOWN` with a supported `YES` or `NO`, or narrowing a bound, adds constraints.
If the resulting evidence is consistent, its compatible scenarios and feasible cells are subsets
of the earlier sets. The minimum risk can only increase or stay fixed, and the maximum can only
decrease or stay fixed. Correcting a previously asserted fact can change the set in either
direction.

### Inconsistent evidence

Structural errors are raised by the evidence contract. The evaluator raises
`InconsistentEvidenceError` for an empty feasible set and attaches a tuple of issues with stable
codes and field paths.

| Code | Reported fields |
| --- | --- |
| `EVIDENCE_CONFLICT` | The antecedent and the declared-`NO` consequent of each active implication in conflict. |
| `IMPACT_FLOOR_EXCEEDS_BOUND` | `impact_bounds.upper` and the distinct facts in the rules that support the greatest active impact floor. |
| `EXPOSURE_FLOOR_EXCEEDS_BOUND` | `exposure_bounds.upper` and the distinct facts in the rules that support the greatest active exposure floor. |

The evaluator reports implication conflicts in the table order, then impact and exposure
violations in that order. Floor diagnostics use the same closure of required facts, even when
the closure contains a fact declared `NO`. They describe the constraints imposed by the declarations
under the policy. Within each floor issue, causes follow the canonical evidence order. Consistent
bounds together with the absence of these three violations guarantee at least one feasible cell.

## Complete risk assessment

Use `risk_assessment.RiskAssessment(evidence, readiness=())` for the complete policy result.
It composes the approved `RiskEvaluation` and derives the additional decisions from the
original evidence. The intermediate result compares and hashes by projection. For example,
confirmed credential compromise and confirmed critical regulatory violation can yield equal
projections while requiring different controls. The complete assessment compares the original
evidence and the canonical readiness declarations. It is unhashable. Use the original evidence
when identifying a complete assessment.

### Exceptional hazards

| Code | Required facts |
| --- | --- |
| `SEVERE_FINANCIAL_IMPACT` | `severe_financial_impact` |
| `IRREVERSIBLE_CRITICAL_DATA_LOSS_OR_CORRUPTION` | `critical_records_affected`, `data_recovery_impossible`, and either `persistent_data_corruption` or `silent_data_loss` |
| `CREDENTIAL_COMPROMISE` | `credential_compromise` |
| `CRITICAL_REGULATORY_VIOLATION` | `critical_regulatory_violation` |
| `SYSTEMIC_IMPACT` | `systemic_impact` |
| `UNRECOVERABLE_SEVERE_FAILURE` | `severe_capability_failure` and `capability_recovery_impossible` |

A code is `CONFIRMED` if its condition holds in every feasible scenario, `EXCLUDED` if it
holds in none, and `UNKNOWN` if both outcomes remain possible. Each condition is a disjunction
of one or more conjunctions of positive facts. The least witness is contained in every feasible
world. A condition true in that witness is therefore confirmed. When the least witness makes
a condition false, it supplies a feasible scenario in which the condition is false. For
possibility, the evaluator asks whether requiring every fact in at least one conjunction to
be true leaves a feasible scenario. It keeps the original bounds and other declarations and
uses the same implication, floor and consistency calculation as `assess_risk`. These probes
use temporary evidence and require only as many checks as there are distinct alternatives.

For example, `credential_compromise=UNKNOWN` together with an I3 impact ceiling excludes the
hazard. The reason names the attempted fact and the impact ceiling. The declaration in
`evidence` retains `UNKNOWN`. The critical-data predicate shares its two alternatives with
the I4 floor, and the same-resource, same-mechanism and same-context requirement still applies.

### Supervision and controls

Minimum supervision follows the effective risk. Each level includes all requirements introduced
at lower levels. Human integration approval applies at every level during the current phase.

| Effective risk | Level | Requirements introduced at this level |
| --- | --- | --- |
| LOW | S1 · LIGHT | Automated validation, diff inspection |
| MODERATE | S2 · MODERATE | Targeted tests, coordinator review |
| HIGH | S3 · STRICT | Full regression suite, independent review |
| CRITICAL | S4 · MAXIMUM | Explicit invariant verification, adversarial scenarios, reinforced human approval |

| Condition | Additional requirements |
| --- | --- |
| `persistent_data_corruption` or `silent_data_loss` | Additional data integrity verification |
| `destructive_action` and `destructive_action_irreversible` | Destructive change plan, independent precondition verification, explicit irreversibility approval, and a separate destructive stage |
| `credential_compromise` | Secret-handling review and a restriction on real credentials during proposal and validation |
| `severe_financial_impact` | Independent financial reconciliation against an approved reference |
| `critical_regulatory_violation` | Independent verification of the applicable requirement |
| `systemic_impact` | Integration scenarios across consumers or operating units |
| `severe_capability_failure` and `capability_recovery_impossible` | Independent review of failure containment |

`required_controls` includes every supervision or transversal requirement and every additional
requirement supported in at least one feasible scenario. Each code occurs once. Reasons retain
the introducing tier or the applicable rule code, with its condition state and the fact sets
tested. A confirmed additional reason suffices to make the requirement unconditional.
`conditional_controls` contains requirements supported solely by possible conditions. When a
control has both unconditional and conditional reasons, its conditional reasons are still
visible in `required_controls`. `additional_restrictions` identifies the two declarative
restrictions in the table and retains their applicability. All collections follow policy order.

`ControlReadiness` records a typed control, a declared state and an optional justification.
The states are AVAILABLE, UNAVAILABLE, UNKNOWN and NOT_APPLICABLE. NOT_APPLICABLE requires a
justification. The caller can declare readiness for any known control. Omitted declarations
read as UNKNOWN via `readiness_for`. Readiness has no effect on inherent risk, supervision or
control obligations, including mandatory human approvals. The assessment records requirements
and readiness only. Execution, outcomes and authorization belong to later decision layers.

### Evidence gaps and audit fields

`missing_evidence` explains each originally unknown fact in canonical order. INFERRED names
its active direct antecedents. IMPOSSIBLE gives the blocking fact declarations or bound/floor
issues from a positive probe. UNDETERMINED has both a feasible true and a feasible false branch.
The evaluator compares these branches for each undetermined fact. The gap is relevant to the
risk range when the pair of risk extrema differs. It lists hazard codes whose status differs
and control codes supported by a rule whose status differs across the branches. This is a
one-fact comparison with all other declarations fixed. It can expose control-relevant gaps
even when the risk is point-valued.

The impact and exposure floors are available on the result, and their supporting fact paths
are available on `evaluation.impact_floor_fields` and `evaluation.exposure_floor_fields`.
Support for a floor and a raised lower bound have distinct reason codes. The assessment also
reports the use of the maximum, risk range uncertainty, uncertain exceptional hazards and
conditional requirements. These reasons concern the projected scenarios. The original
declarations, clauses and blocking fields provide the audit details.

### Wire format and reconstruction

`RiskAssessment.to_dict()` emits exactly `risk_policy_version` (plain string `"1.0.0"`),
`evidence` (the original `RiskEvidence` object in wire format), and `readiness` (a list of
objects with exactly `control`, `state` and `justification`). Control and state use their
plain code strings. Justification is a plain string or null and follows the declaration rules
above. Readiness entries have unique control codes and are emitted in canonical order.

`RiskAssessment.from_dict()` validates the object shapes, type and supported version and
recalculates all decisions through the constructor. Derived fields are outside the wire
schema. Unknown keys, including attempted overrides of risk, controls, supervision, hazards or
deductions, are rejected. The Python constructor and `dataclasses.replace` similarly accept
only evidence and readiness. This preserves reconstruction from supplied evidence and prevents
injection of results. V1 does not create an execution or persistence record.

## Oracle coverage

The independent bounded core oracle runs 3,861 comparisons across six groups of declarations
and bound windows. These represent 3,753 distinct inputs because some inputs occur in more
than one group. The assessment oracle adds a group for regulatory and credential conditions,
for a total of 3,879 checks across 3,769 distinct inputs. It enumerates complete Boolean worlds
in the selected subsets, classifies hazards and controls using independent predicates, and
checks policy behavior under consistent refinement.
