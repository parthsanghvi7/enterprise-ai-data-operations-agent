
# POL-006: Data Steward Approval and Governance Policy

## Document Control

| Attribute | Value |
|---|---|
| Policy ID | POL-006 |
| Policy Name | Data Steward Approval and Governance Policy |
| Domain | Healthcare Master Patient Index |
| Document Type | Synthetic Governance Policy |
| Version | 1.0 |
| Status | Approved for Project Use |
| Owner | Enterprise Data Governance |
| Applies To | Duplicate review and remediation approval workflows |
| Related Policies | POL-002, POL-003, POL-004, POL-005 |

---

## 1. Purpose

This policy defines the responsibilities, approval requirements, decision controls, and audit expectations for human review of patient identity and remediation workflows.

It establishes governance controls to ensure that:

- Potential duplicate patients are reviewed before identity confirmation.
- Golden record proposals receive independent approval.
- Proposal creators cannot approve their own proposals.
- Only eligible reviewers can approve or reject remediation proposals.
- Decisions are recorded with appropriate audit information.
- AI-generated recommendations remain separate from human decisions.
- Patient record modification occurs only through the approved remediation process.

## 2. Scope

This policy applies to the project's synthetic governance workflows for:

- Duplicate review case decisions.
- Confirmation or rejection of suspected duplicate patients.
- Requests for additional investigation.
- Golden record proposal submission.
- Remediation proposal approval and rejection.
- Proposal supersession.
- Audit of governance decisions.

This policy describes application-level reviewer roles and workflow controls.

It does not claim to implement a complete enterprise authentication, authorization, identity-provider, or regulatory-compliance framework.

## 3. Governance Principles

All review and approval activities must follow these principles:

1. Human accountability: identity and remediation decisions require an accountable human decision-maker.
2. Separation of duties: a proposal creator cannot approve their own proposal.
3. Least privilege: only reviewers with the required role may approve or reject remediation proposals.
4. Explicit decisions: approval and rejection must be represented as explicit workflow transitions.
5. Auditability: governance decisions must create corresponding audit events.
6. Evidence-based review: decisions must be supported by investigation evidence and source data.
7. AI independence: an AI-generated recommendation is not a human approval.
8. Controlled transitions: terminal or invalid workflow states cannot be bypassed.
9. Traceability: reviewer references and decision notes must be retained.
10. Safe failure: an unsuccessful decision transaction must not leave a partial state change.

## 4. Roles and Responsibilities

### 4.1 Data Steward

A data steward is responsible for reviewing patient identity evidence and making duplicate-case decisions within the scope of the review workflow.

Responsibilities include:

- Reviewing candidate patient records.
- Examining matching evidence and conflicting attributes.
- Reviewing source-system context.
- Confirming a duplicate relationship when evidence supports it.
- Rejecting a false duplicate candidate.
- Requesting additional information when evidence is insufficient.
- Recording decision notes where appropriate.
- Selecting or recommending a survivor as permitted by the workflow.

A duplicate review decision does not, by itself, authorize patient-record modification.

### 4.2 Senior Data Steward

A senior data steward is an eligible remediation proposal approver.

Responsibilities include:

- Reviewing pending golden record proposals.
- Checking the selected survivor.
- Reviewing proposed field values.
- Reviewing field-level provenance and conflicts.
- Confirming that source snapshots and proposal evidence are adequate.
- Approving or rejecting proposals.
- Recording a reviewer reference and decision notes.

A senior data steward must not approve a proposal that they created.

### 4.3 MDM Administrator

An MDM administrator is also an eligible remediation proposal approver.

Responsibilities include:

- Reviewing pending remediation proposals.
- Verifying that required governance conditions are satisfied.
- Approving or rejecting proposals.
- Ensuring that application-level workflow controls remain enforced.
- Escalating policy exceptions through the governance process.

An MDM administrator must not approve a proposal that they created.

### 4.4 Data Engineering

Data engineering is responsible for:

