-- 025 · Escritura por MCP. Diseño: docs/superpowers/specs/2026-12-27-mcp-escritura-design.md
-- No depende de los esquemas auth/storage de Supabase (CI la aplica).

-- Una alerta creada por un agente puede ser del cliente en general, sin una cuenta concreta.
ALTER TABLE alertas ADD COLUMN IF NOT EXISTS cliente_id BIGINT REFERENCES clientes(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS idx_alertas_cliente ON alertas (cliente_id) WHERE cliente_id IS NOT NULL;

-- Notas internas del equipo sobre un cliente. Nunca se muestran al cliente ni salen en el reporte.
CREATE TABLE IF NOT EXISTS notas_cliente (
    id         BIGSERIAL   PRIMARY KEY,
    cliente_id BIGINT      NOT NULL REFERENCES clientes(id) ON DELETE CASCADE,
    mes        DATE        CHECK (mes = date_trunc('month', mes)::date),
    plataforma TEXT        REFERENCES plataformas(codigo),
    texto      TEXT        NOT NULL,
    origen     TEXT        NOT NULL,              -- nombre de la llave que la escribió
    creada_por TEXT        NOT NULL,              -- persona que creó esa llave
    creada_en  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_notas_cliente ON notas_cliente (cliente_id, id DESC);
ALTER TABLE notas_cliente ENABLE ROW LEVEL SECURITY;

-- Registro de lo que escriben los agentes. Se guarda en la misma transacción que el cambio:
-- si no se puede registrar, el cambio no se hace.
CREATE TABLE IF NOT EXISTS auditoria (
    id           BIGSERIAL   PRIMARY KEY,
    creada_en    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    cliente_id   BIGINT      NOT NULL REFERENCES clientes(id) ON DELETE CASCADE,
    llave_id     BIGINT      REFERENCES api_llaves(id),
    persona      TEXT        NOT NULL,
    canal        TEXT        NOT NULL CHECK (canal IN ('panel', 'api', 'mcp', 'evento')),
    accion       TEXT        NOT NULL,
    entidad      TEXT        NOT NULL,
    entidad_id   BIGINT      NOT NULL,
    antes        JSONB,
    despues      JSONB,
    nivel        SMALLINT    NOT NULL CHECK (nivel BETWEEN 1 AND 3),
    aprobada_por TEXT,
    peticion_id  UUID        NOT NULL,
    clave_unica  TEXT,
    huella       TEXT        NOT NULL              -- SHA-256 de la acción y su contenido
);
CREATE INDEX IF NOT EXISTS idx_auditoria_cliente ON auditoria (cliente_id, id DESC);
CREATE INDEX IF NOT EXISTS idx_auditoria_llave ON auditoria (llave_id, creada_en DESC);
ALTER TABLE auditoria ENABLE ROW LEVEL SECURITY;
