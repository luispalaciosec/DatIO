import { supabase } from "./supabase";
import type { CambioDeAgente, NotaCliente, PropuestaEnvio, ResultadoPropuesta, RespuestaAsistente, ComentarioPendiente, EtiquetasComentario, MarcaComentarios, RevisionComentarios, LlavesDeCliente, MetasDeCliente, GastosMes, EtiquetasGenoma, MarcaGenoma, RevisionGenoma, EstructuraReporte, ResultadoInvitacion, CatalogoPlataforma, ConsultaDatos, ResultadoDatos, EmpresaCrm, EvaluacionCrm, DisparoCrm,
  ActivoConexion, Conexion, Captura, Catalogos, ClienteAdmin, ClienteDetalle, Rango, Reporte, RespuestaConsulta, TemaAdmin, UsuarioAdmin, AlertaAdmin,
} from "./tipos";

const BASE = import.meta.env.VITE_API_URL as string;

/** Las imágenes copiadas por el radar vienen como ruta relativa a la API (/radar/imagen/…). */
export function urlImagen(u: string | null): string | null {
  if (!u) return null;
  // Solo /radar/… vive en la API; el resto de rutas relativas (p. ej. /clientes/logo.png)
  // son archivos del propio frontend.
  return u.startsWith("/radar/") ? `${BASE}${u}` : u;
}

export class ErrorApi extends Error {
  constructor(public status: number, mensaje: string) {
    super(mensaje);
  }
}

export function tokenRender(): string | null {
  return new URLSearchParams(window.location.search).get("render");
}

async function token(): Promise<string> {
  const render = tokenRender();
  if (render) return render; // PT-11: Playwright abre la vista con un token emitido por la API
  const { data } = await supabase.auth.getSession();
  if (!data.session) throw new ErrorApi(401, "Sesión no iniciada");
  return data.session.access_token;
}

async function llamar<T>(ruta: string, init: RequestInit = {}): Promise<T> {
  const r = await fetch(`${BASE}${ruta}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${await token()}`,
      ...(init.headers ?? {}),
    },
  });
  if (!r.ok) {
    let detalle = r.statusText;
    try {
      detalle = (await r.json()).detail ?? detalle;
    } catch {
      /* sin cuerpo */
    }
    throw new ErrorApi(r.status, detalle);
  }
  return (await r.json()) as T;
}

