# Asistente para preguntar a los datos

Estado: **aprobado por Luis el 2026-12-25** (opción A: consultas preparadas).

## Para qué
Que el gerente de marketing pregunte «¿cuál fue mi mejor reel?» y reciba la respuesta sin buscar en el reporte.

## Cómo funciona
1. Botón «Preguntar» en el reporte: abre un panel con preguntas de ejemplo.
2. La IA (tarea `agente`) elige de 1 a 4 consultas de una lista cerrada: resumen con comparación,
   evolución, publicaciones, metas y competencia. Devuelve JSON; lo que no valida se descarta.
3. DatIO las ejecuta y formatea cada cifra. Los cambios (%) y los valores más altos también los calcula DatIO.
4. La IA redacta con esas tablas. Debajo del texto siempre se muestran las tablas, con red y fechas.

## Reglas
- **Aislamiento:** el cliente sale del reporte ya autorizado para el token, nunca del cuerpo ni de la IA.
- **Alcance:** solo redes, métricas y secciones de bloques visibles en ese reporte. Lo que el equipo oculta
  al cliente tampoco lo responde el asistente. Vale igual para el equipo: prueba lo mismo que verá el cliente.
- **Cifras:** todo número, porcentaje y fecha del texto debe estar en las tablas. Cantidades con letras
  («el doble», «mil») se rechazan. Si algo no cuadra, se muestran las tablas sin el texto.
- **Sin causas:** el texto no afirma por qué pasó algo; dice qué cambió a la vez.
- **Sin datos:** lo dice y, si existen, indica desde qué fecha los hay. No gasta la segunda llamada.
- Los textos de las publicaciones no se envían a la IA: se ven en la tabla.
- **Límite:** 20 preguntas al día por cliente (hora de Ecuador), equipo incluido. Una caída de la IA no cuenta.
- **Visibilidad:** empieza solo para el equipo; se activa en la ficha del cliente (`clientes.asistente_visible`).
- **Registro:** se guarda la pregunta con correos y números largos tapados, 90 días. No se guarda la respuesta.
- Cada pregunta se responde por separado: no recuerda la anterior.

## Enfoques
A. Consultas preparadas (elegido). B. La IA escribe SQL: responde más, pero un error pasa inadvertido.
