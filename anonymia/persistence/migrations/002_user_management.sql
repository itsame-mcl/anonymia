-- Ajout de la gestion des utilisateurs et des préférences.
-- Idempotent : IF NOT EXISTS + DROP CONSTRAINT IF EXISTS.

-- Activation/désactivation des comptes
ALTER TABLE users ADD COLUMN IF NOT EXISTS is_active BOOLEAN NOT NULL DEFAULT TRUE;

-- Recréer la FK user_id sur audit_entries avec ON DELETE CASCADE (RGPD)
ALTER TABLE audit_entries DROP CONSTRAINT IF EXISTS audit_entries_user_id_fkey;
ALTER TABLE audit_entries
    ADD CONSTRAINT audit_entries_user_id_fkey
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE;

-- Préférences utilisateur
CREATE TABLE IF NOT EXISTS user_preferences (
    user_id           UUID PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    default_strategy  TEXT NOT NULL DEFAULT 'masking',
    default_detectors TEXT[],   -- NULL = tous les détecteurs disponibles
    updated_at        TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