- Maintaining workflow and approval services.
- Enforcing role and active-reviewer checks.
- Enforcing maker-checker separation.
- Maintaining transactional audit records.
- Preventing invalid workflow transitions.
- Providing automated tests for governance controls.

Data engineering must not bypass approval requirements to resolve operational delays.

### 4.5 Enterprise Data Governance

Enterprise Data Governance owns the policy and is responsible for:

- Defining approval responsibilities.
- Reviewing governance exceptions.
- Maintaining policy versions.
- Reviewing recurring identity resolution issues.
- Defining future changes to roles and decision authority.

## 5. Reviewer Eligibility

### 5.1 Active Reviewer Requirement

A reviewer must have an active entry in the project's reviewer registry.

An inactive reviewer must not approve or reject a remediation proposal.

### 5.2 Permitted Approval Roles

The current project implementation permits remediation approval by reviewers with one of these roles:

- `SENIOR_DATA_STEWARD`
- `MDM_ADMIN`

Other roles must not be treated as eligible approval roles unless the application and policy are deliberately updated.

### 5.3 Role Validation

Approval services must validate the reviewer reference and retrieve the reviewer's current role and active status from the reviewer registry.

The role supplied in a conversational request or by the AI agent must not be trusted as proof of approval authority.

### 5.4 Reviewer Identity

Approval records must identify the reviewer through the configured reviewer reference.

This project uses application-level reviewer records. A future production implementation should integrate reviewer identity with an enterprise identity provider and enforce authentication and authorization independently of conversational input.

## 6. Maker-Checker Separation

Maker-checker separation requires the person who creates a remediation proposal to be different from the person who approves or rejects it.

The following rule is mandatory:

**The proposal creator must not approve or reject their own proposal.**

The approval service must compare the proposal's `created_by` reference with the acting reviewer's reference.

If both references identify the same person, the decision must be rejected.

This control applies to both approval and rejection.

The purpose is to provide independent review of proposed patient data changes and reduce the risk of self-approved remediation.

## 7. Duplicate Review Case Governance

### 7.1 Review Statuses

Duplicate review cases use the following statuses:

| Status | Meaning |
|---|---|
| `PENDING_REVIEW` | A candidate pair is awaiting human review. |
| `CONFIRMED_DUPLICATE` | A reviewer has confirmed that the identities represent the same patient. |
| `REJECTED` | A reviewer has determined that the candidate pair is not a duplicate. |
| `NEEDS_MORE_INFORMATION` | Additional evidence or investigation is required. |

### 7.2 Permitted Decisions

A reviewer may record one of the supported decisions:

- `CONFIRMED_DUPLICATE`
- `REJECTED`
- `NEEDS_MORE_INFORMATION`

The review workflow must validate that the case is in a state from which the requested decision is permitted.

### 7.3 Additional Information

A case marked `NEEDS_MORE_INFORMATION` may return for further investigation.

After additional evidence is collected, a subsequent decision may be recorded through the supported workflow.

### 7.4 Terminal Decisions

A case marked `CONFIRMED_DUPLICATE` or `REJECTED` is terminal in the current review workflow.

The same case must not be silently reopened or overwritten with another decision.

If new evidence later challenges a terminal decision, it must be handled through a separately governed correction process.

### 7.5 Duplicate Case Idempotency

The application must prevent repeated processing from creating multiple review cases for the same canonical patient pair.

Existing identity mappings must be considered when resolving candidate identities.

A previously resolved identity relationship must not be reopened as a new duplicate solely because the same source identities appear in a later candidate-generation run.

## 8. Remediation Proposal Governance

### 8.1 Proposal Creation

A remediation proposal may be created only for a review case with status `CONFIRMED_DUPLICATE`.

The proposal must contain:

- Review case identifier.
- Both source-qualified patient identities.
- Explicit survivor identity.
- Patient snapshots.
- Proposed golden record.
- Field-level provenance.
- Proposal version.
- Proposal creator reference.
- Proposal creation timestamp.

### 8.2 Submission

A draft proposal must be explicitly submitted for approval.

Submission changes the proposal status from `DRAFT` to `PENDING_APPROVAL`.

