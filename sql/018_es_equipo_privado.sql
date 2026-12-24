-- 018 · es_equipo() sale del esquema public (aviso de seguridad de Supabase).
--
-- DEPENDE DE LOS ESQUEMAS auth Y storage DE SUPABASE: scripts/aplicar_sql.sh la excluye
-- (igual que 003, 011 y 016). Aplicar en Supabase.
--
-- La función es SECURITY DEFINER y vivía en public, que PostgREST publica: cualquier usuario
-- con sesión podía llamarla en /rest/v1/rpc/es_equipo. No se puede solo revocar el permiso,
-- porque las políticas del bucket "marcas" la ejecutan como el usuario que sube el logo.
-- Se mueve a un esquema que la API REST no publica. Las políticas apuntan a la función por
-- su OID, así que siguen funcionando sin recrearlas.
BEGIN;

CREATE SCHEMA IF NOT EXISTS privado;
REVOKE ALL ON SCHEMA privado FROM PUBLIC, anon;
GRANT USAGE ON SCHEMA privado TO authenticated;

ALTER FUNCTION public.es_equipo() SET SCHEMA privado;
REVOKE ALL ON FUNCTION privado.es_equipo() FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION privado.es_equipo() TO authenticated;

COMMIT;
