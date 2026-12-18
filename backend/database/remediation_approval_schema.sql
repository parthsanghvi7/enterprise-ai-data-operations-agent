-- ============================================================
-- REMEDIATION APPROVAL SCHEMA
-- ============================================================
-- Purpose:
--   1. Maintain an explicit registry of authorized approvers.
--   2. Record proposal submission and approval decisions.
--   3. Preserve an auditable history of status transitions.
--
-- Important:
--   Approval does NOT modify patient_records.
--   Proposal approval and execution are separate operations.
-- ============================================================


-- ------------------------------------------------------------
-- 1. AUTHORIZED APPROVERS
-- ------------------------------------------------------------

CREATE TABLE IF NOT EXISTS remediation_approvers (
    reviewer_reference VARCHAR(150) PRIMARY KEY,

    display_name VARCHAR(150) NOT NULL,

    reviewer_role VARCHAR(40) NOT NULL
        CHECK (
            reviewer_role IN (
                'DATA_STEWARD',
                'SENIOR_DATA_STEWARD',
                'MDM_ADMIN'
            )
        ),

    is_active BOOLEAN NOT NULL DEFAULT TRUE,

    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT chk_approver_reference_not_empty
        CHECK (BTRIM(reviewer_reference) <> ''),

    CONSTRAINT chk_approver_name_not_empty
        CHECK (BTRIM(display_name) <> '')
);


-- ------------------------------------------------------------
-- 2. REMEDIATION PROPOSAL AUDIT
-- ------------------------------------------------------------

CREATE TABLE IF NOT EXISTS remediation_proposal_audit (
    audit_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

    proposal_id BIGINT NOT NULL
        REFERENCES remediation_proposals(proposal_id)
        ON DELETE RESTRICT,

    event_type VARCHAR(40) NOT NULL
        CHECK (
            event_type IN (
                'SUBMITTED_FOR_APPROVAL',
                'APPROVED',
                'REJECTED'
            )
        ),

    previous_status VARCHAR(30) NOT NULL,

    new_status VARCHAR(30) NOT NULL,

    actor_reference VARCHAR(150) NOT NULL,

    reviewer_reference VARCHAR(150)
        REFERENCES remediation_approvers(reviewer_reference)
        ON DELETE RESTRICT,

    event_notes TEXT,

    event_details JSONB NOT NULL DEFAULT '{}'::JSONB,

    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT chk_audit_actor_not_empty
        CHECK (BTRIM(actor_reference) <> ''),

    CONSTRAINT chk_audit_event_details_object
        CHECK (JSONB_TYPEOF(event_details) = 'object'),

    CONSTRAINT chk_audit_status_transition
        CHECK (
            (
                event_type = 'SUBMITTED_FOR_APPROVAL'
                AND previous_status = 'DRAFT'
                AND new_status = 'PENDING_APPROVAL'
                AND reviewer_reference IS NULL
            )
            OR
            (
                event_type = 'APPROVED'
                AND previous_status = 'PENDING_APPROVAL'
                AND new_status = 'APPROVED'
                AND reviewer_reference IS NOT NULL
            )
            OR
            (
                event_type = 'REJECTED'
                AND previous_status = 'PENDING_APPROVAL'
                AND new_status = 'REJECTED'
                AND reviewer_reference IS NOT NULL
            )
        )
);


-- ------------------------------------------------------------
-- 3. INDEXES
-- ------------------------------------------------------------

CREATE INDEX IF NOT EXISTS idx_remediation_audit_proposal
    ON remediation_proposal_audit (proposal_id, created_at);

CREATE INDEX IF NOT EXISTS idx_remediation_audit_event
    ON remediation_proposal_audit (event_type, created_at);

CREATE INDEX IF NOT EXISTS idx_remediation_approvers_active
    ON remediation_approvers (is_active);


-- ------------------------------------------------------------
-- 4. SCHEMA COMMENTS
-- ------------------------------------------------------------

COMMENT ON TABLE remediation_approvers IS
    'Registry of people authorized to approve or reject remediation proposals.';

COMMENT ON TABLE remediation_proposal_audit IS
    'Audit history for remediation proposal submission and approval decisions.';

COMMENT ON COLUMN remediation_proposal_audit.reviewer_reference IS
    'Registered approver responsible for an approval or rejection decision.';