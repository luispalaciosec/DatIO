# Sentimiento de comentarios (Facebook e Instagram)

Estado: **aprobado por Luis el 2026-12-25** (opción A: clasificar cada comentario). Piloto: Banco Amazonas.

## Para qué
Saber qué dice la gente en las publicaciones y qué comentarios necesitan respuesta, sin leerlos uno por uno.

## Cómo funciona
1. Cada noche se leen los comentarios de las publicaciones de los últimos 180 días que tienen alguno.
   Releerlos todos recoge los tardíos y borra de DatIO los que ya no están en la red.
2. La IA (tarea `clasificacion`) marca sentimiento, tema (queja, pregunta, elogio, spam, otro) y si
   necesita respuesta. Va en lotes de 20.
3. El equipo ve en `/admin/comentarios` los pendientes de los últimos 30 días, los marca como atendidos
   o corrige la etiqueta. Si la marca ya respondió en la red, el comentario sale solo de la lista.
4. El cliente ve en «Publicaciones» de cada red el porcentaje de cada sentimiento, los temas y ejemplos.
5. Correo al equipo si un día acumula 3 o más comentarios negativos.

## Reglas
- **Autor:** se compara en memoria con la cuenta de la marca y se descarta. Nunca se guarda, tampoco en raw.
- **Texto:** correos, números de 7 dígitos o más y menciones se tapan antes de guardar y de enviar a la IA.
  Un nombre escrito a mano dentro del comentario no se puede detectar de forma fiable.
- **Raw:** se guarda antes de normalizar, ya sin autor y tapado. Se borra a los 35 días; los comentarios, a
  los 13 meses. Es una excepción a «raw append-only», por tratarse de texto de terceros.
- Los porcentajes los calcula SQL, sin contar el spam. Con menos de 20 comentarios no se muestran.
- El cliente lo ve solo si el equipo lo activa, y eso exige 50 revisados a ciegas y 80 % de acuerdo en
  sentimiento. Las correcciones hechas desde los pendientes no cuentan para ese acuerdo.

## Enfoques
A. Clasificar cada comentario (elegido). B. Resumen mensual con IA: no dice qué responder ni permite comprobar cifras.

## Fuera del piloto
TikTok (el permiso no incluye comentarios), LinkedIn, comentarios en anuncios y responder desde DatIO.
