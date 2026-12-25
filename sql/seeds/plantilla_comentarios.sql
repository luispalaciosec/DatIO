-- Plantilla RRSS Full: bloque «comentarios» al final de Publicaciones en Facebook e Instagram.
-- La API solo lo entrega a quien puede verlo (RepositorioComentarios.puede_ver). Idempotente.
INSERT INTO reporte_bloques (pagina_id, tipo, orden, ancho)
SELECT p.id, 'comentarios', COALESCE(max(b.orden), 0) + 10, 12
FROM   reporte_paginas p
JOIN   reporte_plantillas t ON t.id = p.plantilla_id AND t.nombre = 'RRSS Full'
LEFT   JOIN reporte_bloques b ON b.pagina_id = p.id
WHERE  p.plataforma IN ('meta_ig', 'meta_fb') AND p.slug = 'publicaciones'
  AND  NOT EXISTS (SELECT 1 FROM reporte_bloques x WHERE x.pagina_id = p.id AND x.tipo = 'comentarios')
GROUP  BY p.id;
