# Escritura por MCP

Estado: **aprobado el 2026-12-27**. Paso 4 de 5 del plan de API y MCP.

## Para qué

Que un agente como Claude deje en DatIO lo que encuentra al leer los datos, sin que una persona lo
copie a mano, y que el equipo sepa siempre quién hizo qué.

## Qué se construye

| Herramienta | Qué hace | Permiso | Cómo se deshace |
|---|---|---|---|
| `create_alert` | Alerta del cliente, de tipo `agente` | `write:alertas` | Se marca resuelta |
| `add_report_note` | Nota interna sobre un mes o una red | `write:notas` | Se borra en «Notas» |
| `add_competitor` | Competidor nuevo en el radar | `write:competencia` | Se quita en «Competidores» |

Migración 025: tablas `notas_cliente` y `auditoria`, y la columna `alertas.cliente_id`.

## Reglas

- El cliente sale de la llave. Los permisos de escritura empiezan desmarcados.
- El cambio y su registro van en la misma transacción: sin registro no hay cambio.
- Una sola escritura a la vez por cliente, para que los topes valgan con órdenes simultáneas.
- Una orden idéntica en 24 horas devuelve el primer resultado si lo creado sigue vigente. Con
  `clave_unica`, siempre; la misma clave con otro contenido se rechaza.
- 30 escrituras por minuto y por llave, y 6 competidores por red. El tope no afecta a la pantalla.
- Las notas son solo del equipo: el cliente no las ve ni salen en el reporte.
- Un competidor nuevo sí aparece en la comparación del reporte y suma costo de captura. La
  herramienta pide confirmar el perfil con la persona.
- Las alertas de un agente no envían correo ni se cierran solas.

## Diferencias con el contrato IO

- El límite y la clave repetida se responden como error de la herramienta, no con 429 y 409: es lo
  que el agente lee. El límite general de la llave sí responde 429.
- El registro no se borra todavía. El contrato habla de 24 meses, por validar con el abogado.

## Alternativas

- **Tope de 8 competidores por cliente:** aprobado primero, pero dos clientes ya lo pasaban o lo
  tenían lleno al sumar sus redes. Se cambió a 6 por red.
- **Plan y confirmación en dos llamadas:** el contrato lo pide desde el nivel 2. Estas tres acciones
  son internas y se deshacen.
