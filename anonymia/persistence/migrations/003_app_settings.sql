-- Réglages applicatifs modifiables à chaud par un administrateur.
-- Idempotent (CREATE TABLE IF NOT EXISTS) — sûr à rejouer.
--
-- Chaque réglage est une ligne clé/valeur JSONB. En l'absence de ligne, la
-- valeur par défaut vient de l'environnement (ex. REGISTRATION_OPEN).
-- `updated_by` trace l'administrateur à l'origine du dernier changement
-- (mis à NULL si son compte est supprimé, pour ne pas bloquer l'effacement RGPD).

CREATE TABLE IF NOT EXISTS app_settings (
    key         TEXT PRIMARY KEY,
    value       JSONB NOT NULL,
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_by  UUID REFERENCES users(id) ON DELETE SET NULL
);
