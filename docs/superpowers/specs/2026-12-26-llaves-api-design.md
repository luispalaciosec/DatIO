# Llaves de API por cliente

Estado: **aprobado el 2026-12-26**. Paso 2 de 5 del plan de API y MCP.

## Para qué

Que un programa (Claude, n8n) pueda leer los datos de un cliente sin usar la sesión de una persona.
Este paso crea y controla las llaves. Las consultas de datos llegan con el MCP, en el paso 3.

## Qué se construye

- Pestaña «Llaves» en la ficha del cliente: crear, ver y revocar. Solo el equipo.
- `GET /v1/llave`: responde a qué cliente pertenece la llave, sus permisos y cuándo vence.

## Reglas

- Una llave, un cliente. El cliente sale de la llave, nunca de la petición.
- La llave completa se muestra una vez. En la base quedan su SHA-256 y los primeros caracteres.
- Vence a los 12 meses. Deja de funcionar antes si se revoca, si el cliente se desactiva o si quien
  la creó pierde el acceso al equipo.
- 120 consultas por minuto y por llave, contadas en la base. Al pasarse: 429 con `Retry-After`.
- Sector financiero o vacío: sin llaves, salvo que Luis lo autorice y se cambie a mano
  `clientes.llaves_autorizadas`. Si el sector pasa a ser financiero, las llaves que ya existían
  también dejan de funcionar.
- Una llave no es una sesión: no abre reportes ni la administración.

## Alternativas

- **Una llave de Geeks para todos los clientes:** más cómoda, pero una fuga expone a todos.
- **OAuth personal con Supabase:** queda para después; sus tokens hoy entrarían con todos los
  permisos de la persona.
