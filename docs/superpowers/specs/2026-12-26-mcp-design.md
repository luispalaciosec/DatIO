# Servidor MCP de solo lectura

Estado: **aprobado el 2026-12-26**. Paso 3 de 5 del plan de API y MCP.

## Para qué

Que un agente como Claude consulte los resultados de un cliente sin que nadie copie cifras a mano.

## Qué se construye

`https://api.datio.work/mcp`, con seis herramientas. La credencial es una llave de cliente.

| Herramienta | Responde | Permiso |
|---|---|---|
| `list_clients` | El cliente de la llave, sus redes, métricas y fechas con datos | Cualquiera |
| `get_metrics` | Cifras de una red en un período, comparadas o por día, semana o mes | `read:metricas` |
| `get_report` | Resumen de un mes: cifras, metas y mejores publicaciones | `read:reporte` |
| `list_posts` | Cada publicación de una red con su enlace y sus cifras como número (agregada el 2026-12-27) | `read:metricas` |
| `list_alerts` | Alertas de las cuentas del cliente, sin el detalle técnico | `read:alertas` |
| `compare_competitors` | La marca frente a su competencia | `read:competencia` |

## Reglas

- El cliente sale de la llave. Ninguna herramienta lo recibe como parámetro.
- Las consultas son las del asistente (`api/asistente/`): solo lo que muestra el reporte del cliente,
  con las mismas cifras. DatIO no llama a ninguna IA.
- El texto de las publicaciones no se entrega: lo escriben terceros y puede traer instrucciones.
  `list_posts` sí da el enlace, solo si tiene la forma de un enlace normal.
- `list_posts` da todas las cifras guardadas de cada publicación, no solo las del reporte.
- Tiempo de visualización de reels: la documentación de Meta no dice la unidad y se guarda como
  milisegundos. Hay que comprobarlo con un reel real. **El seed de métricas se aplica antes de desplegar.**
- Sin sesiones ni lotes. 120 consultas por minuto y por llave.
- Un fallo interno responde un mensaje genérico y avisa al equipo por correo.

## Diferencias con el contrato IO

- Las cifras van como texto con formato de Ecuador, igual que en el reporte, y cada respuesta lo
  aclara. El contrato pide montos como texto decimal; cambiarlo daría dos versiones de cada cifra.
- El formato de error del contrato se usa en los rechazos de acceso y de límite. Los errores de una
  herramienta van como mensaje, que es lo que el agente lee.
- `/.well-known/io.json` queda para cuando el producto pase la prueba de conformidad.

## Alternativas

- **Escribir el protocolo a mano:** evita una dependencia, pero hay que mantener dos versiones del
  protocolo. Se usa la librería oficial `mcp`.
- **OAuth por persona:** queda para después, cuando se decida entre Supabase y el servidor de BackIO.
