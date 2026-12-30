-- 027 · Radar de competencia: fallos por perfil y compartidos de cada publicación.
-- No depende de los esquemas auth/storage de Supabase (CI la aplica).

-- Apify cobra también los perfiles que no existen: tras 2 días de fallo el radar deja de
-- consultarlos hasta que alguien corrija el usuario (api/etl/radar_estado.py).
ALTER TABLE cliente_competidores ADD COLUMN IF NOT EXISTS fallos SMALLINT NOT NULL DEFAULT 0;
ALTER TABLE cliente_competidores ADD COLUMN IF NOT EXISTS fallo_motivo TEXT
    CHECK (fallo_motivo IN ('no_existe', 'sin_datos', 'apify', 'sin_credito'));
ALTER TABLE cliente_competidores ADD COLUMN IF NOT EXISTS fallo_en DATE;
-- El usuario cambió (o se confirmó tras un fallo): se captura sin esperar la semana.
ALTER TABLE cliente_competidores
    ADD COLUMN IF NOT EXISTS por_capturar BOOLEAN NOT NULL DEFAULT FALSE;

-- Los promedios de Facebook y TikTok salen de las publicaciones guardadas, y sus interacciones
-- incluyen los compartidos. NULL = la red no los da, se guardó
-- antes de esta migración o es de un usuario anterior: no entra en los promedios.
ALTER TABLE competidor_publicaciones ADD COLUMN IF NOT EXISTS compartidos NUMERIC;
