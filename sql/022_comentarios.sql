-- 022 · Sentimiento de comentarios (piloto). Diseño: docs/superpowers/specs/2026-12-25-comentarios-design.md
-- No guarda autor. El texto llega ya sin correos, números largos ni menciones.
-- No depende de los esquemas auth/storage de Supabase (CI la aplica).
CREATE TABLE IF NOT EXISTS comentarios_marcas (
    cliente_id      BIGINT      PRIMARY KEY REFERENCES clientes(id) ON DELETE CASCADE,
    activo          BOOLEAN     NOT NULL DEFAULT TRUE,
    visible_cliente BOOLEAN     NOT NULL DEFAULT FALSE,
    creado_en       TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS comentarios (
    id                 BIGSERIAL   PRIMARY KEY,
    publicacion_id     BIGINT      NOT NULL REFERENCES dim_publicacion(id) ON DELETE CASCADE,
    id_externo         TEXT        NOT NULL,
    publicado_en       TIMESTAMPTZ NOT NULL,
    texto              TEXT        NOT NULL,
    respondido         BOOLEAN     NOT NULL DEFAULT FALSE,  -- la marca ya contestó en la red
    sentimiento        TEXT        CHECK (sentimiento IN ('positivo', 'neutro', 'negativo')),
    tema               TEXT        CHECK (tema IN ('queja', 'pregunta', 'elogio', 'spam', 'otro')),
    requiere_respuesta BOOLEAN,
    etiqueta_ia        JSONB,                               -- lo que respondió la IA, no se modifica
    modelo_version     TEXT,
    revisado_por       TEXT,
    revisado_en        TIMESTAMPTZ,
    revision_ciega     BOOLEAN     NOT NULL DEFAULT FALSE,  -- solo estas miden el acuerdo con la IA
    atendido_por       TEXT,
    atendido_en        TIMESTAMPTZ,
    UNIQUE (publicacion_id, id_externo)
);
CREATE INDEX IF NOT EXISTS idx_comentarios_fecha ON comentarios (publicado_en DESC);

ALTER TABLE comentarios_marcas ENABLE ROW LEVEL SECURITY;
ALTER TABLE comentarios        ENABLE ROW LEVEL SECURITY;
