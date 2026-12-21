
# POL-005: Patient Merge and Remediation Policy

## Document Control

| Attribute | Value |
|---|---|
| Policy ID | POL-005 |
| Policy Name | Patient Merge and Remediation Policy |
| Domain | Healthcare Master Patient Index |
| Document Type | Synthetic Governance Policy |
| Version | 1.0 |
| Status | Approved for Project Use |
| Owner | Enterprise Data Governance |
| Applies To | Patient identity remediation workflows |
| Related Policies | POL-002, POL-003, POL-004, POL-006 |

---

## 1. Purpose

This policy defines the controlled process for resolving confirmed duplicate patient records through an approved remediation proposal.

The purpose is to ensure that patient identity remediation is:

- Based on an investigated and human-confirmed duplicate relationship.
- Supported by a documented golden record proposal.
- Reviewed and approved before database modification.
- Executed through a controlled, transactional process.
- Traceable through identity cross-references and audit records.
- Verifiable after execution.
- Reversible through a separately governed process where required.

The policy prevents uncontrolled patient-record updates, deletion of source identities, and automatic merging based solely on matching scores.

## 2. Scope

This policy applies to the project's patient master data remediation workflow, including:

- Duplicate review case creation.
- Duplicate confirmation.
- Golden record proposal creation.
- Proposal submission and approval.
- Controlled execution of approved proposals.
- Identity cross-reference creation.
- Execution audit and post-execution verification.
- Failure handling and retry prevention.

This policy does not authorize:

- Automatic confirmation of duplicate patients.
- Arbitrary SQL execution by an AI agent.
- Direct database modification by the language model.
- Unapproved updates to patient records.
- Automatic deletion of non-survivor source records.
- Uncontrolled changes to existing identity mappings.

## 3. Definitions

### 3.1 Duplicate Review Case

A governed case representing two patient identities that have been identified as potential duplicates and submitted for human review.

### 3.2 Confirmed Duplicate

A pair of patient identities that a data steward has explicitly reviewed and confirmed to represent the same individual.

### 3.3 Remediation Proposal

A versioned record containing the proposed survivor identity, patient snapshots, golden record values, field-level provenance, and review metadata.

### 3.4 Survivor

The source patient record selected to remain the canonical patient identity after remediation.

### 3.5 Non-Survivor

The other source patient identity in the confirmed duplicate pair. Its source record is preserved and mapped to the survivor's golden identity.

### 3.6 Controlled Remediation

The approved, transactional process that applies the stored golden record values to the survivor and creates the required identity cross-references.

### 3.7 Execution Audit

An immutable record of a successful remediation execution, including relevant before-and-after snapshots and the applied golden record.

## 4. Remediation Principles

All remediation activities must follow these principles:

1. Human confirmation: a matching score alone cannot authorize remediation.
2. Explicit survivor selection: the survivor must be one of the two identities in the confirmed duplicate case.
3. Maker-checker separation: the proposal creator cannot approve their own proposal.
4. Snapshot integrity: source records must remain consistent with the snapshots used to prepare the approved proposal.
5. Controlled execution: only an approved proposal may be executed.
6. Source preservation: the non-survivor patient record must remain unchanged.
7. Traceability: both source identities must remain identifiable after remediation.
8. Atomicity: patient update, identity mappings, proposal status, and execution audit must commit together.
9. Verification: successful execution must be verified before it is reported as complete.
10. No autonomous modification: AI-generated recommendations do not constitute approval or execution authorization.

## 5. Preconditions for Remediation

A remediation proposal may be created only when:

- A duplicate review case exists.
- The review case has status `CONFIRMED_DUPLICATE`.
- Both patient identities are valid source-qualified identities.
- Both source patient records exist.
- A survivor has been explicitly selected from the confirmed pair.
- No conflicting active remediation proposal exists for the same pair.
- The proposal can preserve the source snapshots and field-level provenance.

A proposal must not be created from a case with status:

- `PENDING_REVIEW`
- `REJECTED`
- `NEEDS_MORE_INFORMATION`

A case requiring additional information must return to investigation or review before remediation can proceed.

## 6. Remediation Proposal Lifecycle

The proposal lifecycle uses the following statuses:

| Status | Meaning |
|---|---|
| `DRAFT` | Proposal has been created but not submitted. |
| `PENDING_APPROVAL` | Proposal has been submitted and is awaiting an authorized reviewer. |
| `APPROVED` | An eligible reviewer has approved the proposal. |
| `REJECTED` | An eligible reviewer has rejected the proposal. |
| `EXECUTED` | Controlled remediation completed successfully. |
| `FAILED` | Reserved for a separately governed failure-recording process. |
| `SUPERSEDED` | Proposal has been replaced by a newer proposal or withdrawn through governance. |

Permitted transitions implemented by the project include:

- `DRAFT` → `PENDING_APPROVAL`
- `PENDING_APPROVAL` → `APPROVED`
- `PENDING_APPROVAL` → `REJECTED`
- `DRAFT` → `SUPERSEDED`
- `PENDING_APPROVAL` → `SUPERSEDED`
- `APPROVED` → `SUPERSEDED`
- `APPROVED` → `EXECUTED`

