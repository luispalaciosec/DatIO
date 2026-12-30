// Contratos con el backend (PT-08). No cambiar sin acuerdo.

export type Estado = "consolidado" | "provisional" | "proyectado";

export interface Tema {
  nombre: string;
  slug: string;
  logo_url: string | null;
  banner_url: string | null;
  color_primario: string;
  color_secundario: string;
  color_acento: string;
  fuente_titulos: string;
  fuente_cuerpo: string;
  modo_oscuro: boolean;
}

export interface Bloque {
  id: number;
  tipo: string;
  orden: number;
  ancho: number;
  config: Record<string, unknown>;
}

export interface Pagina {
  id: number;
  plataforma: string | null;
  slug: string;
  titulo: string;
  orden: number;
  icono: string | null;
  cuentas: number; // cuentas activas del cliente en esta red
  bloques: Bloque[];
}

export interface TablaAsistente {
  titulo: string;
  columnas: string[];
  filas: string[][];
  nota: string;
  detalles: Array<{ texto: string | null; enlace: string | null }> | null;
}

export interface RespuestaAsistente {
  estado: "respondida" | "solo_datos" | "sin_datos" | "limite";
  texto: string | null;
  tablas: TablaAsistente[];
  avisos: string[];
  restantes: number;
}

export interface Reporte {
  es_equipo?: boolean;
  asistente?: boolean;
  instancia_id: number;
  nombre_publico: string | null;
  slug_publico: string;
  tema: Tema;
  paginas: Pagina[];
}

export interface RespuestaConsulta<T = unknown> {
  datos: T;
  estado: Estado;
  meta: Record<string, unknown> & { tipo: string; cuentas?: number };
}

export interface Kpi {
  metrica: string;
  etiqueta: string;
  valor: number | null;
  anterior: number | null;
  delta: number | null;
  formato: "entero" | "porcentaje" | "moneda" | "duracion";
  decimales: number;
  unidad: string | null;
  sparkline: number[];
}

export interface SerieLeyenda {
  metrica: string;
  etiqueta: string;
  color: string | null;
  nota: string | null;
  unidad: string | null;
}

export interface DatosSerie {
  puntos: Array<{ periodo: string } & Record<string, number | null>>;
  series: SerieLeyenda[];
}

export interface Publicacion {
  id: number;
  tipo: string | null;
  publicado_en: string | null;
  permalink: string | null;
  caption: string | null;
  thumbnail_url: string | null;
  metricas: Record<string, number>;
}

export interface Rango {
  desde: string; // AAAA-MM-DD
  hasta: string;
}

// ---- administración ----------------------------------------------------------

export interface ClienteAdmin {
  id: number;
  nombre: string;
  slug: string;
  sector: string | null;
  activo: boolean;
  creado_en: string;
  cuentas: number;
  usuarios: number;
  slug_publico: string | null;
  color_primario: string | null;
  logo_url: string | null;
}

export interface TemaAdmin {
  logo_url: string | null;
  banner_url: string | null;
  color_primario: string;
  color_secundario: string;
  color_acento: string;
  fuente_titulos: string;
  fuente_cuerpo: string;
  modo_oscuro: boolean;
}

export interface CuentaAdmin {
  id: number;
  plataforma: string;
  plataforma_nombre: string;
  id_externo: string;
  nombre_cuenta: string | null;
  activo: boolean;
  tiene_credencial: boolean;
  ultima_captura: string | null;
}

export interface UsuarioAdmin {
  email: string;
  rol: "cliente" | "equipo";
  cliente_id: number | null;
  cliente_nombre: string | null;
  activo: boolean;
}

export interface AlertaAdmin {
  id: number;
  cuenta_id: number | null;
  tipo: "anomalia" | "oportunidad" | "operativa" | "comercial" | "meta" | "agente";
  severidad: "alta" | "media" | "baja";
  titulo: string;
  detalle: Record<string, unknown> | null;
  resuelta: boolean;
  creada_en: string;
  plataforma: string | null;
  nombre_cuenta: string | null;
  cliente: string | null;
  cliente_id: number | null;
}

export interface CompetidorAdmin {
  id: number;
  plataforma: string;
  plataforma_nombre: string;
  nombre: string;
  handle: string;
  logo_url: string | null;
  orden: number;
  ultimo_snapshot: string | null;
  estado_radar: "sin_soporte" | "pendiente" | "ok" | "fallo" | "pausado" | "sin_servicio";
  fallo_motivo: "no_existe" | "sin_datos" | "apify" | "sin_credito" | null;
}

