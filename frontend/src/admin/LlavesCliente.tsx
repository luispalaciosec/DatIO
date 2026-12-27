import { useCallback, useEffect, useRef, useState } from "react";
import { api, ErrorApi } from "../lib/api";
import type { CambioDeAgente, LlaveApi, LlavesDeCliente } from "../lib/tipos";

const FALTA_NOMBRE = "Escribe un nombre para reconocer la llave.";
const PERMISOS: Array<[string, string]> = [
  ["read:metricas", "Métricas"], ["read:reporte", "Reporte"], ["read:alertas", "Alertas"], ["read:competencia", "Competencia"],
];
const PERMISOS_ESCRITURA: Array<[string, string]> = [
  ["write:alertas", "Alertas"], ["write:notas", "Notas internas"], ["write:competencia", "Competidores"], ["write:propuestas", "Proponer envíos"],
];
const NOMBRE_PERMISO = Object.fromEntries([...PERMISOS, ...PERMISOS_ESCRITURA]);
const NOMBRE_ACCION: Record<string, string> = { create_alert: "Alerta creada", add_report_note: "Nota agregada", add_competitor: "Competidor agregado", propose_report_send: "Envío propuesto", approve_report_send: "Envío aprobado", reject_report_send: "Envío rechazado", send_report: "Reporte enviado", send_report_failed: "El reporte no salió", send_report_unconfirmed: "Envío sin confirmar" };

/** «Lee: Métricas · Escribe: Alertas», sin la parte que no tenga. */
function alcance(permisos: string[]): string {
  return ([["Lee", "read:"], ["Escribe", "write:"]] as const)
    .map(([verbo, prefijo]) => [verbo, permisos.filter((p) => p.startsWith(prefijo)).map((p) => NOMBRE_PERMISO[p] ?? p).join(", ")])
    .filter(([, lista]) => lista).map((par) => par.join(": ")).join(" · ");
}
const ESTADO = { activa: "Activa", suspendida: "Suspendida", vencida: "Vencida", revocada: "Revocada" };

const fecha = (iso: string) => new Date(iso).toLocaleDateString("es-EC", { day: "numeric", month: "short", year: "numeric" });

function detalle(l: LlaveApi): string {
  if (l.estado === "revocada") return `Revocada el ${fecha(l.revocada_en!)} por ${l.revocada_por}`;
  if (l.estado === "suspendida") return "No funciona: el cliente está inactivo o no admite llaves, o quien la creó ya no está en el equipo.";
  const uso = l.ultimo_uso ? `Último uso: ${fecha(l.ultimo_uso)}` : "Sin usar todavía";
  return `${uso} · ${l.estado === "vencida" ? "Venció" : "Vence"} el ${fecha(l.vence_en)}`;
}

/** La llave recién creada. Solo vive en memoria: al cerrar o cambiar de pestaña no se puede recuperar. */
function LlaveNueva({ llave, alCerrar }: { llave: string; alCerrar: () => void }) {
  const campo = useRef<HTMLInputElement>(null);
  const [copia, setCopia] = useState<{ ok: boolean; vez: number } | null>(null);
  useEffect(() => { campo.current?.focus(); campo.current?.select(); }, []);
  useEffect(() => {
    if (!copia?.ok) return;
    const t = setTimeout(() => setCopia(null), 4000);
    return () => clearTimeout(t);
  }, [copia]);

  async function copiar() {
    let ok = true;
    try { await navigator.clipboard.writeText(llave); } catch { ok = false; campo.current?.focus(); campo.current?.select(); }
    setCopia((c) => ({ ok, vez: (c?.vez ?? 0) + 1 }));
  }

  return (
    <section className="tarjeta formulario llave-nueva" aria-labelledby="llave-titulo">
      <h3 id="llave-titulo">Guarda esta llave ahora</h3>
      <p className="sutil" id="llave-cuidado">No se volverá a mostrar: si cambias de pestaña o recargas, se pierde. Si eso pasa, revócala y crea otra. No la envíes por chat ni por correo.</p>
      <label>Llave nueva<input ref={campo} readOnly value={llave} aria-describedby="llave-cuidado" spellCheck={false} autoComplete="off" onFocus={(e) => e.target.select()} /></label>
      <div className="llave-copiar">
        <button type="button" className="boton-pdf" onClick={copiar}>Copiar llave</button>
        <button type="button" className="boton-secundario" onClick={alCerrar}>Ya la guardé</button>
        {/* El espacio duro alterna para que un lector de pantalla repita el mismo aviso. */}
        <span role="status" className={copia && !copia.ok ? "aviso" : "aviso-ok"}>{copia && `${copia.ok ? "Copiada" : "No se pudo copiar. La llave quedó seleccionada: cópiala a mano."}${copia.vez % 2 ? "" : "\u00A0"}`}</span>
      </div>
    </section>
  );
}

