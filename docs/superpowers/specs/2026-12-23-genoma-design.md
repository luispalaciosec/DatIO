# Genoma: qué contenido le funciona a cada marca

Estado: **aprobado el 2026-12-23**. Piloto: Banco Amazonas. Base: ficha 2 de `spec/05` y PT-17.

## Qué recibe el cliente

Una sección nueva en el reporte con tres partes:

1. **Lo que funciona:** hasta 3 hallazgos. Forma del texto (cifras de ejemplo): «En Instagram, los reels
   con rostro coinciden con 1,8 veces las interacciones de las demás de su formato (22 publicaciones)».
2. **Lo que no funciona:** hasta 2 hallazgos, con el mismo formato.
3. **Ideas para el próximo mes:** 3 propuestas de contenido basadas solo en esos hallazgos.

Cada hallazgo enlaza las publicaciones que lo sustentan. Si no hay evidencia, la sección lo dice y no rellena.

## Qué datos hay hoy (Banco Amazonas, 23/12/2026)

| Red | Publicaciones | Interacciones típicas (mediana) | ¿Sirve para el piloto? |
|---|---|---|---|
| Instagram | 113 | reel 44, carrusel 19, imagen 16 | Sí, es la red principal |
| TikTok | 39 | 20 | Sí, con pocos hallazgos |
| Facebook | 123 | 5 | No: con 5 interacciones, una más o menos cambia todo |
| LinkedIn | 20 | imagen 26 | Todavía no: pocas publicaciones y sin miniatura |

Hay unos 4,5 meses de historia y la spec pide 6. El piloto puede empezar, pero sus hallazgos se
presentan como **indicios** hasta febrero de 2027.

## Cómo funciona

1. **Clasificar.** Cada noche, después de la captura, la IA mira la miniatura y el texto de cada
   publicación nueva y guarda: tema, tono, si hay rostro, si la imagen lleva texto y tipo de llamado
   a la acción. El formato, el largo del texto, el día y la hora salen de los datos, sin IA.
2. **Calcular.** Con SQL y Python, sin IA. Se compara la mediana de interacciones de cada atributo
   con la de su misma red y mismo formato, para no confundir «con rostro» con «es reel».
3. **Redactar.** La IA redacta los hallazgos ya calculados y propone las ideas. Toda cifra se valida
   contra los datos, igual que en la narrativa actual. Si no pasa, se usa el texto por reglas.

## Reglas para no recomendar ruido

- Mínimo 8 publicaciones con el atributo y 8 sin él.
- Solo publicaciones con 7 días o más, para que ya hayan acumulado interacciones.
- Solo redes con mediana de 10 interacciones o más.
- La diferencia debe superar el 25 % y mantenerse al remuestrear los datos (bootstrap, 95 %).
- Se comparan muchos atributos a la vez, así que alguno puede salir por azar. Por eso un hallazgo
  pasa de indicio a patrón solo si se repite dos meses seguidos.
- El texto dice «coincide con», nunca «causa». La pauta puede inflar una publicación.

## Control de calidad de la IA

Antes de mostrar nada al banco, Geeks etiqueta a mano 30 publicaciones. Un atributo en el que la IA
coincida menos del 80 % no se usa. El equipo puede corregir etiquetas desde el admin.

## Modelo y costo

| Tarea | Modelo | Costo estimado |
|---|---|---|
| Clasificar | Claude Haiku 5.5 | centavos por las 295 publicaciones del banco, una sola vez |
| Redactar | Claude Sonnet 5.6 | menos de 2 centavos por marca y mes |

Una sola clave (`ANTHROPIC_API_KEY`) para todas las marcas. Los modelos siguen en `LLM_MODELOS`, no
en el código. Las publicaciones ya son públicas: no se envían datos de clientes del banco.

## Cambios técnicos

- La tabla `publicacion_atributos` ya existe. Migración 019: quién corrigió la etiqueta y tabla de hallazgos por mes.
- Módulo `backend/api/genoma/`, un paso nuevo en el cron y un bloque nuevo en el reporte.
- Las miniaturas de Meta y TikTok caducan: se descargan al clasificar y no se guardan.
- Tests con respuestas grabadas, caso de error y aislamiento entre clientes (403).

## Fuera del piloto

Color dominante, duración del video, Facebook, LinkedIn y combinaciones de varios atributos (con 113
publicaciones casi ninguna llega a 8).

## Decisiones (aprobadas por Luis el 2026-12-23)

1. **Proveedor:** usar Anthropic en lugar de Gemini, DeepSeek y Together. Recomendado: sí.
2. **Batch API:** la regla del proyecto pide clasificar por lotes. Con este volumen ahorra centavos y
   añade complejidad. Recomendado: llamadas directas en el piloto, y lotes al llegar a ~40 marcas.
3. **Quién lo ve:** recomendado, solo Geeks el primer mes; el banco, después de la revisión de las 30.
