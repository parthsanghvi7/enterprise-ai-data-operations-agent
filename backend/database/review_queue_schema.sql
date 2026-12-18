-- ============================================================
-- Duplicate Patient Review Queue
-- ============================================================

-- Main table: one row per unique patient-pair review case.
CREATE TABLE IF NOT EXISTS duplicate_review_cases (
    review_case_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

    -- Patient A identity
    patient_a_source_system_id INTEGER NOT NULL,
    patient_a_source_patient_id VARCHAR(100) NOT NULL,

    -- Patient B identity
    patient_b_source_system_id INTEGER NOT NULL,
    patient_b_source_patient_id VARCHAR(100) NOT NULL,

    -- Matching engine results
    match_score NUMERIC(5, 4) NOT NULL,
    classification VARCHAR(20) NOT NULL,
    evidence_coverage NUMERIC(5, 4) NOT NULL,

    -- Investigation evidence snapshot
    blocking_rules JSONB NOT NULL DEFAULT '[]'::jsonb,
    investigation_report JSONB NOT NULL,

    -- Review workflow
    review_status VARCHAR(30) NOT NULL DEFAULT 'PENDING_REVIEW',

    -- Human reviewer information
    reviewer_reference VARCHAR(150),
    reviewed_at TIMESTAMPTZ,
    decision_notes TEXT,

    -- Timestamps
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    -- A patient cannot be matched with itself.
    CONSTRAINT chk_review_different_patients
        CHECK (
            patient_a_source_system_id <> patient_b_source_system_id
            OR patient_a_source_patient_id <> patient_b_source_patient_id
        ),

    -- Store the patient pair in canonical order.
    CONSTRAINT chk_review_canonical_patient_order
        CHECK (
            (patient_a_source_system_id, patient_a_source_patient_id)
            <
            (patient_b_source_system_id, patient_b_source_patient_id)
        ),

    -- Matching score must be between 0 and 1.
    CONSTRAINT chk_review_match_score
        CHECK (match_score BETWEEN 0 AND 1),

    -- Evidence coverage must be between 0 and 1.
    CONSTRAINT chk_review_evidence_coverage
        CHECK (evidence_coverage BETWEEN 0 AND 1),

    -- Only recognized matching classifications are accepted.
    CONSTRAINT chk_review_classification
        CHECK (
            classification IN ('WEAK', 'POSSIBLE', 'STRONG')
        ),

    -- Only recognized workflow statuses are accepted.
    CONSTRAINT chk_review_status
        CHECK (
            review_status IN (
                'PENDING_REVIEW',
                'CONFIRMED_DUPLICATE',
                'REJECTED',
                'NEEDS_MORE_INFORMATION'
            )
        ),

    -- JSON fields must have the expected structure.
    CONSTRAINT chk_review_blocking_rules_array
        CHECK (jsonb_typeof(blocking_rules) = 'array'),

    CONSTRAINT chk_review_investigation_report_object
        CHECK (jsonb_typeof(investigation_report) = 'object'),

    -- Prevent duplicate cases for the same patient pair.
    CONSTRAINT uq_review_patient_pair
        UNIQUE (
            patient_a_source_system_id,
            patient_a_source_patient_id,
            patient_b_source_system_id,
            patient_b_source_patient_id
        )
);


-- ============================================================
-- Audit table: records events associated with review cases.
-- ============================================================

CREATE TABLE IF NOT EXISTS duplicate_review_audit (
    audit_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

    review_case_id BIGINT NOT NULL,

    event_type VARCHAR(30) NOT NULL,

    previous_status VARCHAR(30),
    new_status VARCHAR(30),

    actor_reference VARCHAR(150),
    event_notes TEXT,

    event_details JSONB NOT NULL DEFAULT '{}'::jsonb,

    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT fk_review_audit_case
        FOREIGN KEY (review_case_id)
        REFERENCES duplicate_review_cases(review_case_id)
        ON DELETE RESTRICT,

    CONSTRAINT chk_review_audit_event_type
        CHECK (
            event_type IN (
                'CASE_CREATED',
                'REVIEW_DECISION',
                'STATUS_CHANGED'
            )
        ),

    CONSTRAINT chk_review_audit_previous_status
        CHECK (
            previous_status IS NULL
            OR previous_status IN (
                'PENDING_REVIEW',
                'CONFIRMED_DUPLICATE',
                'REJECTED',
                'NEEDS_MORE_INFORMATION'
            )
        ),

    CONSTRAINT chk_review_audit_new_status
        CHECK (
            new_status IS NULL
            OR new_status IN (
                'PENDING_REVIEW',
                'CONFIRMED_DUPLICATE',
                'REJECTED',
                'NEEDS_MORE_INFORMATION'
            )
        ),

    CONSTRAINT chk_review_audit_event_details
        CHECK (jsonb_typeof(event_details) = 'object')
);


-- ============================================================
-- Indexes for common review queue queries.
-- ============================================================

CREATE INDEX IF NOT EXISTS idx_review_cases_status_created
    ON duplicate_review_cases (review_status, created_at);

CREATE INDEX IF NOT EXISTS idx_review_cases_patient_a
    ON duplicate_review_cases (
        patient_a_source_system_id,
        patient_a_source_patient_id
    );

CREATE INDEX IF NOT EXISTS idx_review_cases_patient_b
    ON duplicate_review_cases (
        patient_b_source_system_id,
        patient_b_source_patient_id
    );

CREATE INDEX IF NOT EXISTS idx_review_audit_case_created
    ON duplicate_review_audit (review_case_id, created_at);