An executed proposal is terminal in the current workflow. It must not be submitted, approved, rejected, or executed again.

The `FAILED` status is part of the proposal status vocabulary, but it must not be interpreted as permission to bypass the controlled execution workflow.

## 7. Proposal Submission and Approval

### 7.1 Submission

A proposal must be explicitly submitted before it can be reviewed for approval.

Submission must:

- Identify the submitting actor.
- Transition the proposal from `DRAFT` to `PENDING_APPROVAL`.
- Record the submission event in the proposal audit history.
- Preserve the proposal's golden record and source snapshots.

### 7.2 Approval

Only an active reviewer with one of the following roles may approve a proposal:

- `SENIOR_DATA_STEWARD`
- `MDM_ADMIN`

Approval must:

- Apply only to a proposal in `PENDING_APPROVAL`.
- Be performed by a reviewer other than the proposal creator.
- Record the reviewer reference.
- Record decision notes where supplied.
- Transition the proposal to `APPROVED`.
- Write an approval audit event in the same transaction.

### 7.3 Rejection

An eligible reviewer may reject a pending proposal.

Rejection must:

- Record the reviewer reference.
- Record decision notes where supplied.
- Transition the proposal to `REJECTED`.
- Write a rejection audit event transactionally.

A rejected proposal must not be executed.

## 8. Controlled Execution Requirements

### 8.1 Execution Authorization

The execution service must verify that:

- The proposal exists.
- Its current status is `APPROVED`.
- The proposal contains valid patient identities.
- The survivor is one of the two proposal identities.
- The stored golden record contains the expected attributes.
- Both source patient records still exist.
- Neither identity already has a conflicting identity cross-reference.
- The source records still match the approved proposal snapshots.

No execution may proceed if any validation fails.

### 8.2 Snapshot Validation

The proposal stores snapshots of both source patient records.

Immediately before updating a patient record, the execution service must compare the current database records with the stored snapshots.

If either source record has changed since proposal creation, execution must be rejected.

The proposal must not silently overwrite newer source data.

A changed record requires investigation and, where appropriate, a new proposal version and approval.

### 8.3 Golden Record Application

Execution must apply the golden record stored in the approved proposal.

The execution service must not recalculate survivorship decisions or request the language model to generate replacement patient values during execution.

The applied values must correspond to the approved golden record.

### 8.4 Survivor Update

Only the selected survivor record may be updated.

Only the attributes included in the approved golden record may be changed through this remediation operation.

The update must be restricted to the exact source-system and source-patient identity of the survivor.

### 8.5 Non-Survivor Preservation

The non-survivor source record must remain unchanged.

The current remediation workflow must not:

- Delete the non-survivor record.
- Overwrite its attributes.
- Deactivate it automatically.
- Remove its source-system identity.
- Rewrite its original source history.

The non-survivor remains available for traceability and source-system reconciliation.

## 9. Identity Cross-Reference Creation

After updating the survivor, the execution transaction must create two identity cross-reference records.

### 9.1 GOLDEN Relationship

The survivor identity must have a self-referencing mapping:

| Field | Value |
|---|---|
| Source identity | Survivor identity |
| Golden identity | Same survivor identity |
| Relationship type | `GOLDEN` |

### 9.2 ALIAS Relationship

The non-survivor identity must point directly to the survivor:

| Field | Value |
|---|---|
| Source identity | Non-survivor identity |
| Golden identity | Survivor identity |
| Relationship type | `ALIAS` |

### 9.3 Mapping Requirements

The cross-reference records must:

- Correspond to the two identities in the approved proposal.
- Point to the explicitly approved survivor.
- Reference the remediation proposal.
- Record the actor responsible for execution.
- Be inserted in the same transaction as the survivor update.
- Respect the uniqueness constraint on source identity.
- Preserve source and golden identity references.

A source identity must not be assigned conflicting golden identities.

The current resolver expects aliases to point directly to a valid `GOLDEN` identity. Alias chains and cycles are invalid.

## 10. Transaction and Concurrency Safety

The following actions must be committed as one database transaction:

1. Lock and validate the approved proposal.
2. Lock both patient records.
3. Validate the stored snapshots.
4. Validate that no conflicting identity mappings exist.
5. Update the survivor.
6. Insert the `GOLDEN` cross-reference.
7. Insert the `ALIAS` cross-reference.
8. Change the proposal status to `EXECUTED`.
9. Insert the execution audit record.
10. Read back and verify the execution audit.

If any operation fails, the transaction must roll back.

A partial execution must never be reported as successful.

The identity-mapping advisory lock must be acquired exclusively by remediation execution. This coordinates execution with workflows that resolve identities using the corresponding shared lock.

All future identity-mapping writers must follow the same locking convention.

## 11. Audit Requirements

A successful execution must create an execution audit record containing:

- Proposal identifier.
- Actor reference.
- Before snapshot of patient A.
- Before snapshot of patient B.
- After snapshot of the survivor.
- Applied golden record.
- Created cross-reference records.
- Execution timestamp.

The audit record must be committed in the same transaction as the remediation.

The execution audit must provide sufficient evidence to establish:

- Which proposal was executed.
- Which source records were involved.
- Which record survived.
- Which values were applied.
- Which identity mappings were created.
- Which actor initiated execution.

Failed transactions must not leave partial successful-execution audit records.

A separate failure-attempt logging mechanism may be introduced in a future iteration, but it must not compromise transactional rollback.

## 12. Post-Execution Verification

After execution, the system must verify that:

- The proposal status is `EXECUTED`.
- The survivor contains the approved golden record values.
- The non-survivor remains unchanged.
- One valid `GOLDEN` mapping exists for the survivor.
- One valid `ALIAS` mapping exists for the non-survivor.
- Both mappings point to the approved survivor.
- An execution audit record exists.
- The audit record corresponds to the executed proposal.

The duplicate review workflow must recognize the identity mappings and avoid reopening an already resolved identity relationship as a new duplicate.

## 13. Failure Handling and Retry Safety

The execution process must fail safely.

Examples of conditions that must prevent execution include:

- Proposal is not approved.
- Proposal does not exist.
- Patient record is missing.
- Patient snapshot has changed.
- Golden record is malformed.
- Survivor identity is not part of the proposal.
- Identity mapping already exists.
- A database constraint is violated.
- Audit creation fails.
- Execution verification fails.

A failed transaction must leave the patient records, mappings, proposal status, and successful execution audit unchanged.

A retry must not create duplicate mappings or execute an already executed proposal.

Errors returned to an agent or user should explain that execution was not completed without exposing credentials or sensitive internal database details.

## 14. AI Agent Restrictions

The AI agent may:

- Explain remediation policies.
- Summarize investigation evidence.
- Explain golden record proposals.
- Identify missing approval steps.
- Recommend that a proposal be reviewed.
- Report the status of a remediation workflow using approved read-only tools.

The AI agent must not:

- Generate arbitrary SQL for execution.
- Directly update patient records.
- Insert identity cross-reference rows.
- Approve its own recommendations.
- Bypass maker-checker controls.
- Change proposal status without an authorized workflow.
- Execute remediation based only on conversational instructions.

Any future agent-triggered remediation must invoke a narrowly scoped application service that independently enforces every validation and approval requirement in this policy.

## 15. Reversal and Re-Parenting

The current workflow does not implement automatic reversal of completed remediation.

If a completed identity resolution is later found to be incorrect, the issue must be escalated for a separately designed and approved correction process.

A future re-parenting workflow must:

- Require explicit governance approval.
- Preserve the historical mapping and audit trail.
- Prevent alias chains and cycles.
- Update affected aliases in a controlled transaction.
- Use the same exclusive identity-mapping lock.
- Verify the resulting canonical identity relationships.

Direct manual edits to cross-reference rows are prohibited.

## 16. Responsibilities

### Data Engineering

- Maintain transactional remediation services.
- Enforce snapshot and identity validation.
- Maintain audit and cross-reference integrity.
- Provide automated tests for failure and retry scenarios.

### Data Stewards

- Review duplicate evidence.
- Confirm or reject duplicate relationships.
- Select the survivor.
- Review golden record values and provenance.
- Submit proposals for approval where authorized.

### Senior Data Stewards and MDM Administrators

- Review pending remediation proposals.
- Enforce maker-checker separation.
- Approve or reject proposals.
- Provide review notes.

### Enterprise Data Governance

- Own remediation policy.
- Define permitted remediation practices.
- Review exceptions and proposed policy changes.

## 17. Policy Examples

### Example 1: Unapproved Proposal

A proposal is in `PENDING_APPROVAL`.

Execution is rejected because the proposal has not reached `APPROVED`.

### Example 2: Stale Patient Snapshot

A phone number changes after proposal creation but before execution.

The current record no longer matches the stored snapshot. Execution is rejected and no patient update is committed.

### Example 3: Successful Remediation

Two source identities have been confirmed as duplicates.

The proposal is approved by an eligible reviewer who is not its creator.

Execution updates only the survivor, preserves the non-survivor, creates `GOLDEN` and `ALIAS` mappings, marks the proposal `EXECUTED`, and writes an execution audit record.

### Example 4: Existing Mapping

One of the patient identities already has a cross-reference.

Execution is rejected to prevent conflicting identity relationships.

### Example 5: Audit Failure

The survivor update succeeds within the transaction, but execution audit insertion fails.

The entire transaction rolls back. The survivor remains unchanged, no mappings remain, and the proposal is not marked executed.

## 18. Related Policies

- POL-002: Duplicate Patient Identification Policy
- POL-003: Patient Identity Resolution Policy
- POL-004: Golden Record and Survivorship Policy
- POL-006: Data Steward Approval and Governance Policy

## 19. Version History

| Version | Date | Description |
|---|---|---|
| 1.0 | 2026-12-19 | Initial synthetic project policy. |