export const api = {
  reporte: (slug: string) => llamar<Reporte>(`/reportes/${encodeURIComponent(slug)}`),
  consulta: <T>(instancia_id: number, bloque_id: number, rango: Rango, comparar = "periodo_anterior") =>
    llamar<RespuestaConsulta<T>>("/consulta", {
      method: "POST",
      body: JSON.stringify({ instancia_id, bloque_id, ...rango, comparar }),
    }),
  asistente: (slug: string, cuerpo: { pregunta: string; plataforma: string; desde: string; hasta: string }) =>
    llamar<RespuestaAsistente>(`/reportes/${encodeURIComponent(slug)}/asistente`, { method: "POST", body: JSON.stringify(cuerpo) }),
  pdf: async (slug: string, rango: Rango): Promise<Blob> => {
    const q = new URLSearchParams({ desde: rango.desde, hasta: rango.hasta });
    const r = await fetch(`${BASE}/reportes/${encodeURIComponent(slug)}/pdf?${q}`, {
      headers: { Authorization: `Bearer ${await token()}` },
    });
    if (!r.ok) throw new ErrorApi(r.status, r.statusText);
    return r.blob();
  },
  admin: {
    clientes: () => llamar<ClienteAdmin[]>("/admin/clientes"),
    cliente: (id: number) => llamar<ClienteDetalle>(`/admin/clientes/${id}`),
    crearCliente: (cuerpo: { nombre: string; slug: string; sector?: string | null }) =>
      llamar<{ id: number; slug: string }>("/admin/clientes", { method: "POST", body: JSON.stringify(cuerpo) }),
    editarCliente: (id: number, cuerpo: Partial<{ nombre: string; sector: string | null; activo: boolean; asistente_visible: boolean }>) =>
      llamar<ClienteAdmin>(`/admin/clientes/${id}`, { method: "PATCH", body: JSON.stringify(cuerpo) }),
    eliminarCliente: (id: number, confirmar: string) =>
      llamar<{ eliminado: string; filas: Record<string, number> }>(`/admin/clientes/${id}`, { method: "DELETE", body: JSON.stringify({ confirmar }) }),
    guardarTema: (id: number, cuerpo: Partial<TemaAdmin>) =>
      llamar<TemaAdmin>(`/admin/clientes/${id}/tema`, { method: "PUT", body: JSON.stringify(cuerpo) }),
    crearCuenta: (id: number, cuerpo: { plataforma: string; id_externo: string; nombre_cuenta?: string; credencial?: string }) =>
      llamar<{ id: number }>(`/admin/clientes/${id}/cuentas`, { method: "POST", body: JSON.stringify(cuerpo) }),
    editarCuenta: (id: number, cuerpo: { nombre_cuenta?: string; activo?: boolean; credencial?: string }) =>
      llamar<{ estado: string }>(`/admin/cuentas/${id}`, { method: "PATCH", body: JSON.stringify(cuerpo) }),
    guardarUsuario: (cuerpo: { email: string; rol: "cliente" | "equipo"; cliente_id?: number | null }) =>
      llamar<{ email: string }>("/admin/usuarios", { method: "POST", body: JSON.stringify(cuerpo) }),
    desactivarUsuario: (email: string) =>
      llamar<{ estado: string }>(`/admin/usuarios/${encodeURIComponent(email)}`, { method: "DELETE" }),
    usuarios: () => llamar<UsuarioAdmin[]>("/admin/usuarios"),
    crearCompetidor: (cliente_id: number, cuerpo: { plataforma: string; nombre: string; handle: string; orden?: number }) =>
      llamar<{ id: number; handle: string }>(`/admin/clientes/${cliente_id}/competidores`, { method: "POST", body: JSON.stringify(cuerpo) }),
    editarCompetidor: (id: number, cuerpo: { handle: string }) =>
      llamar<{ estado: string }>(`/admin/competidores/${id}`, { method: "PATCH", body: JSON.stringify(cuerpo) }),
    borrarCompetidor: (id: number) => llamar<{ estado: string }>(`/admin/competidores/${id}`, { method: "DELETE" }),
    catalogos: () => llamar<Catalogos>("/admin/catalogos"),
    iniciarConexion: (proveedor: "meta" | "google" | "linkedin" | "tiktok", cliente_id: number) =>
      llamar<{ url: string }>(`/admin/conectar/${proveedor}/iniciar?cliente_id=${cliente_id}`),
    importarBusiness: (cliente_id: number) =>
      llamar<{ conexion_id: number; activos: number }>(`/admin/conectar/meta/business?cliente_id=${cliente_id}`, { method: "POST" }),
    conexion: (id: number) => llamar<Conexion>(`/admin/conexiones/${id}`),
    activarConexion: (id: number, activos: ActivoConexion[]) =>
      llamar<{ cuentas: number[] }>(`/admin/conexiones/${id}/activar`, { method: "POST", body: JSON.stringify({ activos }) }),
    desconectarCuenta: (id: number) =>
      llamar<{ estado: string; revocado_en_plataforma: boolean }>(`/admin/cuentas/${id}/desconectar`, { method: "POST" }),
    gastos: (mes: string) => llamar<GastosMes>(`/admin/gastos?mes=${mes}`),
    gastosActualizarApify: () => llamar<{ leidas: number; fallidas: number }>("/admin/gastos/apify", { method: "POST" }),
    gastosCrearServicio: (cuerpo: { nombre: string; costo_mensual_usd: number; desde: string }) =>
      llamar<{ id: number }>("/admin/gastos/servicios", { method: "POST", body: JSON.stringify(cuerpo) }),
    gastosBajaServicio: (id: number) => llamar<{ estado: string }>(`/admin/gastos/servicios/${id}/baja`, { method: "POST" }),
    gastosEliminarServicio: (id: number) => llamar<{ estado: string }>(`/admin/gastos/servicios/${id}`, { method: "DELETE" }),
    metas: (id: number) => llamar<MetasDeCliente>(`/admin/clientes/${id}/metas`),
    metaCrear: (id: number, cuerpo: { plataforma: string; metrica: string; valor: number }) =>
      llamar<{ id: number }>(`/admin/clientes/${id}/metas`, { method: "POST", body: JSON.stringify(cuerpo) }),
    metaCambiar: (id: number, meta: number, valor: number) =>
      llamar<{ estado: string }>(`/admin/clientes/${id}/metas/${meta}`, { method: "PUT", body: JSON.stringify({ valor }) }),
    metaEliminar: (id: number, meta: number) => llamar<{ estado: string }>(`/admin/clientes/${id}/metas/${meta}`, { method: "DELETE" }),
    propuestas: () => llamar<PropuestaEnvio[]>("/admin/propuestas"),
    propuestaAprobar: (id: number, destinatarios: string[]) =>
      llamar<ResultadoPropuesta>(`/admin/propuestas/${id}/aprobar`, { method: "POST", body: JSON.stringify({ destinatarios }) }),
    propuestaRechazar: (id: number) => llamar<{ estado: string }>(`/admin/propuestas/${id}/rechazar`, { method: "POST" }),
    notas: (id: number) => llamar<NotaCliente[]>(`/admin/clientes/${id}/notas`),
    notaBorrar: (id: number, nota: number) => llamar<{ estado: string }>(`/admin/clientes/${id}/notas/${nota}`, { method: "DELETE" }),
    cambios: (id: number) => llamar<CambioDeAgente[]>(`/admin/clientes/${id}/cambios`),
    llaves: (id: number) => llamar<LlavesDeCliente>(`/admin/clientes/${id}/llaves`),
    llaveCrear: (id: number, cuerpo: { nombre: string; permisos: string[] }) =>
      llamar<{ id: number; llave: string; vence_en: string }>(`/admin/clientes/${id}/llaves`, { method: "POST", body: JSON.stringify(cuerpo) }),
    llaveRevocar: (id: number, llave: number) => llamar<{ estado: string }>(`/admin/clientes/${id}/llaves/${llave}/revocar`, { method: "POST" }),
    comentarios: () => llamar<{ marcas: MarcaComentarios[]; meta_revision: number }>("/admin/comentarios"),
    comentariosConfigurar: (id: number, cuerpo: { activo?: boolean; visible_cliente?: boolean }) =>
      llamar<{ estado: string }>(`/admin/comentarios/${id}`, { method: "PUT", body: JSON.stringify(cuerpo) }),
    comentariosPendientes: (id: number) => llamar<{ total: number; comentarios: ComentarioPendiente[] }>(`/admin/comentarios/${id}/pendientes`),
    comentariosAtender: (id: number, comentario: number, atendido: boolean) =>
      llamar<{ estado: string }>(`/admin/comentarios/${id}/${comentario}/atendido`, { method: "PUT", body: JSON.stringify({ atendido }) }),
    comentariosRevision: (id: number) => llamar<RevisionComentarios>(`/admin/comentarios/${id}/revision`),
    comentariosEtiquetar: (id: number, comentario: number, cuerpo: EtiquetasComentario, ciega: boolean) =>
      llamar<{ ia: EtiquetasComentario | null }>(`/admin/comentarios/${id}/${comentario}/etiquetas?ciega=${ciega}`, { method: "PUT", body: JSON.stringify(cuerpo) }),
    genoma: () => llamar<{ marcas: MarcaGenoma[]; meta_revision: number }>("/admin/genoma"),
    genomaConfigurar: (id: number, cuerpo: { activo?: boolean; visible_cliente?: boolean }) =>
      llamar<{ estado: string }>(`/admin/genoma/${id}`, { method: "PUT", body: JSON.stringify(cuerpo) }),
    genomaRevision: (id: number) => llamar<RevisionGenoma>(`/admin/genoma/${id}/revision`),
    genomaEtiquetar: (id: number, publicacion_id: number, cuerpo: EtiquetasGenoma) =>
      llamar<{ ia: EtiquetasGenoma | null }>(`/admin/genoma/${id}/publicaciones/${publicacion_id}`, { method: "PUT", body: JSON.stringify(cuerpo) }),
    genomaRecalcular: (id: number) => llamar<{ estado: string }>(`/admin/genoma/${id}/recalcular`, { method: "POST" }),
    capturas: (limite = 50) => llamar<Captura[]>(`/admin/capturas?limite=${limite}`),
    guardarCrm: (cliente_id: number, cuerpo: { proveedor: string | null; empresa_ref: string | null; contacto_ref: string | null; config?: Record<string, unknown>; credencial?: string }) =>
      llamar<{ estado: string }>(`/admin/clientes/${cliente_id}/crm`, { method: "PUT", body: JSON.stringify(cuerpo) }),
    probarCrm: (cliente_id: number) => llamar<Record<string, unknown>>(`/admin/clientes/${cliente_id}/crm/probar`, { method: "POST" }),
    empresasCrm: (proveedor: string, cliente_id?: number) =>
      llamar<EmpresaCrm[]>(`/admin/crm/${proveedor}/empresas${cliente_id ? `?cliente_id=${cliente_id}` : ""}`),
    evaluarCrm: (cliente_id: number, ejecutar = false) =>
      llamar<EvaluacionCrm>(`/admin/clientes/${cliente_id}/crm/evaluar?ejecutar=${ejecutar}`, { method: "POST" }),
    disparosCrm: (limite = 100) => llamar<DisparoCrm[]>(`/admin/puente/disparos?limite=${limite}`),
    catalogoDatos: () => llamar<{ plataformas: CatalogoPlataforma[] }>("/admin/datos/catalogo"),
    consultarDatos: (cuerpo: ConsultaDatos) => llamar<ResultadoDatos>("/admin/datos/consulta", { method: "POST", body: JSON.stringify(cuerpo) }),
    descargarCsv: async (cuerpo: ConsultaDatos): Promise<Blob> => {
      const { data } = await supabase.auth.getSession();
      const r = await fetch(`${BASE}/admin/datos/consulta.csv`, {
        method: "POST", body: JSON.stringify(cuerpo),
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${data.session?.access_token ?? ""}` },
      });
      if (!r.ok) throw new ErrorApi(r.status, await r.text());
      return r.blob();
    },
    invitar: (cliente_id: number, emails: string[], enviar_correo = true) =>
      llamar<ResultadoInvitacion>(`/admin/clientes/${cliente_id}/invitar`, { method: "POST", body: JSON.stringify({ emails, enviar_correo }) }),
    estructuraReporte: (cliente_id: number) => llamar<EstructuraReporte>(`/admin/clientes/${cliente_id}/reporte`),
    guardarBloque: (cliente_id: number, bloque_id: number, cuerpo: { oculto: boolean; config: Record<string, unknown> }) =>
      llamar<{ estado: string }>(`/admin/clientes/${cliente_id}/reporte/bloques/${bloque_id}`, { method: "PUT", body: JSON.stringify(cuerpo) }),
    ocultarPagina: (cliente_id: number, pagina_id: number, oculto: boolean) =>
      llamar<{ bloques: number }>(`/admin/clientes/${cliente_id}/reporte/paginas/${pagina_id}`, { method: "PUT", body: JSON.stringify({ oculto }) }),
    enviarReporte: (cliente_id: number, cuerpo: { destinatarios?: string[]; mes?: string }) =>
      llamar<{ estado: string; destinatarios: string[]; periodo: string }>(`/admin/clientes/${cliente_id}/reporte/enviar`, { method: "POST", body: JSON.stringify(cuerpo) }),
    alertas: (abiertas = true) => llamar<AlertaAdmin[]>(`/admin/alertas?abiertas=${abiertas}`),
    resolverAlerta: (id: number, resuelta: boolean) =>
      llamar<{ estado: string }>(`/admin/alertas/${id}`, { method: "PATCH", body: JSON.stringify({ resuelta }) }),
  },
  yo: () => llamar<{ email: string; rol: string; cliente_id: number | null; slug: string | null }>("/yo"),
};
