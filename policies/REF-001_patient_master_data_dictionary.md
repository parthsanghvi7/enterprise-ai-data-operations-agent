
# REF-001: Patient Master Data Dictionary

## Document Control

| Attribute | Value |
|---|---|
| Document ID | REF-001 |
| Document Name | Patient Master Data Dictionary |
| Domain | Healthcare Master Patient Index |
| Document Type | Technical Reference |
| Version | 1.0 |
| Status | Approved for Project Use |
| Database | PostgreSQL |
| Schema | public |
| Primary Tables | patient_records, source_systems |
| Related Policies | POL-001, POL-002, POL-003, POL-004, POL-005, POL-006 |

---

## 1. Purpose

This document defines the structure and meaning of the patient master data tables used by the Healthcare Master Patient Index project.

It provides a common reference for:

- Patient demographic attributes.
- Source-system identifiers.
- Source-qualified patient identity.
- Database data types and nullability.
- Primary keys, foreign keys, unique constraints, and indexes.
- Data-quality and matching interpretation.
- Golden record and identity cross-reference workflows.

The definitions in this document are based on the PostgreSQL schema used by the project.

Database constraints and application-level validation rules are documented separately to avoid implying that a rule is enforced by PostgreSQL when it is actually enforced by application code.

## 2. Database Overview

The project uses PostgreSQL as the authoritative store for patient source records and source-system metadata.

The two core tables documented here are:

| Table | Purpose |
|---|---|
| `patient_records` | Stores patient demographic records received from source systems. |
| `source_systems` | Stores the source-system identifiers and metadata associated with patient records. |

Patient records retain their source-system identity. The project does not treat a patient name, phone number, or email address as a globally unique patient identifier.

The source-qualified patient identity is:

`(source_system_id, source_patient_id)`

This composite identity distinguishes patient records originating from different source systems.

## 3. Entity Relationship Overview

Each patient record belongs to one source system.

A source system may be associated with multiple patient records.

The relationship is:

- `source_systems.source_system_id` is the primary key of the source-system table.
- `patient_records.source_system_id` references that key.
- `patient_records` enforces uniqueness on `(source_system_id, source_patient_id)`.

Conceptually:

```text
source_systems
--------------
source_system_id (PK)
system_name
system_type
status
created_at
       |
       | 1-to-many
       |
       v
patient_records
---------------
record_id (PK)
source_system_id (FK)
source_patient_id
first_name
middle_name
last_name
date_of_birth
gender
phone
email
address
city
state
postal_code
created_at
updated_at
```

The patient identity cross-reference table, documented in POL-003 and POL-005, separately connects source-qualified patient identities to canonical golden identities.

## 4. Patient Records Table

### 4.1 Table Overview

| Attribute | Value |
|---|---|
| Table Name | `patient_records` |
| Schema | `public` |
| Primary Key | `record_id` |
| Source Identity | `(source_system_id, source_patient_id)` |
| Source-System Relationship | Foreign key to `source_systems` |
| Unique Constraint | `unique_source_patient` |
| Current Synthetic Record Count | 1,150 |

The table stores source patient records and their demographic attributes.

It preserves the source-system patient identifier rather than replacing it with a single enterprise-wide patient identifier.

### 4.2 Column Definitions

| Column | PostgreSQL Type | Nullable | Default | Description |
|---|---|---|---|---|
| `record_id` | BIGINT | No | Identity-generated | Internal database record identifier. |
| `source_system_id` | INTEGER | No | None | Identifier of the source system that supplied the record. |
| `source_patient_id` | VARCHAR(100) | No | None | Patient identifier assigned by the originating source system. |
| `first_name` | VARCHAR(100) | Yes | None | Patient's first or given name. |
| `middle_name` | VARCHAR(100) | Yes | None | Patient's middle name or middle initial. |
| `last_name` | VARCHAR(100) | Yes | None | Patient's family or last name. |
| `date_of_birth` | DATE | Yes | None | Patient's date of birth. |
| `gender` | VARCHAR(30) | Yes | None | Gender value received from the source system. |
| `phone` | VARCHAR(30) | Yes | None | Patient contact telephone number. |
| `email` | VARCHAR(255) | Yes | None | Patient email address. |
| `address` | TEXT | Yes | None | Patient street address or address details. |
| `city` | VARCHAR(100) | Yes | None | Patient city. |
| `state` | VARCHAR(100) | Yes | None | Patient state or administrative region. |
| `postal_code` | VARCHAR(20) | Yes | None | Postal or ZIP code associated with the address. |
| `created_at` | TIMESTAMPTZ | No | CURRENT_TIMESTAMP | Timestamp when the database record was created. |
| `updated_at` | TIMESTAMPTZ | No | CURRENT_TIMESTAMP | Timestamp field recording the last update time when maintained by the application. |

