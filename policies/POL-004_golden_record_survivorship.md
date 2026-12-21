
# POL-004: Golden Record and Survivorship Policy

## Document Control

| Attribute | Value |
|---|---|
| Document ID | POL-004 |
| Document Title | Golden Record and Survivorship Policy |
| Organization | Meridian Health Network |
| Document Version | 1.0 |
| Document Status | APPROVED |
| Effective Date | 2026-01-01 |
| Document Owner | Enterprise Data Governance |
| Review Frequency | Annually |

---

## 1. Purpose

This policy defines the principles and rules used to construct a proposed golden patient record when two source records have been confirmed to represent the same individual.

Its purpose is to establish a consistent, traceable and reviewable method for selecting patient attribute values while preserving the original source records.

The policy establishes:

- Golden record construction.
- Survivor selection.
- Field-level survivorship.
- Conflict identification.
- Field-level provenance.
- Human review requirements.
- Proposal versioning.
- Controlled application of approved values.

## 2. Scope

This policy applies to golden record proposals generated for confirmed duplicate patient records.

It covers the following patient attributes:

- First name.
- Middle name.
- Last name.
- Date of birth.
- Gender.
- Phone number.
- Email address.
- Address.
- City.
- State.
- Postal code.

This policy governs proposal generation and survivorship decisions.

It does not independently authorize patient record modification.

## 3. Definitions

### 3.1 Golden Record

A golden record is the proposed consolidated representation of a patient using selected attribute values from the confirmed source records.

It represents the enterprise's proposed authoritative patient information after identity resolution.

### 3.2 Survivor Record

The survivor record is the source patient record selected to retain its original source-qualified identity as the canonical patient identity.

### 3.3 Non-Survivor Record

The non-survivor record is the other source patient record involved in the confirmed duplicate relationship.

Its source record must remain preserved after controlled remediation.

### 3.4 Survivorship

Survivorship is the process of selecting an appropriate value for each golden record attribute from the available source records.

### 3.5 Field-Level Provenance

Field-level provenance identifies the source record from which each proposed golden record attribute value originated.

### 3.6 Conflict Field

A conflict field is an attribute for which the source records contain different values requiring consideration during golden record construction.

## 4. Golden Record Principles

The following principles govern golden record generation:

1. A golden record proposal may only be generated for a confirmed duplicate review case.
2. The survivor must be explicitly selected.
3. The survivor must be one of the two source-qualified patient identities in the confirmed pair.
4. The proposed golden record must be constructed deterministically.
5. Every proposed field value must have traceable provenance.
6. Conflicting values must be identified and preserved as investigation evidence.
7. Missing and invalid values must not be silently interpreted as valid information.
8. Golden record generation must not modify source patient records.
9. Human approval is required before controlled remediation.
10. The approved proposal, rather than a newly calculated record, is the source of values used during execution.

## 5. Survivor Selection

The survivor is selected during remediation proposal creation.

The survivor must be one of the two patient identities associated with the confirmed duplicate review case.

The selection must be explicitly provided to the proposal creation process and stored with the proposal.

The following rules apply:

- The survivor's source system identifier must be valid.
- The survivor's source patient identifier must be valid.
- The survivor must belong to the confirmed duplicate pair.
- The selected survivor identity must remain unchanged throughout the proposal's approval and execution lifecycle.

The survivor selection must not be inferred solely from matching score, source record ordering or the order in which records were retrieved.

## 6. Golden Record Attributes

The initial golden record implementation includes:

| Attribute | Description |
|---|---|
| first_name | Patient first name |
| middle_name | Patient middle name |
| last_name | Patient last name |
| date_of_birth | Patient date of birth |
| gender | Patient gender |
| phone | Patient contact phone number |
| email | Patient email address |
| address | Patient residential address |
| city | Patient city |
| state | Patient state |
| postal_code | Patient postal code |

The golden record proposal must contain the defined set of attributes.

Each attribute must be represented consistently in the proposal.

## 7. Field-Level Survivorship Rules

Survivorship decisions must be deterministic and reproducible.

### 7.1 Conflicting Values

When both source records contain different values for an attribute, the initial implementation uses the selected survivor's value.

