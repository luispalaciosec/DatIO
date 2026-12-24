-- 019 · Genoma de contenido (PT-17, piloto). Diseño: docs/superpowers/specs/2026-12-23-genoma-design.md
--
-- publicacion_atributos (001) guarda la etiqueta vigente; aquí se añade qué dijo la IA y quién la
-- revisó, para medir el acuerdo. Los hallazgos y el texto se guardan por mes.
-- No depende de los esquemas auth/storage de Supabase (CI la aplica).

ALTER TABLE publicacion_atributos
    ADD COLUMN IF NOT EXISTS etiqueta_ia  JSONB,        -- lo que respondió la IA, no se modifica
    ADD COLUMN IF NOT EXISTS revisado_por TEXT,         -- correo de quien etiquetó a mano
    ADD COLUMN IF NOT EXISTS revisado_en  TIMESTAMPTZ;

-- Marcas con Genoma activo. visible_cliente solo tiene efecto con la revisión completa.
CREATE TABLE IF NOT EXISTS genoma_marcas (
    cliente_id      BIGINT      PRIMARY KEY REFERENCES clientes(id) ON DELETE CASCADE,
    activo          BOOLEAN     NOT NULL DEFAULT TRUE,
    visible_cliente BOOLEAN     NOT NULL DEFAULT FALSE,
    creado_en       TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS genoma_informes (
    cliente_id   BIGINT      NOT NULL REFERENCES clientes(id) ON DELETE CASCADE,
    mes          DATE        NOT NULL,                  -- primer día del mes
    ideas        JSONB       NOT NULL DEFAULT '[]',
    fuente       TEXT        NOT NULL CHECK (fuente IN ('ia', 'reglas')),
    con_revision BOOLEAN     NOT NULL,                  -- se calculó con las 30 revisadas
    analizadas   INT         NOT NULL,
    generado_en  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (cliente_id, mes)
);

-- Todos los hallazgos que pasan las reglas; solo los que tienen `texto` se muestran. El resto
-- hace falta para saber si un hallazgo se repite al mes siguiente.
CREATE TABLE IF NOT EXISTS genoma_hallazgos (
    cliente_id    BIGINT  NOT NULL,
    mes           DATE    NOT NULL,
    plataforma    TEXT    NOT NULL REFERENCES plataformas(codigo),
    atributo      TEXT    NOT NULL,
    valor         TEXT    NOT NULL,
    direccion     TEXT    NOT NULL CHECK (direccion IN ('funciona', 'no_funciona')),
    veces         NUMERIC NOT NULL,
    ic_inf        NUMERIC NOT NULL,
    ic_sup        NUMERIC NOT NULL,
    n_con         INT     NOT NULL,
    n_sin         INT     NOT NULL,
    estado        TEXT    NOT NULL CHECK (estado IN ('indicio', 'patron')),
    publicaciones BIGINT[] NOT NULL,
    orden         INT,
    texto         TEXT,
    PRIMARY KEY (cliente_id, mes, plataforma, atributo, valor),
    FOREIGN KEY (cliente_id, mes) REFERENCES genoma_informes(cliente_id, mes) ON DELETE CASCADE
);

-- Como el resto del esquema public (ver 011): sin acceso para anon/authenticated.
ALTER TABLE genoma_marcas    ENABLE ROW LEVEL SECURITY;
ALTER TABLE genoma_informes  ENABLE ROW LEVEL SECURITY;
ALTER TABLE genoma_hallazgos ENABLE ROW LEVEL SECURITY;
