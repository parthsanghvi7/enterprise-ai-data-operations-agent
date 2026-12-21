# POL-002: Duplicate Patient Identification Policy

## Document Control

| Attribute | Value |
|---|---|
| Document ID | POL-002 |
| Document Title | Duplicate Patient Identification Policy |
| Organization | Meridian Health Network |
| Document Version | 1.0 |
| Document Status | APPROVED |
| Effective Date | 2026-01-01 |
| Document Owner | Enterprise Data Governance |
| Review Frequency | Annually |

---

## 1. Purpose

This policy defines how potential duplicate patient records are
identified across healthcare source systems.

Its purpose is to reduce duplicate patient identities while
minimizing false-positive matches that could incorrectly combine
records belonging to different individuals.

The policy establishes matching evidence, candidate generation,
match classification and investigation requirements.

## 2. Scope

This policy applies to patient records maintained across registered
healthcare source systems.

It covers:

- Exact matching.
- Fuzzy matching.
- Candidate generation.
- Match scoring.
- Evidence coverage.
- Candidate classification.
- Duplicate investigation.
- False-positive prevention.

This policy governs identification and investigation.
It does not authorize automatic patient record merging.

## 3. Patient Identity Attributes

The matching process may use the following attributes:

| Attribute | Matching purpose |
|---|---|
| First, middle and last name | Identify exact or approximate name agreement |
| Date of birth | Compare patient birth dates |
| Phone number | Compare normalized contact information |
| Email address | Compare normalized contact information |
| Gender | Provide supporting demographic evidence |

No single attribute should independently establish patient
identity.

The reliability of each attribute depends on its accuracy,
completeness and uniqueness.

## 4. Data Normalization

Patient attributes must be normalized before matching.

Normalization may include:

- Removing unnecessary whitespace.
- Standardizing name representations.
- Normalizing phone number formats.
- Normalizing email addresses.
- Converting dates into consistent representations.
- Distinguishing missing and invalid values.

Normalization is used for comparison and must not be confused
with authorization to modify the original source record.

## 5. Candidate Generation and Blocking

Candidate generation reduces the number of patient record pairs
that need detailed comparison.

The matching engine may generate candidates using the following
blocking strategies:

1. Matching normalized phone numbers.
2. Matching normalized email addresses.
3. Matching first and last names.
4. Matching last names with compatible dates of birth,
   including supported birth-year variations.

Candidate generation must consider records from different
source systems.

A shared blocking attribute is only a reason to compare two
records. It is not proof that they represent the same patient.

## 6. Matching Features and Weights

The initial matching model uses the following feature weights.

| Feature | Weight |
|---|---:|
| Name similarity | 0.30 |
| Date of birth | 0.20 |
| Phone number | 0.20 |
| Email address | 0.25 |
| Gender | 0.05 |
| Total | 1.00 |

The weights represent the relative contribution of each
available feature to the overall matching score.

### 6.1 Name Similarity

Name similarity is evaluated using fuzzy string comparison.

The matching implementation uses token-based name comparison
to account for differences in word ordering and formatting.

A high name similarity score is supporting evidence, not
conclusive proof of identity.

### 6.2 Date of Birth

- Exact date-of-birth agreement provides strong evidence.
- A supported difference of approximately one year receives
  a lower similarity score.
- Missing dates of birth must not be treated as agreement.
- Conflicting dates require investigation.

### 6.3 Phone Number

Phone numbers are normalized before comparison.

- Exact normalized agreement provides positive evidence.
- A mismatch provides negative evidence.
- Missing or unusable values are not treated as agreement.

### 6.4 Email Address

Email addresses are normalized before comparison.

- Exact normalized agreement provides positive evidence.
- A mismatch provides negative evidence.
- Missing or unusable values are not treated as agreement.

### 6.5 Gender

Gender is used as a supporting demographic feature.

- Exact agreement provides supporting evidence.
- A mismatch must be treated as conflicting evidence.
- Missing values must not be interpreted as agreement.

## 7. Match Scoring

The matching engine calculates a weighted score using the
available comparison features.

The initial implementation uses these weights:

- Name: 30%
- Date of birth: 20%
- Phone: 20%
- Email: 25%
- Gender: 5%

The overall score is normalized over the available evidence.

Missing attributes must not automatically contribute positive
matching evidence.

Candidate generation also enforces a minimum evidence coverage
requirement.

The initial implementation uses:

- Minimum candidate score: 0.60
- Minimum evidence coverage: 0.70

These thresholds are implementation-specific initial
configuration values and must be evaluated against labeled
data before production use.

## 8. Match Classification

The initial matching implementation uses the following
classification thresholds:

| Classification | Matching score |
|---|---:|
| STRONG | 0.80 or higher |
| POSSIBLE | 0.70 to below 0.80 |
| WEAK | 0.60 to below 0.70 |

Candidates below the minimum score or evidence coverage
requirements are not included in the generated candidate set.

Classification indicates the strength of available matching
evidence. It does not establish confirmed patient identity.

Even a STRONG match requires authorized human review.

## 9. False-Positive Prevention

The matching process must minimize incorrect patient identity
associations.

The following conditions require particular attention:

- Patients sharing a family phone number.
- Patients sharing an email address.
- Similar names belonging to different individuals.
- Identical dates of birth among different individuals.
- Conflicting demographic information.
- Records containing insufficient matching evidence.

A matching score must always be interpreted alongside
feature-level evidence.

The system must preserve the individual feature scores,
evidence coverage and blocking rules used to generate a
candidate.

## 10. Candidate Investigation

Every candidate selected for investigation must be supported
by its underlying patient records and matching evidence.

The investigation should include:

- Source-system identity of each patient.
- Original attribute values.
- Normalized attribute values.
- Individual feature scores.
- Overall matching score.
- Evidence coverage.
- Matching classification.
- Blocking rules that generated the candidate.
- Missing or conflicting information.

A data steward must assess the evidence before confirming
that two records represent the same patient.

## 11. Human Review Requirements

The following rules are mandatory:

1. No candidate may be automatically confirmed as a duplicate.
2. A STRONG classification does not bypass human review.
3. A POSSIBLE or WEAK classification must not be treated as
   a confirmed identity relationship.
4. Conflicting identity evidence must be documented.
5. Review decisions must be recorded in the review queue.
6. Decisions must retain reviewer identity and audit history.

Permitted review outcomes include:

- CONFIRMED_DUPLICATE
- REJECTED
- NEEDS_MORE_INFORMATION

A candidate requiring more information may be investigated
again when additional evidence becomes available.

## 12. Existing Identity Relationships

The matching process must recognize previously established
patient identity relationships.

If two source identities have already been linked through an
approved remediation process, the same identity relationship
must not be reopened as a new duplicate case.

The canonical patient identity must be resolved before
evaluating candidates involving previously linked identities.

Identity cross-reference mappings must be treated as
authoritative records.

## 13. Evaluation and Monitoring

The matching engine must be evaluated using labeled examples
of both genuine duplicate pairs and non-duplicate pairs.

Evaluation should measure:

- True positives.
- False positives.
- False negatives.
- Precision.
- Recall.
- F1 score.

Evaluation must distinguish between:

- Candidate generation performance.
- Match classification performance.
- Human review outcomes.

A high matching score alone is not sufficient evidence of
production readiness.

Thresholds and feature weights must be reviewed when source
data quality or matching performance changes.

## 14. Responsibilities

### Data Engineering

- Maintain matching and normalization logic.
- Monitor candidate generation.
- Maintain evaluation datasets.
- Investigate technical matching failures.

### Data Stewards

- Review generated candidates.
- Evaluate conflicting evidence.
- Confirm or reject suspected duplicates.
- Record review decisions.

### Enterprise Data Governance

- Approve matching standards.
- Review classification thresholds.
- Monitor false-positive risks.
- Govern changes to identity resolution rules.

## 15. Policy Examples

### Example 1: Strong Candidate

Two patient records from different source systems have:

- Matching normalized names.
- Identical dates of birth.
- Matching normalized phone numbers.
- Matching email addresses.
- Matching gender.

The matching engine may classify the pair as STRONG.

The pair must still enter the human review process.

### Example 2: Shared Phone Number

Two records contain the same phone number but have different
names and dates of birth.

The shared phone number may generate a candidate, but it does
not establish that the records represent the same patient.

The candidate must be evaluated using all available evidence.

### Example 3: Similar Names and Conflicting Dates of Birth

Two records contain similar names but conflicting dates of birth.

The conflict must be included in the investigation report.

The system must not ignore the date-of-birth conflict merely
because name similarity is high.

### Example 4: Previously Resolved Duplicate

Two source identities were previously confirmed as duplicates
and linked to a canonical patient identity.

The duplicate detection workflow must recognize the existing
relationship and avoid reopening the same resolved pair.

## 16. Related Policies

- POL-001: Patient Data Quality Standards
- POL-003: Patient Identity Resolution Policy
- POL-004: Golden Record and Survivorship Policy
- POL-005: Patient Merge and Remediation Policy
- POL-006: Data Steward Approval and Governance Policy
- REF-001: Patient Master Data Dictionary

## 17. Version History

| Version | Date | Description | Owner |
|---|---|---|---|
| 1.0 | 2026-01-01 | Initial policy creation | Enterprise Data Governance |