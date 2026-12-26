-- 024 · Llaves de API por cliente. Diseño: docs/superpowers/specs/2026-12-26-llaves-api-design.md
-- La llave completa no se guarda: solo su SHA-256 y un prefijo para reconocerla en la pantalla.
-- No depende de los esquemas auth/storage de Supabase (CI la aplica).

-- Los clientes financieros o sin sector no admiten llaves salvo autorización expresa. No hay
-- botón para esto a propósito: se cambia a mano, caso por caso.
ALTER TABLE clientes ADD COLUMN IF NOT EXISTS llaves_autorizadas BOOLEAN NOT NULL DEFAULT FALSE;

CREATE TABLE IF NOT EXISTS api_llaves (
    id           BIGSERIAL   PRIMARY KEY,
    cliente_id   BIGINT      NOT NULL REFERENCES clientes(id) ON DELETE CASCADE,
    nombre       TEXT        NOT NULL,
    prefijo      TEXT        NOT NULL,
    hash         TEXT        NOT NULL UNIQUE,
    permisos     TEXT[]      NOT NULL CHECK (cardinality(permisos) > 0),
    creada_por   TEXT        NOT NULL,
    creada_en    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    vence_en     TIMESTAMPTZ NOT NULL,
    revocada_por TEXT,
    revocada_en  TIMESTAMPTZ,
    ultimo_uso   TIMESTAMPTZ,
    ventana      TIMESTAMPTZ,                    -- minuto que se está contando
    usos         INT         NOT NULL DEFAULT 0  -- consultas en ese minuto
);
CREATE INDEX IF NOT EXISTS idx_api_llaves_cliente ON api_llaves (cliente_id);
ALTER TABLE api_llaves ENABLE ROW LEVEL SECURITY;