The conflicting value from the other source record must remain available in the original patient record and investigation evidence.

A conflicting value must not be silently treated as incorrect merely because it differs from the survivor's value.

### 7.2 Missing Values

Missing values must be handled using the configured survivorship logic.

The system must distinguish between:

- A value that is present.
- A value that is missing.
- A value that is invalid or unusable.

A missing value must not be interpreted as positive evidence that another source value is correct.

Where the configured survivorship logic selects a usable value from the other source record, its origin must be recorded in field-level provenance.

### 7.3 Agreement Between Source Records

When both source records contain the same normalized value, the proposal must retain the selected value according to the configured deterministic rules.

The proposal must preserve its source attribution.

### 7.4 Invalid Values

Invalid values must not be silently promoted to trusted golden record values.

If a value requires validation or manual clarification, the issue must be recorded for data steward review.

The system must not invent a replacement patient attribute.

### 7.5 Unresolved Conflicts

Where the available information is insufficient to establish a reliable value, the conflict must be retained for human assessment.

The system must not manufacture a value to complete the golden record.

## 8. Field-Level Provenance

Every golden record attribute must have associated provenance.

The provenance must identify the source identity from which the selected value originated.

It should also retain enough information to explain the survivorship decision.

At a minimum, provenance must support identification of:

- Golden record attribute.
- Selected source identity.
- Selected source value.
- Other source value when applicable.
- Reason for the selection.

The proposal must preserve field-level provenance as part of its stored contents.

This information is necessary for:

- Data steward review.
- Approval decisions.
- Audit investigations.
- Explanation of golden record construction.
- Verification after remediation.

## 9. Conflict Identification

The golden record proposal must identify attributes where the two source records contain different values.

Conflicts must be retained even when the configured rule selects the survivor's value.

The investigation and proposal review process should make it possible for a data steward to understand:

- Which fields agree.
- Which fields conflict.
- Which values are missing.
- Which values are invalid or require clarification.
- Which source supplied each proposed value.

A conflict must not be hidden merely because a deterministic rule produced a proposed value.

## 10. Proposal Creation

A remediation proposal may only be created after the associated duplicate review case has been confirmed.

Proposal creation must:

1. Retrieve and validate the confirmed duplicate case.
2. Validate both source patient identities.
3. Validate the selected survivor.
4. Retrieve the source patient records.
5. Construct the proposed golden record.
6. Generate field-level provenance.
7. Capture the original patient snapshots.
8. Store the proposal in the remediation proposal repository.

The proposal must not modify either source patient record.

### 10.1 Proposal Versioning

Each proposal must have a version number associated with its review case.

A proposal version must remain identifiable throughout its lifecycle.

The proposal repository must prevent duplicate versions for the same review case.

An existing active proposal must not be silently overwritten by a new proposal.

A new proposal version requires an explicitly controlled process.

## 11. Proposal Status Lifecycle

The initial remediation proposal lifecycle supports these statuses:

| Status | Meaning |
|---|---|
| DRAFT | Proposal has been created but not submitted |
| PENDING_APPROVAL | Proposal is awaiting an authorized reviewer |
| APPROVED | Proposal has received the required approval |
| REJECTED | Proposal has been rejected |
| EXECUTED | Approved remediation has completed successfully |
| FAILED | Remediation execution has failed |
| SUPERSEDED | Proposal has been replaced or withdrawn through an authorized process |

The permitted lifecycle transitions are governed by the remediation approval and execution processes.

A proposal must not be executed while it is in DRAFT, PENDING_APPROVAL, REJECTED, FAILED or SUPERSEDED status.

Only an APPROVED proposal is eligible for execution.

## 12. Human Review Requirements

Every golden record proposal requires human review and approval.

The reviewer must be able to assess:

- The selected survivor.
- Both source patient records.
- The proposed golden record.
- Conflicting attributes.
- Missing and invalid values.
- Field-level provenance.
- The original patient snapshots.

Approval must not be inferred from a matching score or from successful proposal generation.

The proposal creator must not approve their own proposal.

Approval must be performed by an authorized reviewer in accordance with POL-006.

## 13. Controlled Remediation

The approved proposal is the authoritative source of golden record values during execution.