`TIMESTAMPTZ` is PostgreSQL's timestamp-with-time-zone type.

### 4.3 Column Interpretation

#### Internal Record Identifier

`record_id` is a database-generated identity value.

It is the primary key of the table and provides a unique internal identifier for each stored row.

It is not the source-system patient identifier and should not be treated as the canonical patient identity.

#### Source-System Identity

The combination of:

- `source_system_id`
- `source_patient_id`

identifies a patient record within its originating source system.

The same `source_patient_id` value may exist in two different source systems without representing the same source record.

For example:

| source_system_id | source_patient_id |
|---|---|
| 1 | S1-00041 |
| 3 | S3-00256 |

These are two distinct source-qualified identities.

A duplicate investigation may determine that they represent the same individual, but that conclusion must be based on matching evidence and governed review.

#### Patient Demographic Attributes

The demographic attributes describe the patient as represented by the source system.

These include:

- Name components.
- Date of birth.
- Gender.
- Phone.
- Email.
- Address.
- City.
- State.
- Postal code.

These fields are nullable because source systems may provide incomplete patient information.

A nullable field does not necessarily indicate a data-quality defect in every context. Its quality must be assessed according to the applicable data-quality rules and business requirements.

#### Timestamp Attributes

`created_at` and `updated_at` are non-null timestamp fields with a database default of `CURRENT_TIMESTAMP`.

The default establishes a value when a row is inserted without an explicit timestamp.

The default alone does not establish that PostgreSQL automatically updates `updated_at` whenever another column changes. Update-time maintenance must be provided by the application or a separately configured database mechanism.

## 5. Patient Records Keys and Constraints

### 5.1 Primary Key

Constraint:

`patient_records_pkey`

Columns:

`record_id`

Purpose:

- Uniquely identifies each database row.
- Supports database relationships that reference the internal record identifier.

### 5.2 Source Identity Unique Constraint

Constraint:

`unique_source_patient`

Columns:

- `source_system_id`
- `source_patient_id`

Purpose:

- Prevents duplicate source-qualified identities.
- Ensures a source system cannot store two patient rows with the same source patient identifier.
- Provides a stable identity key for cross-reference and remediation operations.

This constraint does not prevent two different source systems from containing records representing the same individual.

### 5.3 Foreign Key

Constraint:

`fk_patient_source`

Relationship:

`patient_records.source_system_id` references `source_systems.source_system_id`.

Purpose:

- Ensures that every patient record references an existing source system.
- Prevents patient records from referring to nonexistent source-system identifiers.

### 5.4 Nullability

The following columns are mandatory:

- `record_id`
- `source_system_id`
- `source_patient_id`
- `created_at`
- `updated_at`

The demographic attributes are nullable.

Missing or invalid demographic values must be identified through data-quality profiling and application-level validation.

The database schema does not enforce all business-level validity rules for names, dates of birth, phone numbers, email addresses, or postal codes.

## 6. Patient Records Indexes

The table includes the following indexes:

| Index | Columns | Purpose |
|---|---|---|
| `patient_records_pkey` | `record_id` | Primary-key lookup. |
| `unique_source_patient` | `source_system_id`, `source_patient_id` | Enforces unique source-qualified identity and supports identity lookup. |
| `idx_patient_dob` | `date_of_birth` | Supports date-of-birth filtering and lookup. |
| `idx_patient_email` | `email` | Supports email-based filtering and candidate generation. |
| `idx_patient_name` | `first_name`, `last_name` | Supports name-based filtering and candidate generation. |
| `idx_patient_phone` | `phone` | Supports phone-based filtering and candidate generation. |
| `idx_patient_source` | `source_system_id` | Supports source-system filtering. |

Indexes improve lookup and filtering performance. They do not independently establish that two records belong to the same patient.

## 7. Source Systems Table