/** Lo último que escribieron los agentes en este cliente. */
function Cambios({ clienteId }: { clienteId: number }) {
  const [cambios, setCambios] = useState<CambioDeAgente[] | null>(null);
  const [fallo, setFallo] = useState(false);
  useEffect(() => { api.admin.cambios(clienteId).then(setCambios).catch(() => setFallo(true)); }, [clienteId]);
  if (fallo) return <p className="aviso" role="alert">No se pudo leer el registro de cambios. Recarga la página para intentarlo de nuevo.</p>;
  if (!cambios?.length) return null;
  return (
    <section className="llaves-cambios">
      <h3 id="cambios-titulo">Últimos cambios hechos con las llaves</h3>
      <ul className="tarjeta gastos-lista" aria-labelledby="cambios-titulo">
        {cambios.map((c) => (
          <li key={c.id}>
            <span>
              <strong>{NOMBRE_ACCION[c.accion] ?? c.accion}</strong>
              {c.resumen && <span className="nota-texto">{c.resumen}</span>}
              <small>{new Date(c.creada_en).toLocaleString("es-EC", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}{c.llave && ` · Llave «${c.llave}»`}, de {c.persona}</small>
            </span>
          </li>
        ))}
      </ul>
      {cambios.length >= 20 && <p className="sutil">Se muestran los 20 más recientes.</p>}
    </section>
  );
}

// Llaves con las que un programa (Claude, n8n) lee o escribe datos de este cliente. Solo equipo.
export function LlavesCliente({ clienteId }: { clienteId: number }) {
  const [datos, setDatos] = useState<LlavesDeCliente | null>(null);
  const [nueva, setNueva] = useState<string | null>(null);
  const [error, setError] = useState<{ donde: "lista" | "crear"; texto: string } | null>(null);
  const [aviso, setAviso] = useState("");
  const [ocupado, setOcupado] = useState(false);
  const estado = useRef<HTMLParagraphElement>(null);

  const cargar = useCallback(() => api.admin.llaves(clienteId).then(setDatos)
    .catch((e: ErrorApi) => setError({ donde: "lista", texto: e.message })), [clienteId]);
  useEffect(() => { cargar(); }, [cargar]);

  const errorEn = (donde: "lista" | "crear") => error?.donde === donde ? <p className="aviso" role="alert" id={`llave-error-${donde}`}>{error.texto}</p> : null;
  if (!datos) return error ? errorEn("lista") : <div className="bloque-cargando" />;

  async function crear(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    const campos = new FormData(form);
    const nombre = String(campos.get("nombre")).trim();
    const permisos = campos.getAll("permiso").map(String);
    setAviso("");
    if (!nombre) { (form.elements.namedItem("nombre") as HTMLInputElement).focus(); return setError({ donde: "crear", texto: FALTA_NOMBRE }); }
    if (!permisos.length) return setError({ donde: "crear", texto: "Marca al menos un permiso." });
    setError(null); setOcupado(true);
    try {
      const { llave } = await api.admin.llaveCrear(clienteId, { nombre, permisos });
      setNueva(llave); form.reset(); await cargar();
    } catch (err) { await cargar(); setError({ donde: "crear", texto: (err as ErrorApi).message }); } finally { setOcupado(false); }
  }

  async function revocar(l: LlaveApi) {
    if (!window.confirm(`¿Revocar la llave «${l.nombre}»? Lo que la use dejará de funcionar de inmediato. No se puede deshacer.`)) return;
    setError(null); setAviso(""); setOcupado(true);
    try {
      await api.admin.llaveRevocar(clienteId, l.id);
      await cargar(); setAviso("Llave revocada."); estado.current?.focus();
    } catch (err) { await cargar(); setError({ donde: "lista", texto: (err as ErrorApi).message }); } finally { setOcupado(false); }
  }

  return (
    <div className="llaves">
      {errorEn("lista")}
      <p role="status" className="genoma-aviso" ref={estado} tabIndex={-1}>{aviso}</p>
      {nueva && <LlaveNueva key={nueva} llave={nueva} alCerrar={() => { setNueva(null); setAviso("Listo. La llave ya no se muestra."); estado.current?.focus(); }} />}
      <div className="gastos-columnas">
        {datos.llaves.length === 0 ? <div className="vacio">Este cliente no tiene llaves.</div> : (
          <ul className="tarjeta gastos-lista" aria-label="Llaves del cliente">
            {datos.llaves.map((l) => (
              <li key={l.id}>
                <span>
                  <strong>{l.nombre}</strong> <code>{l.prefijo}…</code>
                  <small>{alcance(l.permisos)} · Creada por {l.creada_por}</small>
                  <small>{detalle(l)}</small>
                </span>
                <span className={`estado ${l.estado === "activa" ? "estado-ok" : ""}`}>{ESTADO[l.estado]}</span>
                {l.estado !== "revocada" && <button type="button" className="boton-secundario" disabled={ocupado} aria-label={`Revocar la llave ${l.nombre}`} onClick={() => revocar(l)}>Revocar</button>}
              </li>
            ))}
          </ul>
        )}
        {nueva ? <p className="tarjeta sutil">Guarda la llave nueva antes de crear otra.</p> : datos.bloqueo ? <p className="tarjeta sutil">{datos.bloqueo}</p> : (
          <form className="tarjeta formulario" onSubmit={crear} noValidate>
            <h3>Crear llave</h3>
            <label>Nombre<input name="nombre" maxLength={60} required autoComplete="off" placeholder="Claude del equipo" {...(error?.texto === FALTA_NOMBRE ? { "aria-invalid": true, "aria-describedby": "llave-error-crear" } : {})} /></label>
            <fieldset>
              <legend>Qué puede leer</legend>
              {PERMISOS.map(([codigo, nombre]) => (
                <label className="fila" key={codigo}><input type="checkbox" name="permiso" value={codigo} defaultChecked={codigo === "read:metricas"} /> {nombre}</label>
              ))}
            </fieldset>
            <fieldset aria-describedby="llave-escritura">
              <legend>Qué puede escribir</legend>
              {PERMISOS_ESCRITURA.map(([codigo, nombre]) => (
                <label className="fila" key={codigo}><input type="checkbox" name="permiso" value={codigo} /> {nombre}</label>
              ))}
              <p className="sutil" id="llave-escritura">Solo puede agregar: no edita ni borra lo que ya existe. Cada cambio queda registrado aquí. Los competidores también salen en el reporte del cliente y suman costo de captura. Un envío propuesto no sale hasta que alguien del equipo lo aprueba en «Alertas».</p>
            </fieldset>
            <button className="boton-pdf" disabled={ocupado}>Crear llave</button>
            {errorEn("crear")}
            <p className="sutil">Sirve solo para este cliente y vence en 12 meses. Úsala con programas de confianza: quien la tenga podrá hacer todo lo que marques aquí.</p>
          </form>
        )}
      </div>
      <Cambios clienteId={clienteId} />
    </div>
  );
}
