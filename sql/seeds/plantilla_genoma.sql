-- Plantilla RRSS Full: página «Genoma» (transversal a las redes). Idempotente. La API solo la
-- entrega en las marcas de genoma_marcas y a quien puede verla (RepositorioGenoma.puede_ver).
DO $$
DECLARE v_plantilla BIGINT; v_pagina BIGINT;
BEGIN
  SELECT id INTO v_plantilla FROM reporte_plantillas WHERE nombre = 'RRSS Full';
  IF v_plantilla IS NULL THEN RETURN; END IF;
  SELECT id INTO v_pagina FROM reporte_paginas
   WHERE plantilla_id = v_plantilla AND plataforma IS NULL AND slug = 'genoma';
  IF v_pagina IS NULL THEN
    INSERT INTO reporte_paginas (plantilla_id, plataforma, slug, titulo, orden)
    VALUES (v_plantilla, NULL, 'genoma', 'Genoma de contenido', 900) RETURNING id INTO v_pagina;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM reporte_bloques WHERE pagina_id = v_pagina AND tipo = 'genoma') THEN
    INSERT INTO reporte_bloques (pagina_id, tipo, orden, ancho) VALUES (v_pagina, 'genoma', 10, 12);
  END IF;
END $$;
