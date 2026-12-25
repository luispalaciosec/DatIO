# Comentarios: plan de implementación

**Spec:** docs/superpowers/specs/2026-12-25-comentarios-design.md

- [x] 1. `sql/022_comentarios.sql`, `api/comentarios/texto.py` (`enmascarar`), `captura.py` (`capturar`)
- [x] 2. `clasificar.py` (`clasificar_pendientes`), `repositorio.py` (`RepositorioComentarios`)
- [x] 3. `servicio.py` (`correr_comentarios`, `correr_avisos`), cron, mantenimiento
- [x] 4. `router.py` (`/admin/comentarios`), resolvedor `comentarios`, filtro en `/consulta` y en la estructura
- [x] 5. Web: bloque del reporte, pantalla del equipo, política de privacidad

## Review Focus
- Una publicación falla al leerse: no se borran sus comentarios guardados.
- La IA omite o repite un comentario del lote: ese queda pendiente y el resto se guarda.
- Comentario con instrucciones para la IA: se trata como texto.
- Comentario editado en la red: se vuelve a clasificar, salvo que una persona lo haya etiquetado.
- El cliente pide el bloque por su id sin tenerlo visible: 404.