### 7.1 Table Overview

| Attribute | Value |
|---|---|
| Table Name | `source_systems` |
| Schema | `public` |
| Primary Key | `source_system_id` |
| Unique Constraint | `source_systems_system_name_key` |
| Current Synthetic Source-System Count | 3 |

This table stores metadata about the systems that contribute patient records to the master data environment.

### 7.2 Column Definitions

| Column | PostgreSQL Type | Nullable | Default | Description |
|---|---|---|---|---|
| `source_system_id` | INTEGER | No | Sequence-generated | Unique identifier for the source system. |
| `system_name` | VARCHAR(100) | No | None | Name of the contributing source system. |
| `system_type` | VARCHAR(50) | No | None | Category or type of source system. |
| `status` | VARCHAR(20) | No | `ACTIVE` | Operational status of the source system. |
| `created_at` | TIMESTAMPTZ | No | CURRENT_TIMESTAMP | Timestamp when the source-system entry was created. |

### 7.3 Column Interpretation

#### source_system_id

Unique numeric identifier assigned to each source system.

It is referenced by `patient_records.source_system_id`.

#### system_name

Human-readable name of the source system.

The database enforces uniqueness on this column.

#### system_type

Describes the category of source system.

Its specific business meaning depends on the source-system registration process.

#### status

Indicates whether the source system is active or inactive.

The database permits only:

- `ACTIVE`
- `INACTIVE`

The default is `ACTIVE`.

#### created_at

Records when the source-system entry was created.

The database supplies `CURRENT_TIMESTAMP` when no explicit value is provided.

## 8. Source Systems Keys and Constraints

### 8.1 Primary Key

Constraint:

`source_systems_pkey`

Column:

`source_system_id`

### 8.2 Unique Constraint

Constraint:

`source_systems_system_name_key`

Column:

`system_name`

Purpose:

- Prevents duplicate source-system names.

### 8.3 Check Constraint

Constraint:

`valid_system_status`

Permitted values:

- `ACTIVE`
- `INACTIVE`

The database rejects any other status value.

### 8.4 Patient Records Foreign Key

The `patient_records` table references `source_systems` through `fk_patient_source`.

A source-system entry must exist before patient records can reference it.

## 9. Source-System Examples

The synthetic project currently uses three source systems:

| Source System ID | Example System Name |
|---|---|
| 1 | Apollo Hospital |
| 2 | Fortis Hospital |
| 3 | CityCare Clinic |

These values describe the current synthetic dataset, not a required set of production source systems.

Additional source systems may be registered through the governed source-system setup process.

## 10. Data Quality Interpretation

The database schema defines storage types, nullability, and relational constraints. It does not enforce every data-quality rule.

The project applies additional validation and normalization logic.

### 10.1 Completeness

Completeness measures whether expected patient attributes are populated.

Examples:

- Missing first name.
- Missing last name.
- Missing date of birth.
- Missing phone.
- Missing email.

The fact that a column permits NULL does not mean that missing values should be ignored by data-quality monitoring.

### 10.2 Validity

Validity evaluates whether populated values follow the expected format or business rules.

Examples:

- Invalid phone number.
- Invalid email address.
- Date of birth in the future.
- Unusable name value.

A non-null value may still be invalid.

### 10.3 Consistency

Consistency evaluates whether patient attributes agree across source records or follow defined business rules.

Examples:

- Conflicting dates of birth.
- Conflicting gender values.
- Inconsistent name representations.
- Conflicting contact information.

A disagreement is evidence for investigation, not automatic proof of a duplicate.

### 10.4 Uniqueness

Uniqueness has two distinct meanings in this project:

**Source identity uniqueness**

Enforced by the database constraint on:

`(source_system_id, source_patient_id)`

**Enterprise patient uniqueness**

Evaluated through duplicate identification and identity resolution.

Multiple source records may represent the same patient. That relationship must be established through matching evidence and human review.

Duplicate phone numbers or email addresses alone do not prove that two patient records represent the same individual.

## 11. Derived and Normalized Attributes

Some attributes used by data-quality and matching services are derived during application processing and are not stored as columns in `patient_records`.

Examples include:

