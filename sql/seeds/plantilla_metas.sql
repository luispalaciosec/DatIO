-- Plantilla RRSS Full: bloque «metas» al inicio de la página de métricas de cada red, justo antes
-- del primer título de sección (si empata en orden, gana el id: queda después del banner).
-- La API solo lo entrega si el cliente tiene metas en esa red. Idempotente.
INSERT INTO reporte_bloques (pagina_id, tipo, orden, ancho)
SELECT p.id, 'metas', min(b.orden) - 1, 12
FROM   reporte_paginas p
JOIN   reporte_plantillas t ON t.id = p.plantilla_id AND t.nombre = 'RRSS Full'
JOIN   reporte_bloques b ON b.pagina_id = p.id AND b.tipo = 'titulo_seccion'
WHERE  p.plataforma IS NOT NULL AND p.slug IN ('metricas', 'busqueda')
  AND  NOT EXISTS (SELECT 1 FROM reporte_bloques x WHERE x.pagina_id = p.id AND x.tipo = 'metas')
GROUP  BY p.id;
