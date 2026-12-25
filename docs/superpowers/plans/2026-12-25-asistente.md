# Asistente: plan de implementación

**Goal:** responder preguntas del reporte con consultas preparadas y cifras comprobadas.
**Spec:** `docs/superpowers/specs/2026-12-25-asistente-design.md`

## Review Focus
- Métrica oculta por el equipo: no aparece en el alcance ni se puede consultar.
- Período con datos a medias: se recorta, se avisa y no se compara contra días sin datos.
- Cifra, fecha o cantidad con letras que no está en las tablas: el texto no se muestra.
- Preguntas simultáneas en el límite de 20: ninguna se cuela.
- La IA cae o tarda: mensaje claro y la pregunta no cuenta.

## Tareas
- [x] 1. `sql/023_asistente.sql`: `clientes.asistente_visible`, `asistente_preguntas`.
- [x] 2. `api/asistente/cifras.py`: `cifras_ajenas(texto, datos) -> list[str]`.
- [x] 3. `api/asistente/alcance.py`: `construir_alcance(pool, instancia) -> dict[str, Red]`.
- [x] 4. `api/asistente/plan.py`: `leer_plan(salida, redes) -> list[Consulta]`.
- [x] 5. `api/asistente/datos.py`: `ejecutar(ctx, consulta) -> list[Tabla]`.
- [x] 6. `api/asistente/{repositorio,servicio,router}.py`: `POST /reportes/{slug}/asistente`.
- [x] 7. Ficha del cliente, marca `asistente` en `GET /reportes/{slug}`, borrado a 90 días.
- [x] 8. `reporte/Asistente.tsx`: panel `<dialog>`, preguntas de ejemplo, tablas, errores.
- [x] 9. Política de privacidad, README, revisión visual y de acabado.
