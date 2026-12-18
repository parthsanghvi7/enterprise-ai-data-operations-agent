-- ==========================================
-- ENTERPRISE HEALTHCARE DATA OPERATIONS AGENT
-- MILESTONE 1: DATABASE SCHEMA
-- ==========================================

-- 1. Healthcare source systems
CREATE TABLE IF NOT EXISTS source_systems (
    source_system_id SERIAL PRIMARY KEY,

    system_name VARCHAR(100) NOT NULL UNIQUE,

    system_type VARCHAR(50) NOT NULL,

    status VARCHAR(20) NOT NULL DEFAULT 'ACTIVE',

    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT valid_system_status
        CHECK (status IN ('ACTIVE', 'INACTIVE'))
);


-- 2. Incoming patient records
CREATE TABLE IF NOT EXISTS patient_records (
    record_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

    source_system_id INTEGER NOT NULL,

    source_patient_id VARCHAR(100) NOT NULL,

    first_name VARCHAR(100),

    middle_name VARCHAR(100),

    last_name VARCHAR(100),

    date_of_birth DATE,

    gender VARCHAR(30),

    phone VARCHAR(30),

    email VARCHAR(255),

    address TEXT,

    city VARCHAR(100),

    state VARCHAR(100),

    postal_code VARCHAR(20),

    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT fk_patient_source
        FOREIGN KEY (source_system_id)
        REFERENCES source_systems(source_system_id),

    CONSTRAINT unique_source_patient
        UNIQUE (source_system_id, source_patient_id)
);


-- 3. Indexes for common investigation queries

CREATE INDEX IF NOT EXISTS idx_patient_phone
    ON patient_records(phone);

CREATE INDEX IF NOT EXISTS idx_patient_dob
    ON patient_records(date_of_birth);

CREATE INDEX IF NOT EXISTS idx_patient_email
    ON patient_records(email);

CREATE INDEX IF NOT EXISTS idx_patient_name
    ON patient_records(first_name, last_name);

CREATE INDEX IF NOT EXISTS idx_patient_source
    ON patient_records(source_system_id);