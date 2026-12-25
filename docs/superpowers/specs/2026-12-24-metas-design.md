# Metas mensuales por red

Estado: **aprobado el 2026-12-24**.

## Para qué

Hoy DatIO dice cómo va una métrica, pero no si va bien respecto a lo acordado con el cliente. Con
una meta por red, el equipo se entera a mitad de mes, cuando todavía puede corregir, y el cliente ve
el avance en su reporte.

## Qué se construye

1. **En la ficha del cliente**, pestaña «Metas»: el equipo elige red, métrica y valor mensual
   (ejemplo: Instagram, interacciones, 5.000). La meta se repite cada mes hasta que se cambie.
2. **En el reporte**, el cliente ve avance, cierre proyectado y estado:
   - **Cumplida:** lo acumulado (o el nivel actual, en seguidores) ya alcanza la meta.
   - **En riesgo:** desde el día 10, el cierre proyectado queda por debajo del 90 % de la meta.
   - **En camino:** el resto de casos con proyección.
   - Con el mes cerrado: cumplida o **no cumplida**. Sin datos suficientes: **sin proyección**.
3. **Avisos al equipo**, no al cliente: uno por meta y mes cuando entra en riesgo y otro cuando se
   cumple. Van en el correo de alertas que ya existe y en `/admin/alertas`.

## Fuera de alcance

- Metas por campaña: segunda etapa, cuando alguna cuenta tenga pauta activa. Las tres cuentas de Meta
  Ads conectadas no traen datos y hoy se leen por cuenta, no por campaña.
- Metas de promedios (tasas, posición): no se acumulan en el mes y la proyección no aplica.
- Metas distintas para cada mes.

## Alternativas

| Opción | A favor | En contra |
|---|---|---|
| **Tabla propia de metas por cliente (elegida)** | Una sola meta sirve al reporte, los avisos, el resumen semanal y el asistente | Requiere migración |
| Avisos sobre el objetivo que ya se escribe en cada bloque | Menos trabajo | La meta queda atada a un bloque del reporte: no cubre métricas sin bloque y puede repetirse con valores distintos |

## Cómo funciona

- Tabla `metas`: cliente, red, métrica (de `dim_metrica`) y valor mensual. Una por combinación.
- El cálculo reutiliza `calcular_pacing`; no hay un segundo método de proyección.
- Un bloque nuevo, `metas`, al inicio de la página de métricas de cada red. Sin metas no ocupa espacio.
- El bloque «Avance del mes» toma su objetivo de la misma tabla. Se quita el campo de objetivo del
  editor del reporte, para que no haya dos lugares donde escribirlo. El 2026-12-24 ningún cliente
  tenía un objetivo escrito, así que no hay nada que trasladar.
- Los avisos usan la tabla `alertas` con tipo `meta`. La clave incluye la meta y el mes, y se busca
  también entre las alertas resueltas: resolver un aviso no hace que se repita.
- Un aviso de riesgo se cierra solo cuando la meta deja de estar en riesgo o cambia el mes.

## Permisos

Solo el equipo crea, cambia o quita metas (403 para el cliente). El cliente ve únicamente las suyas,
porque el cliente se deriva de la instancia ya autorizada en el servidor.