export interface ClienteDetalle {
  id: number;
  nombre: string;
  slug: string;
  sector: string | null;
  activo: boolean;
  asistente_visible: boolean;
  crm_proveedor: "prometio" | "hubspot" | null;
  crm_empresa_ref: string | null;
  crm_contacto_ref: string | null;
  crm_config: Record<string, unknown>;
  crm_con_credencial: boolean;
  tema: TemaAdmin;
  cuentas: CuentaAdmin[];
  usuarios: UsuarioAdmin[];
  competidores: CompetidorAdmin[];
}

export interface Catalogos {
  plataformas: Array<{ codigo: string; nombre: string }>;
  plantillas: Array<{ id: number; nombre: string; descripcion: string | null }>;
  sectores: string[];
}

export interface Captura {
  id: number;
  conector: string;
  cuenta_id: number | null;
  cliente: string | null;
  nombre_cuenta: string | null;
  estado: string;
  filas_escritas: number;
  error_detalle: string | null;
  iniciado_en: string;
  finalizado_en: string | null;
}

export interface ActivoConexion {
  plataforma: string;
  id_externo: string;
  nombre: string;
  extra?: Record<string, unknown>;
}

export interface Conexion {
  id: number;
  cliente_id: number;
  proveedor: "meta" | "google" | "linkedin";
  creado_por: string;
  activos: ActivoConexion[];
  estado: "pendiente" | "activada";
  creado_en: string;
}

export interface EmpresaCrm { id: string; nombre: string | null; contactos: Array<{ id: string; nombre: string | null; email: string | null }> }
export interface EvaluacionCrm {
  cliente: string; crm: string; ejecutado: boolean; omitidos: string[];
  candidatos: Array<{ codigo: string; tipo: string; titulo: string; evidencia: string; valor: number | null; prioridad: string }>;
  disparados: Array<{ codigo: string; titulo: string; objeto_ref: string | null; error: string | null; url: string | null }>;
}
export interface DisparoCrm {
  id: number; cliente_id: number | null; cliente: string | null; crm_proveedor: string | null; codigo: string;
  titulo: string | null; contexto: Record<string, unknown>; crm_objeto_ref: string | null; error: string | null; disparado_en: string;
}

export interface CatalogoMetrica {
  plataforma: string; metrica_nativa: string; factor: number | null; codigo: string; nombre_es: string; unidad: string;
  agregacion: string; es_acumulada: boolean; categoria: string | null; desde: string | null; hasta: string | null; cuentas: number | null;
}
export interface CatalogoPlataforma {
  codigo: string; nombre: string;
  metricas: CatalogoMetrica[];
  dimensiones: Array<{ dimension: string; metricas: string[]; desde: string; hasta: string; valores: number }>;
  publicaciones: Array<{ codigo: string; nombre_es: string; unidad: string; publicaciones: number }>;
  cuentas: Array<{ id: number; nombre_cuenta: string | null; id_externo: string; cliente_id: number; cliente: string; activo: boolean; desde: string | null; hasta: string | null; filas: number }>;
}
export interface ConsultaDatos {
  cuentas: number[]; metricas: string[]; desde: string; hasta: string; granularidad: "dia" | "semana" | "mes" | "total"; dimension: string | null; limite?: number;
}
export interface ResultadoDatos { columnas: string[]; filas: Array<Record<string, string | number | null>>; truncado: boolean }

export interface BloqueEditor { id: number; tipo: string; orden: number; config: Record<string, unknown>; override: Record<string, unknown>; oculto: boolean }
export interface PaginaEditor { id: number; plataforma: string | null; slug: string; titulo: string; cuentas: number; bloques: BloqueEditor[] }
export interface EnvioReporte { periodo: string; destinatarios: string[]; automatico: boolean; estado: string; error: string | null; enviado_en: string }
export interface EstructuraReporte { instancia_id: number; slug: string; paginas: PaginaEditor[]; envios: EnvioReporte[] }
export interface ResultadoInvitacion { url: string; resultados: Array<{ email: string; estado: string; detalle: string | null }> }

