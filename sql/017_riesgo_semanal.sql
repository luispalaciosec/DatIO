-- 017 · Foto semanal de cuentas en riesgo (B, versión ligera de PT-19 sin CRM).
--
-- Cada lunes el cron calcula un puntaje de riesgo por marca con datos de plataforma y visitas
-- al reporte, y lo guarda aquí para que el correo al equipo diga si la marca empeoró o mejoró
-- frente a la semana anterior. Interno: ningún endpoint lo expone al cliente.
-- No depende de los esquemas auth/storage de Supabase (CI la aplica).

CREATE TABLE IF NOT EXISTS riesgo_semanal (
    cliente_id  BIGINT      NOT NULL REFERENCES clientes(id) ON DELETE CASCADE,
    semana      DATE        NOT NULL,          -- lunes de la semana evaluada
    puntaje     INT         NOT NULL,
    nivel       TEXT        NOT NULL CHECK (nivel IN ('rojo', 'amarillo', 'verde')),
    senales     JSONB       NOT NULL DEFAULT '[]',
    creado_en   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (cliente_id, semana)
);
-- Como el resto del esquema public (ver 011): sin acceso para anon/authenticated.
ALTER TABLE riesgo_semanal ENABLE ROW LEVEL SECURITY;
