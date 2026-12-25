-- 023 · Asistente para preguntar a los datos. Diseño: docs/superpowers/specs/2026-12-25-asistente-design.md
-- La pregunta llega ya sin correos ni números largos. No se guarda la respuesta.
-- No depende de los esquemas auth/storage de Supabase (CI la aplica).
ALTER TABLE clientes ADD COLUMN IF NOT EXISTS asistente_visible BOOLEAN NOT NULL DEFAULT FALSE;

CREATE TABLE IF NOT EXISTS asistente_preguntas (
    id            BIGSERIAL   PRIMARY KEY,
    cliente_id    BIGINT      NOT NULL REFERENCES clientes(id) ON DELETE CASCADE,
    usuario_email TEXT        NOT NULL,
    pregunta      TEXT        NOT NULL,
    estado        TEXT        NOT NULL DEFAULT 'en_curso'
                  CHECK (estado IN ('en_curso', 'respondida', 'solo_datos', 'sin_datos', 'error')),
    consultas     JSONB,
    creado_en     TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_asistente_cliente_fecha ON asistente_preguntas (cliente_id, creado_en DESC);

ALTER TABLE asistente_preguntas ENABLE ROW LEVEL SECURITY;
