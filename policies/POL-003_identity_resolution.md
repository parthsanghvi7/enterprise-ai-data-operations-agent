
# POL-003: Patient Identity Resolution Policy

## Document Control

| Attribute | Value |
|---|---|
| Document ID | POL-003 |
| Document Title | Patient Identity Resolution Policy |
| Organization | Meridian Health Network |
| Document Version | 1.0 |
| Document Status | APPROVED |
| Effective Date | 2026-01-01 |
| Document Owner | Enterprise Data Governance |
| Review Frequency | Annually |

---

## 1. Purpose

This policy establishes the rules for resolving patient identities across multiple healthcare source systems.

Its purpose is to ensure that records confirmed to represent the same individual are associated with one canonical patient identity while preserving source-system identifiers and historical traceability.

Identity resolution must prevent duplicate identity relationships, accidental reassignment and the creation of ambiguous identity mappings.

## 2. Scope

This policy applies to patient identities maintained across registered healthcare source systems.

It covers:

- Duplicate candidate investigation.
- Human confirmation of patient identity.
- Selection of a canonical patient identity.
- Patient identity cross-references.
- Resolution of previously linked identities.
- Prevention of duplicate review cases.
- Validation of identity relationships.
- Auditability and traceability.

This policy does not authorize the automatic deletion of source patient records.

## 3. Definitions

### 3.1 Source Patient Identity

A source patient identity is the combination of:

- Source system identifier.
- Source patient identifier.

The combination uniquely identifies a patient record within the enterprise source data environment.

### 3.2 Canonical Patient Identity

A canonical patient identity is the enterprise-recognized identity to which other confirmed source identities are linked.

It is represented by a source-qualified patient identity selected as the golden identity for the resolved patient.

### 3.3 Golden Identity

The golden identity is the canonical source-qualified identity selected to represent the resolved patient.

It is identified by a self-referencing `GOLDEN` cross-reference record.

### 3.4 Alias Identity

An alias identity is another confirmed source-qualified patient identity associated with the canonical patient.

It is represented by an `ALIAS` cross-reference record pointing directly to the golden identity.

### 3.5 Identity Cross-Reference

An identity cross-reference is a persistent mapping between a source patient identity and its canonical patient identity.

It provides traceability across source systems without requiring deletion of the original source record.

## 4. Identity Resolution Principles

The following principles govern identity resolution:

1. Patient identity must be supported by investigation evidence.
2. A matching score alone does not establish confirmed identity.
3. Human review is required before establishing a confirmed duplicate relationship.
4. Every source identity must remain traceable to its original source system.
5. A canonical identity must be explicitly designated.
6. Previously resolved identity relationships must be recognized by future workflows.
7. Identity mappings must not introduce chains or cycles.
8. Identity relationships must be auditable.

## 5. Identity Resolution Workflow

The identity resolution process follows these stages.

### 5.1 Candidate Identification

Potential duplicate patient records are identified using the matching rules defined in POL-002.

Candidate generation is intended to identify records requiring investigation. It does not establish identity.

### 5.2 Investigation

The investigation process retrieves the relevant patient records and evaluates:

- Original patient attributes.
- Normalized patient attributes.
- Matching feature scores.
- Overall matching score.
- Evidence coverage.
- Conflicting values.
- Missing information.
- Source-system identifiers.

Investigation findings must be retained with the review case.

### 5.3 Human Review

An authorized data steward reviews the investigation findings.

Permitted review outcomes include:

- `CONFIRMED_DUPLICATE`
- `REJECTED`
- `NEEDS_MORE_INFORMATION`

Only a confirmed duplicate case may proceed to golden record proposal generation.

Rejected cases must not be treated as confirmed identity relationships.

Cases requiring more information may be investigated again when additional evidence becomes available.

### 5.4 Canonical Identity Selection

After duplicate confirmation, an authorized process must designate one of the two source-qualified identities as the canonical survivor.

The selected survivor becomes the golden identity for the resolved patient.

The survivor selection must be recorded as part of the remediation proposal.

The selection must not be inferred solely from the matching score or candidate ordering.

## 6. Identity Cross-Reference Model

The enterprise identity cross-reference table maintains the relationship between source identities and canonical identities.

Each cross-reference must contain:

- Source system identifier.
- Source patient identifier.
- Golden source system identifier.
- Golden source patient identifier.
- Remediation proposal identifier.
- Relationship type.
- Created-by reference.
- Creation timestamp.

The source-qualified identity must be unique in the cross-reference table so that a source identity cannot be mapped to multiple canonical identities.

### 6.1 GOLDEN Relationship

The canonical identity must have a self-referencing cross-reference record.

Example:

| Attribute | Value |
|---|---|
| Source system | 1 |
| Source patient ID | S1-00041 |
| Golden source system | 1 |
| Golden patient ID | S1-00041 |
| Relationship | GOLDEN |

A `GOLDEN` relationship must reference itself.

### 6.2 ALIAS Relationship

A non-canonical source identity must have an `ALIAS` cross-reference record pointing to the golden identity.

Example:

| Attribute | Value |
|---|---|
| Source system | 3 |
| Source patient ID | S3-00256 |
| Golden source system | 1 |
| Golden patient ID | S1-00041 |
| Relationship | ALIAS |

