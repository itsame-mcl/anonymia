-- Sprint 2 : création initiale du schéma.
-- Idempotent (CREATE TABLE IF NOT EXISTS) — sûr à rejouer.

CREATE TABLE IF NOT EXISTS users (
    id           UUID PRIMARY KEY,
    username     TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    role         TEXT NOT NULL CHECK (role IN ('user', 'supervisor', 'admin')),
    created_at   TIMESTAMP WITH TIME ZONE DEFAULT now()
);

CREATE TABLE IF NOT EXISTS audit_entries (
    id               UUID PRIMARY KEY,
    user_id          UUID REFERENCES users(id),
    timestamp        TIMESTAMP WITH TIME ZONE DEFAULT now(),
    source_hash      TEXT NOT NULL,
    pii_summary      JSONB NOT NULL,
    detectors_used   TEXT[] NOT NULL,
    injection_attempt BOOLEAN DEFAULT false,
    strategy         TEXT NOT NULL
);
