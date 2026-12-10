# Cuentas en riesgo (B) — diseño

Aprobado por Luis el 2026-12-10. Versión ligera de PT-19 (Health score) **sin CRM**.

## Qué es
Cada lunes el cron envía al equipo de Geeks un correo con las marcas activas ordenadas de más a
menos riesgo, cada una con sus motivos y si empeoró o mejoró frente a la semana anterior.
**Interno: nunca se expone al cliente** (no hay endpoint; solo correo al equipo).

## Señales (cifras calculadas por código, sin LLM)
Ventana actual = 28 días que terminan ayer; ventana previa = los 28 anteriores.

| Código | Regla | Peso |
|---|---|---|
| `interacciones_baja` | suma de `interacciones` (redes sociales) ≥20 % menor que la previa | 3 |
| `visibilidad_baja` | suma de `impresiones` (o `alcance` si no hay) ≥20 % menor | 2 |
| `sin_publicar` | ≥10 días desde la última publicación en cualquier red | 3 |
| `pauta_rinde_menos` | hay inversión en Meta Ads y clics por USD cae ≥30 % | 2 |
| `datos_rotos` | alguna alerta operativa abierta en sus cuentas | 2 |
| `reporte_sin_uso` | sin usuarios cliente invitados, o sin visitas de clientes en 30 días | 3 |

Guardas contra ruido: una ventana necesita ≥20 días con dato y la previa un volumen mínimo
(100 interacciones / 1.000 impresiones / USD 20); si no, la señal no se evalúa.
Las visitas del equipo no cuentan como uso del cliente.

Puntaje = suma de pesos. **Rojo ≥5, amarillo ≥2, verde <2.**

## Piezas
- `sql/017_riesgo_semanal.sql`: foto semanal `(cliente_id, semana, puntaje, nivel, senales)`,
  para comparar con la semana anterior. RLS activo como el resto de `public`.
- `api/riesgo/`: `repositorio.py` (SQL), `servicio.py` (reglas puras + corrida),
  `correo.py` (HTML con el estilo del resumen de alertas, vía Resend).
- `api/etl/cli.py`: corre los lunes después de las alertas; `--forzar-riesgo` lo corre cualquier
  día. Destinatarios: usuarios de equipo + `alertas_destinatarios_extra`.

## Fuera de alcance
Señales del CRM (PT-19 completo) y pantalla en el admin.

## Desvío de la spec (documentar en el PR)
PT-19 está bloqueado por el CRM; esto usa solo datos de plataforma y visitas al reporte.
