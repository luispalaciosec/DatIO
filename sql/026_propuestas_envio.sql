-- 026 · Propuestas de envío del reporte. Diseño: docs/superpowers/specs/2026-12-27-mcp-propuestas-design.md
-- No depende de los esquemas auth/storage de Supabase (CI la aplica).

-- Un agente propone enviar el reporte de un mes; solo una persona del equipo lo aprueba.
CREATE TABLE IF NOT EXISTS propuestas_envio (
    id           BIGSERIAL   PRIMARY KEY,
    cliente_id   BIGINT      NOT NULL REFERENCES clientes(id) ON DELETE CASCADE,
    llave_id     BIGINT      NOT NULL REFERENCES api_llaves(id) ON DELETE CASCADE,
    persona      TEXT        NOT NULL,              -- quien creó la llave
    periodo      DATE        NOT NULL CHECK (periodo = date_trunc('month', periodo)::date),
    motivo       TEXT        NOT NULL,
    estado       TEXT        NOT NULL DEFAULT 'pendiente'
                 CHECK (estado IN ('pendiente', 'enviando', 'enviada', 'fallida', 'incierta',
                                   'rechazada', 'cancelada', 'vencida')),
    error        TEXT,
    creada_en    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    vence_en     TIMESTAMPTZ NOT NULL,
    decidida_por TEXT,
    decidida_en  TIMESTAMPTZ
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_propuesta_pendiente
    ON propuestas_envio (cliente_id, periodo) WHERE estado = 'pendiente';
CREATE INDEX IF NOT EXISTS idx_propuestas_llave ON propuestas_envio (llave_id);
ALTER TABLE propuestas_envio ENABLE ROW LEVEL SECURITY;

-- El envío fue para los usuarios del cliente (no una prueba a otro correo): el automático de los
-- primeros días del mes no lo repite.
ALTER TABLE envios_reporte ADD COLUMN IF NOT EXISTS al_cliente BOOLEAN NOT NULL DEFAULT FALSE;