export interface PublicacionGenoma { id: number; permalink: string | null; tipo: string | null; publicado_en: string; caption: string | null; interacciones: number | null }
export interface HallazgoGenoma { plataforma: string; direccion: "funciona" | "no_funciona"; estado: "indicio" | "patron"; texto: string; publicaciones: PublicacionGenoma[] }
export interface InformeGenoma { mes: string; ideas: string[]; fuente: "ia" | "reglas"; con_revision: boolean; analizadas: number; generado_en: string; hallazgos: HallazgoGenoma[] }
export interface EtiquetasGenoma { tema: string; tono: string; tiene_rostro: boolean; tiene_texto_img: boolean; tipo_cta: string }
export interface MarcaGenoma { id: number; nombre: string; activo: boolean; visible_cliente: boolean; publicaciones: number; clasificadas: number; revisadas: number; informe_en: string | null }
export interface RevisionGenoma {
  siguiente: { id: number; caption: string | null; permalink: string | null; tipo: string | null; plataforma: string; publicado_en: string; thumbnail_url: string | null } | null;
  revisadas: number; meta: number; acuerdos: Partial<Record<keyof EtiquetasGenoma, number>>; acuerdo_minimo: number;
}

export interface GastoCliente { id: number | null; nombre: string; activo: boolean; ia: number; llamadas_ia: number; ia_sin_costo: number; apify: number; fijos: number; total: number }
export interface ServicioFijo { id: number; nombre: string; costo_mensual_usd: number; desde: string; hasta: string | null }
export interface AvanceMeta {
  id: number; plataforma: string; metrica: string; nombre: string; unidad: string; agregacion: string;
  valor: number; acumulado: number; avance: number; proyeccion: number | null; corte: string | null;
  estado: "cumplida" | "no_cumplida" | "en_riesgo" | "en_camino" | "pronto" | "sin_proyeccion";
}
export interface MetasDeCliente {
  metas: AvanceMeta[]; opciones: Array<{ plataforma: string; metrica: string; nombre: string; unidad: string }>;
}
export interface LlaveApi {
  id: number; nombre: string; prefijo: string; permisos: string[]; creada_por: string; creada_en: string; vence_en: string;
  ultimo_uso: string | null; revocada_por: string | null; revocada_en: string | null;
  estado: "activa" | "suspendida" | "vencida" | "revocada";
}
export interface NotaCliente {
  id: number; mes: string | null; plataforma: string | null; texto: string; origen: string; creada_por: string; creada_en: string;
}
export interface PropuestaEnvio {
  id: number; cliente_id: number; cliente: string; periodo: string; motivo: string; persona: string; llave: string; creada_en: string; vence_en: string;
  slug: string | null; destinatarios: string[]; ultimo_envio: string | null; envio_incierto: string | null;
}
export interface ResultadoPropuesta { estado: "enviado" | "no_enviado" | "incierto"; destinatarios: string[]; mensaje: string | null }
export interface CambioDeAgente { id: number; creada_en: string; accion: string; persona: string; llave: string | null; resumen: string | null }
export interface LlavesDeCliente { llaves: LlaveApi[]; bloqueo: string | null }
export interface GastosMes {
  clientes: GastoCliente[]; servicios: ServicioFijo[]; totales: { ia: number; apify: number; fijos: number; total: number };
  ia_por_tarea: Array<{ tarea: string; modelo: string; llamadas: number; tokens_entrada: number; tokens_salida: number; costo: number | null }>;
  modelos: Record<string, string>; apify_configurado: boolean;
}

export type Sentimiento = "positivo" | "neutro" | "negativo";
export type TemaComentario = "queja" | "pregunta" | "elogio" | "spam" | "otro";
export interface EtiquetasComentario { sentimiento: Sentimiento; tema: TemaComentario; requiere_respuesta: boolean }
export interface FichaComentario { id: number; texto: string; publicado_en: string; plataforma: string; permalink: string | null; publicacion: string | null }
export type ComentarioPendiente = FichaComentario & EtiquetasComentario;
export interface MarcaComentarios { id: number; nombre: string; activo: boolean; visible_cliente: boolean; comentarios: number; clasificados: number; revisados: number; pendientes: number }
export interface RevisionComentarios { siguiente: FichaComentario | null; revisados: number; meta: number; acuerdos: Partial<Record<keyof EtiquetasComentario, number>>; acuerdo_minimo: number }
export interface InformeComentarios {
  total: number; minimo: number; spam: number;
  sentimientos: Array<{ sentimiento: Sentimiento; n: number; porcentaje: number }>;
  temas: Array<{ tema: TemaComentario; n: number }>;
  ejemplos: Array<{ sentimiento: Sentimiento; texto: string; publicado_en: string; permalink: string | null }>;
}