| Derived Attribute | Meaning |
|---|---|
| `full_name` | A normalized or combined representation of available name components. |
| Normalized first name | Name after configured normalization rules. |
| Normalized last name | Last name after configured normalization rules. |
| Normalized phone | Phone value after configured cleanup and normalization. |
| Normalized email | Email value after configured normalization. |
| Normalized date of birth | Standardized date representation used during comparison. |
| Field quality status | Application-level classification such as `VALID`, `MISSING`, or `INVALID`. |

These values must not be mistaken for persisted database columns.

The application may calculate them for profiling, matching, investigation, and evaluation.

## 12. Matching and Identity Resolution Usage

The patient data model supports cross-source duplicate identification.

The matching process can evaluate:

- Name.
- Date of birth.
- Phone.
- Email.
- Gender.

Matching logic uses normalized values and configured feature weights.

Blocking indexes and candidate-generation rules help identify records that should be compared.

A matching result is a candidate relationship, not an authoritative identity decision.

The source-qualified identity must be retained throughout:

- Candidate generation.
- Investigation.
- Human review.
- Golden record proposal creation.
- Remediation.
- Identity cross-reference resolution.

See POL-002 and POL-003 for the governing rules.

## 13. Golden Record and Remediation Usage

The patient demographic fields used by the current golden record implementation are:

- `first_name`
- `middle_name`
- `last_name`
- `date_of_birth`
- `gender`
- `phone`
- `email`
- `address`
- `city`
- `state`
- `postal_code`

The following columns are not golden record demographic attributes in the current implementation:

- `record_id`
- `source_system_id`
- `source_patient_id`
- `created_at`
- `updated_at`

The survivor retains its source-qualified identity.

Approved golden record values are applied to the survivor through the controlled remediation service.

The non-survivor source record is preserved and linked to the survivor through the identity cross-reference model.

See POL-004 and POL-005 for detailed survivorship and remediation requirements.

## 14. Related Database Structures

The project includes additional tables that support identity resolution and governed remediation.

These include:

| Table | Purpose |
|---|---|
| `duplicate_review_cases` | Stores duplicate patient cases awaiting or completing human review. |
| `duplicate_review_audit` | Records duplicate review decisions and status transitions. |
| `remediation_proposals` | Stores versioned golden record proposals and patient snapshots. |
| `remediation_approvers` | Stores application-level reviewer references, roles, and active status. |
| `remediation_proposal_audit` | Records proposal submission, approval, rejection, and supersession events. |
| `patient_identity_cross_references` | Maps source patient identities to canonical golden identities. |
| `remediation_execution_audit` | Records successful controlled remediation executions. |

These tables are described here at a high level. Their detailed constraints and workflows are defined by their database schemas and the corresponding governance policies.

## 15. Data Handling and Safety Considerations

The project uses synthetic patient data for development and demonstration.

The following principles apply:

- Patient source identifiers must be preserved.
- Source records must not be deleted as part of the current remediation workflow.
- Source identity uniqueness must be enforced.
- Identity mappings must be validated before use.
- Patient data modifications must use controlled application services.
- The AI agent must not execute arbitrary SQL or modify patient records directly.
- Data-quality and matching results must not be treated as clinical conclusions.
- Real patient information must not be introduced into the synthetic demonstration dataset.

The database is the source of truth for patient source records and identity cross-references.

Policy documents and their vector representations are supporting knowledge sources, not replacements for the operational database.

## 16. Schema Maintenance

Any change to the patient master data schema must be reviewed for its impact on:

- Data-quality profiling.
- Field normalization.
- Duplicate matching.
- Investigation reports.
- Golden record generation.
- Remediation execution.
- Identity cross-reference integrity.
- Tests and evaluation datasets.
- Policy documents and this data dictionary.

Schema changes must be reflected in the relevant SQL definitions, application code, tests, and technical documentation.

A column must not be documented as mandatory, unique, or constrained unless the database schema or an explicitly identified application-level rule enforces that behavior.

## 17. Related Policies

- POL-001: Patient Data Quality Standards
- POL-002: Duplicate Patient Identification Policy
- POL-003: Patient Identity Resolution Policy
- POL-004: Golden Record and Survivorship Policy
- POL-005: Patient Merge and Remediation Policy
- POL-006: Data Steward Approval and Governance Policy

## 18. Version History

| Version | Date | Description |
|---|---|---|
| 1.0 | 2026-12-19 | Initial data dictionary based on the inspected PostgreSQL schema. |