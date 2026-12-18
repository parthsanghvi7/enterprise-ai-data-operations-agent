-- ============================================================
-- PATIENT IDENTITY CROSS-REFERENCE SCHEMA
-- ============================================================

CREATE TABLE IF NOT EXISTS patient_identity_cross_references (
    cross_reference_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

    -- Original source identity
    source_system_id INTEGER NOT NULL,
    source_patient_id VARCHAR(100) NOT NULL,

    -- Canonical / golden identity
    golden_source_system_id INTEGER NOT NULL,
    golden_source_patient_id VARCHAR(100) NOT NULL,

    -- Proposal responsible for establishing this relationship
    proposal_id BIGINT NOT NULL,

    relationship_type VARCHAR(20) NOT NULL,

    created_by VARCHAR(150) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    -- Every source identity can have only one canonical mapping.
    CONSTRAINT uq_patient_identity_source
        UNIQUE (source_system_id, source_patient_id),

    -- Both identities must exist in the patient master.
    CONSTRAINT fk_identity_source_patient
        FOREIGN KEY (source_system_id, source_patient_id)
        REFERENCES patient_records (
            source_system_id,
            source_patient_id
        )
        ON DELETE RESTRICT,

    CONSTRAINT fk_identity_golden_patient
        FOREIGN KEY (golden_source_system_id, golden_source_patient_id)
        REFERENCES patient_records (
            source_system_id,
            source_patient_id
        )
        ON DELETE RESTRICT,

    CONSTRAINT fk_identity_proposal
        FOREIGN KEY (proposal_id)
        REFERENCES remediation_proposals (proposal_id)
        ON DELETE RESTRICT,

    CONSTRAINT chk_identity_relationship_type
        CHECK (relationship_type IN ('GOLDEN', 'ALIAS')),

    -- GOLDEN must point to itself; ALIAS must point elsewhere.
    CONSTRAINT chk_identity_relationship_mapping
        CHECK (
            (
                relationship_type = 'GOLDEN'
                AND source_system_id = golden_source_system_id
                AND source_patient_id = golden_source_patient_id
            )
            OR
            (
                relationship_type = 'ALIAS'
                AND (
                    source_system_id <> golden_source_system_id
                    OR source_patient_id <> golden_source_patient_id
                )
            )
        ),

    CONSTRAINT chk_identity_created_by_not_empty
        CHECK (BTRIM(created_by) <> '')
);

-- Find all source identities belonging to a golden identity.
CREATE INDEX IF NOT EXISTS idx_identity_golden_patient
ON patient_identity_cross_references (
    golden_source_system_id,
    golden_source_patient_id
);

-- Find mappings established by a particular proposal.
CREATE INDEX IF NOT EXISTS idx_identity_proposal
ON patient_identity_cross_references (proposal_id);


-- ============================================================
-- REMEDIATION EXECUTION AUDIT
-- Successful executions only.
-- Failed transactions roll back and do not create this record.
-- ============================================================

CREATE TABLE IF NOT EXISTS remediation_execution_audit (
    execution_audit_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

    proposal_id BIGINT NOT NULL,

    actor_reference VARCHAR(150) NOT NULL,

    -- Patient snapshots immediately before execution.
    patient_a_before_snapshot JSONB NOT NULL,
    patient_b_before_snapshot JSONB NOT NULL,

    -- Survivor's patient record after applying the approved values.
    survivor_after_snapshot JSONB NOT NULL,

    -- Exact approved golden record applied during execution.
    applied_golden_record JSONB NOT NULL,

    -- Identity mappings created by this execution.
    cross_reference_records JSONB NOT NULL,

    executed_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    -- One successful execution audit per proposal.
    CONSTRAINT uq_execution_audit_proposal
        UNIQUE (proposal_id),

    CONSTRAINT fk_execution_audit_proposal
        FOREIGN KEY (proposal_id)
        REFERENCES remediation_proposals (proposal_id)
        ON DELETE RESTRICT,

    CONSTRAINT chk_execution_actor_not_empty
        CHECK (BTRIM(actor_reference) <> ''),

    CONSTRAINT chk_execution_patient_a_snapshot
        CHECK (JSONB_TYPEOF(patient_a_before_snapshot) = 'object'),

    CONSTRAINT chk_execution_patient_b_snapshot
        CHECK (JSONB_TYPEOF(patient_b_before_snapshot) = 'object'),

    CONSTRAINT chk_execution_survivor_snapshot
        CHECK (JSONB_TYPEOF(survivor_after_snapshot) = 'object'),

    CONSTRAINT chk_execution_golden_record
        CHECK (JSONB_TYPEOF(applied_golden_record) = 'object'),

    CONSTRAINT chk_execution_cross_references
        CHECK (JSONB_TYPEOF(cross_reference_records) = 'array')
);

CREATE INDEX IF NOT EXISTS idx_execution_audit_executed_at
ON remediation_execution_audit (executed_at);