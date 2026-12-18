CREATE TABLE IF NOT EXISTS remediation_proposals (
    proposal_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

    review_case_id BIGINT NOT NULL
        REFERENCES duplicate_review_cases(review_case_id)
        ON DELETE RESTRICT,

    proposal_version INTEGER NOT NULL DEFAULT 1,

    patient_a_source_system_id INTEGER NOT NULL,
    patient_a_source_patient_id VARCHAR(100) NOT NULL,

    patient_b_source_system_id INTEGER NOT NULL,
    patient_b_source_patient_id VARCHAR(100) NOT NULL,

    survivor_source_system_id INTEGER NOT NULL,
    survivor_source_patient_id VARCHAR(100) NOT NULL,

    patient_a_snapshot JSONB NOT NULL,
    patient_b_snapshot JSONB NOT NULL,

    proposed_golden_record JSONB NOT NULL,
    field_provenance JSONB NOT NULL,

    proposal_status VARCHAR(30) NOT NULL DEFAULT 'DRAFT',

    created_by VARCHAR(150) NOT NULL,

    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT uq_remediation_proposal_version
        UNIQUE (review_case_id, proposal_version),

    CONSTRAINT chk_remediation_version
        CHECK (proposal_version > 0),

    CONSTRAINT chk_remediation_different_patients
        CHECK (
            patient_a_source_system_id <> patient_b_source_system_id
            OR patient_a_source_patient_id <> patient_b_source_patient_id
        ),

    CONSTRAINT chk_remediation_survivor
        CHECK (
            (
                survivor_source_system_id = patient_a_source_system_id
                AND survivor_source_patient_id = patient_a_source_patient_id
            )
            OR
            (
                survivor_source_system_id = patient_b_source_system_id
                AND survivor_source_patient_id = patient_b_source_patient_id
            )
        ),

    CONSTRAINT chk_remediation_patient_order
        CHECK (
            ROW(
                patient_a_source_system_id,
                patient_a_source_patient_id
            )
            <
            ROW(
                patient_b_source_system_id,
                patient_b_source_patient_id
            )
        ),

    CONSTRAINT chk_remediation_patient_a_fk
        FOREIGN KEY (
            patient_a_source_system_id,
            patient_a_source_patient_id
        )
        REFERENCES patient_records (
            source_system_id,
            source_patient_id
        )
        ON DELETE RESTRICT,

    CONSTRAINT chk_remediation_patient_b_fk
        FOREIGN KEY (
            patient_b_source_system_id,
            patient_b_source_patient_id
        )
        REFERENCES patient_records (
            source_system_id,
            source_patient_id
        )
        ON DELETE RESTRICT,

    CONSTRAINT chk_remediation_a_snapshot
        CHECK (jsonb_typeof(patient_a_snapshot) = 'object'),

    CONSTRAINT chk_remediation_b_snapshot
        CHECK (jsonb_typeof(patient_b_snapshot) = 'object'),

    CONSTRAINT chk_remediation_golden_record
        CHECK (jsonb_typeof(proposed_golden_record) = 'object'),

    CONSTRAINT chk_remediation_provenance
        CHECK (jsonb_typeof(field_provenance) = 'object'),

    CONSTRAINT chk_remediation_status
        CHECK (
            proposal_status IN (
                'DRAFT',
                'PENDING_APPROVAL',
                'APPROVED',
                'REJECTED',
                'EXECUTED',
                'FAILED',
                'SUPERSEDED'
            )
        )
);

CREATE INDEX IF NOT EXISTS idx_remediation_review_case
    ON remediation_proposals(review_case_id);

CREATE INDEX IF NOT EXISTS idx_remediation_status_created
    ON remediation_proposals(proposal_status, created_at);

CREATE INDEX IF NOT EXISTS idx_remediation_survivor
    ON remediation_proposals(
        survivor_source_system_id,
        survivor_source_patient_id
    );