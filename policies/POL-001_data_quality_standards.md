# POL-001: Patient Data Quality Standards

## Document Control

| Attribute | Value |
|---|---|
| Document ID | POL-001 |
| Document Title | Patient Data Quality Standards |
| Organization | Meridian Health Network |
| Document Version | 1.0 |
| Document Status | APPROVED |
| Effective Date | 2026-01-01 |
| Document Owner | Enterprise Data Governance |
| Review Frequency | Annually |

---

## 1. Purpose

This policy establishes the data-quality standards used to assess
patient master data maintained across Meridian Health Network's
healthcare source systems.

Its purpose is to ensure that patient information is sufficiently
complete, valid, consistent and reliable for patient identification,
clinical administration and master data management activities.

The policy defines how missing values, invalid values and potential
data-quality issues must be identified, classified, investigated
and reported.

## 2. Scope

This policy applies to patient demographic and contact information
maintained in the enterprise patient master data environment.

The initial scope includes:

- First name
- Middle name
- Last name
- Full name
- Date of birth
- Gender
- Phone number
- Email address
- Residential address
- City
- State
- Postal code
- Source system identifiers

The policy applies to patient records received from all registered
healthcare source systems.

## 3. Data Quality Dimensions

The organization evaluates patient data using the following
dimensions.

### 3.1 Completeness

Completeness measures whether expected patient attributes contain
usable values.

Examples of completeness issues:

- Missing phone number.
- Missing email address.
- Missing date of birth.
- Missing first or last name.

A missing value must not automatically be interpreted as an
incorrect value.

The business importance and mandatory status of an attribute
depend on the relevant data element and source-system requirements.

### 3.2 Validity

Validity measures whether a value conforms to its expected
format, structure or business constraints.

Examples:

- A phone number that does not satisfy the configured validation
  rules.
- An email address that does not satisfy the configured email
  format validation.
- A date of birth later than the current date.
- A value that cannot be normalized into its expected format.

Invalid values must be distinguished from missing values.

### 3.3 Consistency

Consistency measures whether patient information is represented
consistently across records and source systems.

Examples:

- Different representations of the same phone number.
- Variations in name formatting.
- Conflicting dates of birth across source records.
- Inconsistent patient demographic information across hospitals.

A consistency issue may require investigation rather than
automatic correction.

### 3.4 Uniqueness

Uniqueness measures whether multiple records may represent the
same real-world patient.

Potential duplicate records must be identified using multiple
identity attributes and matching evidence.

A shared phone number or email address alone is not sufficient
evidence to establish that two records belong to the same patient.

## 4. Data Quality Classification

Each profiled attribute is classified into one of three statuses.

| Status | Definition | Example |
|---|---|---|
| VALID | Value is present and satisfies applicable validation rules. | Valid normalized phone number |
| MISSING | Value is absent or contains no usable information. | Null email address |
| INVALID | Value is present but fails applicable validation rules. | Malformed email address |

These classifications must remain distinct in profiling reports.

An invalid value must not be counted as missing merely because
it cannot be used for matching.

## 5. Attribute Validation Rules

### 5.1 Patient Names

- Leading and trailing whitespace should be removed.
- Name comparisons should use normalized representations.
- Formatting variations should not automatically be treated
  as different identities.
- Missing names must be reported separately.
- Name similarity alone must not establish patient identity.

### 5.2 Date of Birth

- Date values must be parseable.
- Future dates of birth are invalid.
- Missing dates of birth must be reported separately.
- Exact date-of-birth agreement is useful identity evidence.
- A conflicting date of birth must be investigated before
  any identity decision.

### 5.3 Phone Numbers

- Phone numbers should be normalized before comparison.
- Formatting characters and irrelevant whitespace should not
  prevent equivalent values from matching.
- Missing phone numbers must be reported separately.
- Invalid phone numbers must be distinguished from missing
  phone numbers.
- Shared phone numbers are not conclusive proof of identity.

### 5.4 Email Addresses

- Email addresses should be normalized before comparison.
- Leading and trailing whitespace should be removed.
- Configured email format validation must be applied.
- Missing email addresses must be reported separately.
- Shared email addresses are not conclusive proof of identity.

### 5.5 Other Demographic Attributes

Address, city, state, postal code and gender must be evaluated
according to their applicable field definitions and validation
rules.

Missing or conflicting values must be preserved as investigation
evidence rather than silently replaced.

## 6. Data Quality Profiling

The data-quality profiling process must produce measurable
statistics, including:

- Total patient records assessed.
- Missing phone numbers.
- Invalid phone numbers.
- Missing email addresses.
- Missing dates of birth.
- Future dates of birth.
- Field-level VALID, MISSING and INVALID counts.

Duplicate contact analysis must separately report:

- Duplicate phone-number groups.
- Number of patient records affected by duplicate phone numbers.
- Duplicate phone groups spanning multiple source systems.
- Duplicate email groups.
- Number of patient records affected by duplicate email addresses.
- Duplicate email groups spanning multiple source systems.

Duplicate contact statistics are indicators for investigation.
They must not be interpreted as confirmed patient duplicates.

## 7. Investigation and Remediation

Data-quality issues must be investigated using approved,
read-only profiling and investigation tools.

The system may:

- Identify missing and invalid attributes.
- Normalize values for comparison.
- Identify potential duplicate contact values.
- Generate data-quality reports.
- Recommend corrective actions.

The system must not independently modify patient master records
as part of routine profiling.

Any correction that changes patient master data must follow the
approved remediation and authorization process.

## 8. Responsibilities

### Data Engineering

- Maintain profiling and validation processes.
- Ensure consistent normalization.
- Monitor data-quality metrics.
- Investigate technical data-quality failures.

### Data Stewards

- Review reported data-quality issues.
- Assess conflicting patient information.
- Recommend appropriate corrections.
- Escalate unresolved issues.

### Enterprise Data Governance

- Maintain data-quality standards.
- Define and review attribute requirements.
- Monitor compliance with this policy.
- Approve policy changes.

## 9. Exceptions and Escalation

If an attribute cannot be validated reliably, it must be flagged
for investigation rather than silently corrected.

Conflicting patient information must be escalated to an
authorized data steward.

Exceptions must be documented with the affected field,
source system, reason and investigation outcome.

## 10. Policy Examples

### Example 1: Missing Phone Number

Patient record:

- Patient ID: S1-00001
- Phone: NULL
- Email: patient@example.test

Expected classification:

- Phone: MISSING
- Email: VALID, assuming it passes format validation.

The record must be included in missing-phone statistics.

### Example 2: Invalid Phone Number

Patient record:

- Patient ID: S1-00002
- Phone: 12345

If the value fails configured phone validation, it must be
classified as INVALID.

It must not be counted as MISSING.

### Example 3: Shared Contact Number

Two patient records contain the same normalized phone number.

This must be reported as a duplicate contact group.

The records must not automatically be merged because family
members or other individuals may share a phone number.

## 11. Related Policies

- POL-002: Duplicate Patient Identification Policy
- POL-003: Patient Identity Resolution Policy
- POL-004: Golden Record and Survivorship Policy
- POL-005: Patient Merge and Remediation Policy
- POL-006: Data Steward Approval and Governance Policy
- REF-001: Patient Master Data Dictionary

## 12. Version History

| Version | Date | Description | Owner |
|---|---|---|---|
| 1.0 | 2026-01-01 | Initial policy creation | Enterprise Data Governance |