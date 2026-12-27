# Proponer el envío de un reporte por MCP

Estado: **aprobado el 2026-12-27**. Paso 5 de 5 del plan de API y MCP.

## Para qué

Que un agente como Claude deje listo el envío de un reporte sin que el correo salga solo. El
cliente recibe algo únicamente cuando una persona del equipo lo aprueba.

## Cómo funciona

1. `propose_report_send(mes, motivo)` crea una propuesta pendiente. Permiso `write:propuestas`,
   desmarcado al crear la llave.
2. El equipo recibe un correo y ve la propuesta en «Alertas», bloque «Por aprobar».
3. Una persona aprueba (y se envía) o rechaza. A las 24 horas vence.

Migración 026: tabla `propuestas_envio` y columna `envios_reporte.al_cliente`.

## Reglas

- **Nadie elige destinatarios:** son los usuarios activos del cliente. La pantalla devuelve los que
  mostró solo para comprobar que no cambiaron; si cambiaron, no se envía.
- **Una llave no aprueba.** Aprobar y rechazar piden sesión del equipo.
- Solo meses terminados, una propuesta pendiente por cliente y mes, y 5 al día por cliente.
- Revocar la llave cancela sus propuestas pendientes.
- Dos aprobaciones a la vez envían una sola vez: la primera toma la propuesta.
- Si el mes se envió después de llegar la propuesta, aprobar se rechaza. Si ya se había enviado
  antes, la pantalla lo avisa y se puede reenviar.
- La decisión se registra en `auditoria` antes de enviar, y el resultado después. Sin registro no
  sale nada.
- Si el servicio de correo no responde, el envío queda «sin confirmar», no fallido: pudo salir. La
  pantalla lo avisa, también en la siguiente propuesta del mes, y el automático no lo repite.
- Un envío fallido no se reintenta solo. Se propone otra vez o se envía desde la ficha.

## Envío automático

Los días 1 a 5 el cron salta un mes que ya se envió a los usuarios del cliente, sea por una
propuesta aprobada o con «Enviar al cliente ahora». Una prueba a otro correo no cuenta. Los envíos
a mano anteriores a la migración 026 tampoco, porque no quedó registrado a quién iban dirigidos.

## Límites conocidos

- Si el servidor se reinicia a mitad de un envío, la propuesta queda en `enviando`. No se reintenta,
  para no duplicar el correo: hay que mirar los envíos en la ficha.
- Aprobar en el mismo minuto en que corre el cron podría enviar dos veces.

## Alternativas

- **Que el agente envíe con confirmación en el chat:** quien confirma allí no es necesariamente del
  equipo, y el correo no se deshace.
- **Aprobar desde el correo con un enlace:** evita entrar a DatIO, pero un correo reenviado
  permitiría aprobar.