An `ALIAS` relationship must not reference itself.

### 6.3 Mapping Requirements

For a resolved pair, the identity cross-reference process must create:

1. One `GOLDEN` record for the selected survivor.
2. One `ALIAS` record for the other source identity.

Both records must point to the same canonical patient identity.

The mappings must be created as part of the controlled remediation transaction.

A partial mapping must not be committed.

## 7. Canonical Identity Resolution

Applications and workflows must resolve a source identity to its canonical identity before performing operations that depend on patient identity.

The resolver must distinguish between:

- `UNMAPPED`: No cross-reference exists; the source identity remains its own canonical identity.
- `GOLDEN`: The source identity is the canonical identity.
- `ALIAS`: The source identity is linked to a golden identity.

For an alias, the resolver must verify that its target exists and is a valid `GOLDEN` relationship.

The resolver must not silently accept missing targets, invalid mappings or unsupported relationship types.

## 8. Prevention of Mapping Chains and Cycles

The initial identity model requires direct mappings to a golden identity.

The following relationship is valid:

`ALIAS → GOLDEN`

The following relationship is not permitted:

`ALIAS → ALIAS → GOLDEN`

Circular mappings are also prohibited.

The canonical identity resolver must validate the expected direct relationship rather than blindly following arbitrary mapping chains.

Any future canonical identity reassignment must use a controlled re-parenting process that updates affected aliases and validates the resulting mappings.

## 9. Duplicate Workflow Integration

The duplicate detection and review workflow must recognize existing identity cross-references.

Before creating a new review case:

1. Resolve the canonical identity of each candidate source identity.
2. Compare the resolved canonical identities.
3. Suppress candidates that already represent the same established identity.
4. Prevent previously resolved relationships from being reopened as new duplicate cases.

Where an alias is encountered, subsequent investigations must use its canonical identity when evaluating the relationship.

This requirement prevents repeated review of already-resolved patient identities.

## 10. Concurrency and Transaction Safety

Identity mapping changes must be protected against concurrent operations.

The implementation uses a shared/exclusive database advisory-lock strategy:

- Identity resolution workflows acquire a shared lock while resolving identities and creating review cases.
- Remediation execution acquires an exclusive lock before changing identity mappings.
- Future identity mapping writers must follow the same locking convention.

This prevents concurrent workflow operations from creating inconsistent identity relationships when they follow the prescribed locking protocol.

Identity mapping creation and remediation execution must occur within a database transaction.

If any required operation fails, the transaction must roll back.

## 11. Immutability and Re-Parenting

Identity cross-references are authoritative enterprise identity relationships.

They must not be modified through ordinary data-quality profiling or duplicate investigation operations.

The initial implementation does not provide general-purpose re-parenting.

If a canonical patient identity must later be replaced, an explicitly authorized re-parenting process must:

- Validate the existing mappings.
- Establish the new canonical identity.
- Update affected aliases consistently.
- Prevent chains and cycles.
- Preserve auditability.
- Verify the final identity relationships.

## 12. Responsibilities

### Data Engineering

- Maintain identity resolution services.
- Enforce mapping integrity.
- Maintain canonical identity resolution logic.
- Prevent invalid mappings and concurrency failures.

### Data Stewards

- Review potential duplicate identities.
- Confirm or reject duplicate relationships.
- Participate in survivor selection.
- Escalate uncertain identity relationships.

### Enterprise Data Governance

- Define identity resolution standards.
- Govern canonical identity selection.
- Approve changes to identity mapping rules.
- Oversee identity data integrity.

## 13. Policy Examples

### Example 1: Unmapped Identity

A source identity has no cross-reference record.

Expected result:

- Status: `UNMAPPED`
- Canonical identity: The original source identity.

No identity relationship is inferred.

### Example 2: Golden Identity

Source identity `1/S1-00041` has a self-referencing `GOLDEN` mapping.

Expected result:

- Status: `GOLDEN`
- Canonical identity: `1/S1-00041`

### Example 3: Alias Identity

Source identity `3/S3-00256` points directly to `1/S1-00041`, which has a valid `GOLDEN` mapping.

Expected result:

- Status: `ALIAS`
- Canonical identity: `1/S1-00041`

### Example 4: Invalid Alias Chain

An alias points to another alias instead of directly to a golden identity.

Expected result:

- The mapping is rejected as invalid.
- The resolver must not silently follow the chain.
- The issue must be investigated.

### Example 5: Previously Resolved Duplicate

Two source identities have already been linked to the same canonical patient.

A later duplicate detection run encounters the same identities.

Expected result:

- Both identities resolve to the same canonical identity.
- The already-resolved relationship is not reopened as a new duplicate case.

## 14. Related Policies

- POL-001: Patient Data Quality Standards
- POL-002: Duplicate Patient Identification Policy
- POL-004: Golden Record and Survivorship Policy
- POL-005: Patient Merge and Remediation Policy
- POL-006: Data Steward Approval and Governance Policy
- REF-001: Patient Master Data Dictionary

## 15. Version History

| Version | Date | Description | Owner |
|---|---|---|---|
| 1.0 | 2026-01-01 | Initial policy creation | Enterprise Data Governance |