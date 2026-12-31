# Task taxonomy

[Back to Agent Lab](../README.md)

## Purpose

Task classification gives structured contracts, risk assessment, advisory routing, observability and
benchmarks a common vocabulary. Experimental validation starts with Python tasks. The vocabulary also
covers other languages and tasks that have no applicable programming language.

`taxonomy.py` defines and validates classification data using the standard library. It takes a
classification supplied by a caller. There is no automatic classification, model selection,
delegation authorization, risk calculation, execution or persistence in this module.

## Classify before the first delegation

Use the task description, acceptance criteria and technical evidence available before the first
delegation. Two classifiers should receive the same task and evidence when comparing labels. Select
each dimension independently and use `unknown` when the evidence needed to select a value is missing.

Inference output, model choice, attempt count, later success or failure, actual elapsed time and actual
token use are outcomes or execution details. Exclude them from the original classification to avoid
information leakage when estimating model competence. A later reassessment, including one prompted by
an underestimated original classification, must remain distinguishable from the original. The data type
does not record history or timestamps.

## Vocabulary and selection rules

Use one value per dimension. Start with the predominant deliverable and its acceptance criteria. For
multilingual or multidomain work, choose the language or domain whose semantics determine whether the
main deliverable meets those criteria. For example, a SQL query embedded in Python is `sql` when the
deliverable is the query and acceptance depends on its result grain. Use `python` when the deliverable
is Python application behavior and the query is incidental.

- `unknown` means there is insufficient evidence to classify the dimension.
- `other` covers two distinct cases where the classification is known. The category may be absent from
  the vocabulary, such as Rust in `Language`. A known composition may also lack a representable
  predominant value, such as a single change whose Python and TypeScript deliverables are equally
  central to acceptance. The payload does not distinguish these two cases or preserve secondary
  components.
- `not_applicable` means the dimension legitimately does not apply. It is available only in
  `Language`. A conceptual guide without code-dependent acceptance criteria qualifies. Use `unknown`
  when the available evidence does not establish the language.

### Domain

Choose the area whose contract governs acceptance. The implementation language and job title are
insufficient to determine the domain.

| Value | Operational definition |
| --- | --- |
| `software_engineering` | Application or library behavior, software interfaces, or maintenance of software components. |
| `data_engineering` | Ingestion, transformation, storage or delivery where data correctness, integrity or availability governs acceptance. |
| `data_science` | Analysis, statistical methods, modeling or evaluation where scientific or statistical semantics governs acceptance. |
| `automation` | Orchestration or repetition of an operational process where correct execution of the workflow governs acceptance. |
| `other` | Known domain outside the vocabulary or known composition without a representable predominant domain. |
| `unknown` | The available evidence does not identify the domain. |

A Bash workflow accepted on backup order and exit handling is `automation`. A Bash ingestion script
accepted on data completeness and preservation of record identity is `data_engineering`.

### Language

Choose the language whose syntax or semantics the task requires the implementer or reviewer to understand.

| Value | Operational definition |
| --- | --- |
| `python` | The primary artifact depends on Python syntax or behavior. |
| `sql` | The primary artifact depends on SQL query or statement semantics, including dialect-specific SQL. |
| `bash` | The primary artifact depends on Bash shell syntax or behavior. |
| `javascript` | The primary artifact depends on JavaScript syntax or behavior without TypeScript semantics governing acceptance. |
| `typescript` | The primary artifact depends on TypeScript syntax, typing or source-level behavior. |
| `other` | Known language outside the vocabulary or known composition without a representable predominant language. |
| `unknown` | The available evidence does not identify the language. |
| `not_applicable` | A programming or query language is irrelevant to accepting the deliverable. |

### Operation

Choose the action that defines the primary deliverable. A patch can accompany a diagnosis, and an
investigation can be necessary to prepare a fix. A root-cause report with a suggested patch is
`debugging` when the report is the acceptance artifact. Restoring specified behavior for a known defect
is `bug_fix` when the working correction is the acceptance artifact. A known defect can be established
by a reproducible symptom and a clear expected behavior even when its cause still requires investigation.

| Value | Operational definition |
| --- | --- |
| `implementation` | Introduce or change requested behavior, such as adding an option or changing a specification. |
| `review` | Deliver an assessment or findings about existing material against its contract. |
| `debugging` | Investigate an observed failure and identify its cause when the diagnosis is the primary deliverable. |
| `bug_fix` | Correct a known defect and preserve the expected behavior. |
| `testing` | Deliver tests or evidence that checks specified behavior. |
| `refactoring` | Change structure while preserving observable behavior as intended. |
| `documentation` | Deliver explanatory, instructional or reference content. |
| `other` | Known operation outside the vocabulary or known composition without a representable predominant operation. |
| `unknown` | The available evidence does not identify the operation. |

A self-correction attempt does not automatically change the task's original operation. Attempt stages
and task classification are separate concepts. This module describes the task only.

### Complexity

Assess the technical difficulty of completing and verifying the task under the available evidence.
Apply the most demanding criterion supported by that evidence.