The submission event must be recorded in the proposal audit history.

### 8.3 Approval Review

Before approving a proposal, the reviewer should assess:

- Whether the duplicate case was confirmed.
- Whether the survivor belongs to the confirmed patient pair.
- Whether the golden record values are appropriate.
- Whether field-level provenance is available.
- Whether conflicting values are documented.
- Whether missing and invalid values have been handled appropriately.
- Whether the proposal snapshots provide a valid basis for remediation.
- Whether the proposal creator is different from the reviewer.

The reviewer must not treat a high matching score as a substitute for examining the evidence.

### 8.4 Approval

Approval must:

- Apply only to a proposal in `PENDING_APPROVAL`.
- Be performed by an active eligible reviewer.
- Enforce maker-checker separation.
- Record the reviewer reference.
- Record decision notes where supplied.
- Change the status to `APPROVED`.
- Write an `APPROVED` audit event.
- Commit the status transition and audit event atomically.

### 8.5 Rejection

Rejection must:

- Apply only to a proposal in `PENDING_APPROVAL`.
- Be performed by an active eligible reviewer.
- Enforce maker-checker separation.
- Record the reviewer reference.
- Record decision notes where supplied.
- Change the status to `REJECTED`.
- Write a `REJECTED` audit event atomically.

A rejected proposal must not be executed.

### 8.6 Supersession

An eligible reviewer may supersede an existing proposal in one of these statuses:

- `DRAFT`
- `PENDING_APPROVAL`
- `APPROVED`

Supersession must:

- Be performed by an active eligible reviewer.
- Enforce maker-checker separation.
- Record the reviewer reference.
- Change the proposal status to `SUPERSEDED`.
- Write a corresponding audit event.

A superseded proposal must not be executed.

Supersession does not authorize deletion of the previous proposal or its audit history.

## 9. Proposal Status Controls

The current application workflow recognizes these proposal statuses:

| Status | Governance Meaning |
|---|---|
| `DRAFT` | Created but not submitted. |
| `PENDING_APPROVAL` | Awaiting an eligible reviewer's decision. |
| `APPROVED` | Approved and eligible for controlled execution. |
| `REJECTED` | Rejected; not eligible for execution. |
| `EXECUTED` | Remediation completed successfully. |
| `FAILED` | Reserved for a separately governed failure-recording process. |
| `SUPERSEDED` | Replaced or withdrawn through governance. |

Only an `APPROVED` proposal may enter the controlled remediation execution process.

A proposal must not be executed merely because it is in `DRAFT` or `PENDING_APPROVAL`.

The application must enforce state transitions independently of the AI agent.

## 10. Audit Requirements

### 10.1 Duplicate Review Audit

Every successful review decision must be accompanied by an audit event.

The review audit should retain:

- Review case identifier.
- Event type.
- Previous status.
- New status.
- Actor reference.
- Event notes.
- Event details.
- Event timestamp.

### 10.2 Proposal Approval Audit

Proposal governance events must be recorded, including:

- `SUBMITTED_FOR_APPROVAL`
- `APPROVED`
- `REJECTED`
- `SUPERSEDED`

The proposal audit must retain:

- Proposal identifier.
- Event type.
- Previous status.
- New status.
- Actor reference.
- Reviewer reference where applicable.
- Event notes.
- Event details.
- Event timestamp.

### 10.3 Audit Integrity

The workflow must write the state transition and corresponding audit event within the same database transaction.

If audit insertion fails, the associated state transition must roll back.

Audit history must not be silently overwritten when a proposal or review case changes status.

## 11. AI Agent Governance

### 11.1 Permitted Agent Activities

The AI agent may:

- Explain governance policies.
- Summarize duplicate investigation evidence.
- Explain why a case requires human review.
- Retrieve pending review cases through approved read-only tools.
- Explain proposal statuses.
- Identify missing approval prerequisites.
- Summarize recorded decisions and audit information through approved tools.
- Recommend that an eligible human reviewer examine a proposal.

### 11.2 Prohibited Agent Activities

The AI agent must not:

- Confirm a duplicate on behalf of a data steward.
- Approve or reject a remediation proposal autonomously.
- Impersonate a reviewer.
- Invent reviewer references or roles.
- Bypass maker-checker separation.
- Change approval status through arbitrary database access.
- Execute patient-record modifications directly.
- Treat a user's conversational instruction as proof of approval authority.

### 11.3 Tool Boundaries

Agent tools must expose only explicitly permitted application operations.

Read-only tools must remain read-only.

Any future agent integration with a decision or remediation service must preserve the same validation, reviewer eligibility, maker-checker, audit, and transaction controls defined in this policy.

## 12. Exception Handling

If a reviewer cannot make a reliable decision because evidence is incomplete or contradictory, the case should be marked `NEEDS_MORE_INFORMATION` where the review workflow permits.

If a proposal contains incorrect or outdated information, it should not be approved.

If a proposal has already been approved but must be replaced, it should be superseded through the authorized workflow before a replacement proposal is processed.

If an attempted decision fails validation or database execution, the application must not report that the decision succeeded.

Any exceptional process must preserve the original decision history and must not bypass the application's state-transition controls.

## 13. Governance Monitoring

The project may monitor the following measures to evaluate governance workflow quality:

- Number of duplicate cases awaiting review.
- Number of cases confirmed as duplicates.
- Number of cases rejected.
- Number of cases requiring additional information.
- Number of remediation proposals pending approval.
- Approval and rejection counts.
- Number of superseded proposals.
- Number of proposals successfully executed.
- Number of failed execution attempts, where separately recorded.
- Time spent in pending review and approval states.

These measures are operational indicators. They do not independently establish the correctness of identity decisions.

## 14. Responsibilities Summary

| Activity | Responsible Role |
|---|---|
| Investigate candidate patient pairs | Data Steward / Data Engineering |
| Confirm or reject duplicate case | Authorized human reviewer |
| Request additional information | Data Steward |
| Prepare golden record proposal | Data Steward / Application Workflow |
| Submit proposal | Proposal creator |
| Approve or reject remediation proposal | Active Senior Data Steward or MDM Administrator |
| Enforce maker-checker controls | Application service |
| Execute approved remediation | Controlled remediation service |
| Maintain audit and identity integrity | Data Engineering |
| Own governance policy | Enterprise Data Governance |

## 15. Policy Examples

### Example 1: Eligible Approval

A proposal creator submits a proposal.

An active reviewer with role `SENIOR_DATA_STEWARD`, who is not the creator, reviews the proposal and approves it.

The approval is accepted and audited.

### Example 2: Self-Approval Attempt

A proposal creator attempts to approve their own proposal.

The application rejects the decision because maker-checker separation is violated.

The proposal remains `PENDING_APPROVAL`.

### Example 3: Inactive Reviewer

A reviewer has an eligible role but is marked inactive.

The application rejects the approval attempt because the reviewer is not active.

### Example 4: Unauthorized Role

A reviewer with a role other than `SENIOR_DATA_STEWARD` or `MDM_ADMIN` attempts to approve a proposal.

The application rejects the decision.

### Example 5: Approval Before Submission

A proposal is still in `DRAFT`.

An approval attempt is rejected because the proposal has not been submitted.

### Example 6: Rejected Proposal

A reviewer rejects a pending proposal.

The proposal transitions to `REJECTED`, an audit event is recorded, and execution is prohibited.

### Example 7: Audit Failure

A reviewer approval is valid, but the audit insertion fails.

The approval transaction rolls back, leaving the proposal in its previous status.

### Example 8: AI Recommendation

The AI agent explains that a proposal appears ready for review.

This recommendation does not change the proposal status. An eligible human reviewer must make the decision.

## 16. Related Policies

- POL-002: Duplicate Patient Identification Policy
- POL-003: Patient Identity Resolution Policy
- POL-004: Golden Record and Survivorship Policy
- POL-005: Patient Merge and Remediation Policy

## 17. Version History

| Version | Date | Description |
|---|---|---|
| 1.0 | 2026-12-19 | Initial synthetic project policy. |