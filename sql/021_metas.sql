-- 021 · Metas mensuales por cliente, red y métrica. Se repiten cada mes hasta que se cambien.
-- No depende de los esquemas auth/storage de Supabase (CI la aplica).
CREATE TABLE IF NOT EXISTS metas (
    id             BIGSERIAL   PRIMARY KEY,
    cliente_id     BIGINT      NOT NULL REFERENCES clientes(id) ON DELETE CASCADE,
    plataforma     TEXT        NOT NULL REFERENCES plataformas(codigo),
    metrica_codigo TEXT        NOT NULL REFERENCES dim_metrica(codigo),
    valor          NUMERIC     NOT NULL CHECK (valor > 0),
    actualizado_en TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (cliente_id, plataforma, metrica_codigo)
);
ALTER TABLE metas ENABLE ROW LEVEL SECURITY;

-- Cambiar una meta cambia respuestas ya guardadas en la caché de /consulta (ver 015).
DROP TRIGGER IF EXISTS tocar_config_version ON metas;
CREATE TRIGGER tocar_config_version AFTER INSERT OR UPDATE OR DELETE ON metas
FOR EACH STATEMENT EXECUTE FUNCTION tocar_config_version();