| Value | Observable criteria |
| --- | --- |
| `low` | Behavior, cause or expected test results are clear. A known pattern and direct examples or isolated tests are sufficient to deliver and verify the task. |
| `medium` | The task requires tracing a bounded interaction, distinguishing hypotheses within a component, or designing checks for specific boundaries, state transitions or failures. The supplied evidence bounds the investigation. |
| `high` | Acceptance depends on reconciling interdependent invariants or distinguishing plausible causes using integration evidence. Examples include ordering, concurrency or shared state when checking each part in isolation cannot verify the result. |
| `unknown` | The pre-delegation evidence does not establish the technical work needed to deliver and verify the task. |

### Scope

Count the breadth of the primary target of the implementation, review, test or documentation. Count
supporting files only when their own behavior or content is part of that target.

| Value | Operational definition |
| --- | --- |
| `function` | One function or method is the primary target. |
| `module` | One module or equivalent unit, such as one script, is the primary target. |
| `multi_module` | Several delimited modules or equivalent units form the primary target. |
| `project` | The task is cross-cutting and its acceptance is defined at the project level. |
| `other` | The target's breadth is known but falls outside the available scope categories. |
| `unknown` | The available evidence does not establish the breadth. |

Complexity describes technical difficulty. Scope describes breadth. Risk is a separate assessment of
potential adverse consequences and will be evaluated by later policy. A mechanical change repeated
across multiple modules can be `low` and `multi_module`. A single function that must preserve shared
state across concurrent calls can be `high` and `function`. Either case may have different risk
depending on the context in which it will be used.

## Examples

| Task | Domain | Language | Operation | Complexity | Scope |
| --- | --- | --- | --- | --- | --- |
| Review one Python library function and report whether its return values match the API contract for the supplied inputs and expected outputs. | `software_engineering` | `python` | `review` | `low` | `function` |
| Implement a new SQL reporting query in one transformation module. Trace join multiplicity and design partition-boundary checks to ensure one row per customer per day. | `data_engineering` | `sql` | `implementation` | `medium` | `module` |
| Extract helpers in one Bash backup script. Use the supplied isolated fixtures to check that backup order, output and exit codes stay the same. | `automation` | `bash` | `refactoring` | `low` | `module` |
| Use the supplied template to document the specified project-wide software release workflow from preparation through publication. The guide is accepted against the written release checklist and contains no code or commands. | `software_engineering` | `not_applicable` | `documentation` | `low` | `project` |
| Report the root cause of intermittent duplicate records in a pipeline spanning Python ingestion, checkpoint and persistence modules. Use end-to-end traces to distinguish replay from checkpoint timing, since isolated module checks cannot tell which caused the duplicates. | `data_engineering` | `python` | `debugging` | `high` | `multi_module` |
| Fix a known off-by-one SQL partition filter in one ingestion module. Restore the specified inclusive cutoff using the supplied before, at and after cutoff cases. | `data_engineering` | `sql` | `bug_fix` | `low` | `module` |
| Write isolated unit tests for one Python function that estimates sample variance, using the supplied inputs and reference estimates. | `data_science` | `python` | `testing` | `low` | `function` |

## Python and JSON contract

The five dimensions are separate `StrEnum` types. `TaskClassification` is a frozen dataclass with
slots and structural equality. Direct construction requires all five fields, each a member of its
exact enum type. Plain strings and members of another enum are rejected even when they compare equal
as text.

`to_dict()` returns a fresh JSON-compatible dictionary with six plain strings. `from_dict()` accepts a
mapping with precisely these keys. Use the standard library to encode or decode JSON.

```json
{
  "taxonomy_version": "1.0.0",
  "domain": "software_engineering",
  "language": "python",
  "operation": "review",
  "complexity": "low",
  "scope": "function"
}
```

| Input | Result |
| --- | --- |
| Non-mapping, non-plain-string keys or values, including nulls and enum objects in a mapping | `TypeError` |
| Wrong field type in direct construction | `TypeError` |
| Missing or additional fields in the mapping | `ValueError` |
| Unrecognized text, including different capitalization or added whitespace | `ValueError` |
| Textual version other than `1.0.0` | `ValueError` |
| Explicit `unknown`, `other` or `not_applicable` in a dimension that defines it | Accepted and preserved in a JSON round-trip |

All dimensions can explicitly be `unknown`. The reader does not infer values or enforce compatibility
between dimensions. A valid payload describes a task and confers no eligibility for delegation.

## Versioning and limitations

The taxonomy version is independent of the Agent Lab release version. Canonical strings have explicit
values, and their operational meanings are part of the versioned contract.

| Change | Version increment |
| --- | --- |
| Editorial correction without a change in meaning | Patch |
| Vocabulary extension preserving the meanings of existing categories | Minor |
| Removal, semantic redefinition or incompatible structural change | Major |

The current reader accepts exactly `1.0.0`. A future version must declare which older records it can
read. The version number alone does not grant compatibility. There is no version negotiation or
migration in this module.

The single value per dimension loses secondary categories and conflates the two documented uses of
`other`. Complexity and predominance require a judgment from the available evidence. The module
validates the structure of a judgment, while agreement between classifiers depends on consistent use of
the definitions and comparable input evidence.
