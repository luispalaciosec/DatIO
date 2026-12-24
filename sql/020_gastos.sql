-- 020 · Gastos por cliente (/admin/gastos). La IA ya se registra en llm_uso (002).
-- No depende de los esquemas auth/storage de Supabase (CI la aplica).

-- Una corrida de Apify sirve a varios clientes: una fila por cliente con su parte del costo.
CREATE TABLE IF NOT EXISTS gasto_apify (
    id             BIGSERIAL     PRIMARY KEY,
    run_id         TEXT          NOT NULL,
    cliente_id     BIGINT        REFERENCES clientes(id) ON DELETE SET NULL,
    actor          TEXT          NOT NULL,
    iniciada_en    TIMESTAMPTZ   NOT NULL,
    costo_usd      NUMERIC(12,6) NOT NULL,
    actualizado_en TIMESTAMPTZ   NOT NULL DEFAULT NOW(),
    UNIQUE (run_id, cliente_id)
);
CREATE INDEX IF NOT EXISTS idx_gasto_apify_fecha ON gasto_apify (iniciada_en);

-- Servicios de tarifa mensual (Railway, Supabase…). El equipo escribe el monto.
CREATE TABLE IF NOT EXISTS servicios_fijos (
    id                BIGSERIAL     PRIMARY KEY,
    nombre            TEXT          NOT NULL,
    costo_mensual_usd NUMERIC(10,2) NOT NULL CHECK (costo_mensual_usd >= 0),
    desde             DATE          NOT NULL,            -- primer día del primer mes que se paga
    hasta             DATE,                              -- primer día del último mes; NULL = vigente
    CHECK (hasta IS NULL OR hasta >= desde)
);

ALTER TABLE gasto_apify     ENABLE ROW LEVEL SECURITY;
ALTER TABLE servicios_fijos ENABLE ROW LEVEL SECURITY;