The execution process must not recalculate the golden record using potentially changed source records.

Before applying the proposal, the execution process must verify:

- The proposal is APPROVED.
- Both patient records still exist.
- Both source identities match the approved proposal.
- Current patient snapshots match the snapshots captured in the proposal.
- The approved golden record has the expected attributes.
- No conflicting identity mappings already exist.

If the source records have changed since proposal creation, execution must be rejected.

The proposal must be reviewed again through an appropriate controlled process.

## 14. Source Record Preservation

Controlled remediation must preserve both original source patient records.

The initial implementation follows these rules:

1. Only the designated survivor record is updated.
2. The survivor retains its original source-qualified identity.
3. The approved golden record values are applied to the survivor.
4. The non-survivor source record remains unchanged.
5. The non-survivor record is not automatically deleted.
6. Both source identities are linked through identity cross-references.

This approach preserves source-system traceability and avoids destructive record deletion.

## 15. Audit and Verification

The remediation process must maintain an execution audit containing:

- Proposal identifier.
- Executing actor reference.
- Original patient A snapshot.
- Original patient B snapshot.
- Updated survivor snapshot.
- Applied golden record.
- Created identity cross-reference records.
- Execution timestamp.

The execution and its audit record must be committed in the same database transaction.

If execution fails, the transaction must roll back so that partial patient updates, mappings or proposal status changes are not committed.

After successful execution, the system must verify that:

- The survivor contains the approved golden record values.
- The non-survivor remains unchanged.
- The golden identity mapping exists.
- The alias identity mapping exists.
- Both mappings point to the selected survivor.
- The proposal has EXECUTED status.
- The execution audit is present.

## 16. Responsibilities

### Data Engineering

- Maintain golden record generation logic.
- Implement deterministic survivorship rules.
- Maintain provenance.
- Ensure snapshot validation.
- Implement controlled remediation and verification.

### Data Stewards

- Review proposed golden records.
- Assess conflicting patient attributes.
- Confirm survivor selection.
- Approve or reject proposals when authorized.

### Enterprise Data Governance

- Define survivorship standards.
- Approve field-level governance rules.
- Review changes to source precedence and survivorship logic.
- Monitor compliance with this policy.

## 17. Policy Examples

### Example 1: Conflicting Phone Numbers

Patient A:

- Phone: 9876543210

Patient B:

- Phone: 9123456780

If Patient A is selected as the survivor, the initial implementation uses Patient A's phone value for the proposed golden record.

The conflict must remain visible in the proposal.

The value must not be interpreted as independently verified merely because it belongs to the survivor.

### Example 2: Missing Survivor Value

Patient A:

- Email: Missing

Patient B:

- Email: patient@example.test

If the configured survivorship logic selects Patient B's usable value, the proposed golden record must retain the value's provenance to Patient B.

### Example 3: Proposal Without Source Modification

Two patient records are confirmed duplicates.

A golden record proposal is generated and stored.

Expected result:

- A proposal exists.
- Both original patient records remain unchanged.
- The proposal contains the proposed golden record and provenance.
- Human approval is still required.

### Example 4: Stale Patient Snapshot

A proposal is approved, but a patient attribute changes before execution.

Expected result:

- Snapshot validation detects the change.
- Execution is rejected.
- The original transaction is not partially committed.
- The proposal must undergo an appropriate review process before another execution attempt.

### Example 5: Successful Remediation

An approved proposal is executed after all validation checks pass.

Expected result:

- Only the survivor is updated.
- The non-survivor remains unchanged.
- GOLDEN and ALIAS identity mappings are created.
- The proposal becomes EXECUTED.
- The execution audit is recorded.

## 18. Related Policies

- POL-001: Patient Data Quality Standards
- POL-002: Duplicate Patient Identification Policy
- POL-003: Patient Identity Resolution Policy
- POL-005: Patient Merge and Remediation Policy
- POL-006: Data Steward Approval and Governance Policy
- REF-001: Patient Master Data Dictionary

## 19. Version History

| Version | Date | Description | Owner |
|---|---|---|---|
| 1.0 | 2026-01-01 | Initial policy creation | Enterprise Data Governance |