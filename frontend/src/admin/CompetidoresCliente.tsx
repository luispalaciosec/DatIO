import { useEffect, useRef, useState } from "react";
import { api, ErrorApi } from "../lib/api";
import type { ClienteDetalle, CompetidorAdmin } from "../lib/tipos";

type TextoAviso = string | { error: string } | null;

function Aviso({ texto }: { texto: TextoAviso }) {
  if (!texto) return null;
  if (typeof texto === "string") return <div className="aviso-ok" role="status">{texto}</div>;
  return <div className="aviso" role="alert">{texto.error}</div>;
}

const REDES_COMPETENCIA = [["meta_ig", "Instagram"], ["meta_fb", "Facebook"], ["tiktok", "TikTok"], ["linkedin", "LinkedIn"], ["youtube", "YouTube"]] as const;
const EJEMPLO_HANDLE: Record<string, string> = {
  meta_ig: "@bancoguayaquil", meta_fb: "BancoGuayaquil o URL de la página", tiktok: "@bancoguayaquil",
  linkedin: "URL de la página", youtube: "@canal o URL",
};
const clave = (nombre: string) => nombre.trim().toLowerCase();
const nombreRed = (red: string) => REDES_COMPETENCIA.find(([r]) => r === red)?.[1] ?? red;
/** "2026-12-24" → "24/12/2026", sin pasar por la zona horaria. */
const fechaCorta = (iso: string) => iso.slice(0, 10).split("-").reverse().join("/");

function textoEstado(c: CompetidorAdmin, red: string): string {
  const dato = c.fallo_motivo === "no_existe" ? "Este perfil no existe." : "No devolvió datos: puede estar mal escrito, ser privado o haberse borrado.";
  switch (c.estado_radar) {
    case "sin_soporte": return `${red} todavía no se captura`;
    case "pausado": return `${dato} Si está bien escrito, guárdalo igual para reintentar.`;
    case "fallo": return `${dato} Se reintenta mañana.`;
    case "pendiente": return "Sin capturar todavía";
    case "sin_servicio": return `${c.fallo_motivo === "sin_credito" ? "Se acabó el crédito de Apify." : "Apify no respondió bien."} Se reintenta mañana.`;
    default: return `Capturado el ${fechaCorta(c.ultimo_snapshot ?? "")}`;
  }
}

const TONO: Partial<Record<CompetidorAdmin["estado_radar"], string>> = { pausado: "mal", fallo: "atencion", sin_servicio: "atencion" };

/** Un perfil del competidor en una red: usuario, estado en el radar y corrección en el sitio. */
function Perfil({ competidor: c, red, alCorregir, alQuitar }: { competidor: CompetidorAdmin; red: string; alCorregir: () => void; alQuitar: () => void }) {
  const [editando, setEditando] = useState(false);
  const [handle, setHandle] = useState(c.handle);
  const [error, setError] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const campo = useRef<HTMLInputElement>(null);
  const boton = useRef<HTMLButtonElement>(null);
  const cerrado = useRef(false);
  useEffect(() => {
    if (editando) { campo.current?.focus(); campo.current?.select(); }
    else if (cerrado.current) boton.current?.focus();
  }, [editando]);

  function cerrar() { cerrado.current = true; setEditando(false); setError(null); }
  async function guardar(e: React.FormEvent) {
    e.preventDefault();
    if (!handle.trim()) { setError("Escribe el usuario."); campo.current?.focus(); return; }
    setOcupado(true);
    try { await api.admin.editarCompetidor(c.id, { handle: handle.trim() }); cerrar(); alCorregir(); }
    catch (err) { setError((err as ErrorApi).message); campo.current?.focus(); }
    finally { setOcupado(false); }
  }

  if (editando) {
    return (
      <form className="perfil-corregir" onSubmit={guardar} noValidate>
        <label htmlFor={`perfil-${c.id}`}>Usuario de {c.nombre} en {red}</label>
        <input ref={campo} id={`perfil-${c.id}`} name="handle" value={handle} maxLength={200} required
          autoComplete="off" autoCorrect="off" autoCapitalize="none" spellCheck={false} enterKeyHint="done"
          placeholder={EJEMPLO_HANDLE[c.plataforma]} aria-invalid={error !== null} aria-describedby={error ? `perfil-${c.id}-error` : undefined}
          onChange={(e) => { setHandle(e.target.value); setError(null); }} onKeyDown={(e) => { if (e.key === "Escape") cerrar(); }} />
        {error && <p className="aviso" role="alert" id={`perfil-${c.id}-error`}>{error}</p>}
        <div className="perfil-acciones">
          <button type="submit" className="boton-pdf" disabled={ocupado}>{ocupado ? "Guardando…" : "Guardar"}</button>
          <button type="button" className="boton-secundario" onClick={cerrar}>Cancelar</button>
        </div>
      </form>
    );
  }
  return (
    <>
      <code>{c.handle}</code>
      <p className={`perfil-estado ${TONO[c.estado_radar] ?? ""}`}>{textoEstado(c, red)}</p>
      <div className="perfil-acciones">
        <button ref={boton} type="button" className="enlace" aria-label={`Corregir el ${red} de ${c.nombre}`} onClick={() => { setHandle(c.handle); setEditando(true); }}>Corregir</button>
        <button type="button" className="enlace peligro" aria-label={`Quitar el ${red} de ${c.nombre}`} onClick={alQuitar}>Quitar</button>
      </div>
    </>
  );
}

export function CompetidoresCliente({ cliente, alGuardar }: { cliente: ClienteDetalle; alGuardar: () => void }) {
  const [nombre, setNombre] = useState("");
  const [handles, setHandles] = useState<Record<string, string>>({});
  const [aviso, setAviso] = useState<TextoAviso>(null);
  const [avisoTabla, setAvisoTabla] = useState<TextoAviso>(null);
  const [ocupado, setOcupado] = useState(false);

  // Matriz competidor × red: deja a la vista en qué redes falta cada uno.
  const filas = new Map<string, { nombre: string; redes: Map<string, (typeof cliente.competidores)[number]> }>();
  for (const c of cliente.competidores) {
    const f = filas.get(clave(c.nombre)) ?? { nombre: c.nombre, redes: new Map() };
    f.redes.set(c.plataforma, c);
    filas.set(clave(c.nombre), f);
  }
  const porRed = (red: string) => cliente.competidores.filter((c) => c.plataforma === red).length;
  const redesUsadas = REDES_COMPETENCIA.filter(([r]) => porRed(r) > 0 || r === "meta_ig" || r === "meta_fb");

  function editar(n: string) {
    setNombre(n);
    const f = filas.get(clave(n));
    // Solo se precargan los usuarios si el nombre es de un competidor ya cargado.
    if (f) setHandles(Object.fromEntries(REDES_COMPETENCIA.map(([r]) => [r, f.redes.get(r)?.handle ?? ""])));
  }

  async function agregar(e: React.FormEvent) {
    e.preventDefault();
    const existentes = filas.get(clave(nombre))?.redes;
    const nuevos = REDES_COMPETENCIA.filter(([r]) => (handles[r] ?? "").trim() && !existentes?.has(r));
    if (!nuevos.length) { setAviso({ error: "Escribe el usuario en al menos una red donde aún no esté." }); return; }
    setOcupado(true);
    const fallos: string[] = []; const ok: string[] = [];
    for (const [r, n] of nuevos) {
      try {
        await api.admin.crearCompetidor(cliente.id, { plataforma: r, nombre: nombre.trim(), handle: handles[r].trim(), orden: porRed(r) });
        ok.push(n);
      } catch (err) { fallos.push(`${n}: ${(err as ErrorApi).message}`); }
    }
    setOcupado(false);
    if (fallos.length) setAviso({ error: `${ok.length ? `Agregado en ${ok.join(", ")}. ` : ""}No se pudo en ${fallos.join(" · ")}` });
    else { setAviso(`${nombre.trim()} agregado en ${ok.join(", ")}. Instagram, Facebook y TikTok entran en la próxima captura del radar.`); setNombre(""); setHandles({}); }
    alGuardar();
  }
  async function quitar(c: CompetidorAdmin) {
    if (!window.confirm(`¿Quitar el ${nombreRed(c.plataforma)} de ${c.nombre}? Se borra también su historial en el radar.`)) return;
    setAvisoTabla(null);
    try { await api.admin.borrarCompetidor(c.id); setAvisoTabla(`${nombreRed(c.plataforma)} de ${c.nombre} quitado.`); alGuardar(); }
    catch (err) { setAvisoTabla({ error: `No se pudo quitar. ${(err as ErrorApi).message}` }); }
  }
  function corregido(c: CompetidorAdmin) {
    const red = nombreRed(c.plataforma);
    const fallaba = c.estado_radar === "pausado" || c.estado_radar === "fallo";
    const sigue = c.estado_radar === "sin_soporte" ? `${red} todavía no se captura.`
      : `${fallaba ? "Se" : "Si cambiaste el usuario, se"} consulta en la próxima captura, a las 6:00.`;
    setAvisoTabla(`${red} de ${c.nombre} guardado. ${sigue}`);
    alGuardar();
  }
  const porCorregir = cliente.competidores.filter((c) => c.estado_radar === "pausado").map((c) => `${nombreRed(c.plataforma)} de ${c.nombre}`);

  return (
    <div className="grid competidores-admin">
      <div className="bloque" style={{ "--ancho": 7 } as React.CSSProperties}>
        {porCorregir.length > 0 && (
          <p className="radar-resumen">Por corregir: {new Intl.ListFormat("es").format(porCorregir)}. El radar no los consulta mientras tanto, porque cada intento se paga aunque falle.</p>
        )}
        <Aviso texto={avisoTabla} />
        {filas.size === 0 ? <div className="vacio">Sin competidores todavía. Se recomiendan entre 4 y 6, en cada red donde estén.</div> : (
          <div className="tabla-scroll">
            <table className="publicaciones tarjeta matriz-competidores">
              <thead><tr><th>Competidor</th>{redesUsadas.map(([r, n]) => <th key={r}>{n} <span className="sutil">({porRed(r)})</span></th>)}</tr></thead>
              <tbody>{[...filas.values()].map((f) => (
                <tr key={f.nombre}>
                  <td><button type="button" className="enlace" onClick={() => editar(f.nombre)} title="Completar sus redes">{f.nombre}</button></td>
                  {redesUsadas.map(([r]) => {
                    const c = f.redes.get(r);
                    return c ? (
                      <td key={r} className={c.estado_radar === "pausado" ? "con-fallo" : undefined}>
                        <Perfil competidor={c} red={nombreRed(r)} alQuitar={() => quitar(c)}
                          alCorregir={() => corregido(c)} />
                      </td>
                    ) : <td key={r} className="falta"><button type="button" className="enlace" onClick={() => editar(f.nombre)}>+ agregar</button></td>;
                  })}
                </tr>))}</tbody>
            </table>
          </div>
        )}
        {filas.size > 0 && <p className="sutil">El benchmark de cada red solo compara a los competidores cargados en esa red. Las celdas «+ agregar» son redes donde ese competidor todavía no entra al radar.</p>}
      </div>
      <form className="bloque tarjeta formulario" style={{ "--ancho": 5 } as React.CSSProperties} onSubmit={agregar}>
        <h3>Agregar competidor</h3>
        <label>Nombre<input required value={nombre} onChange={(e) => editar(e.target.value)} placeholder="Banco Guayaquil" list="competidores-existentes" /></label>
        <datalist id="competidores-existentes">{[...filas.values()].map((f) => <option key={f.nombre} value={f.nombre} />)}</datalist>
        <p className="sutil">Llena el usuario en cada red donde esté. Se crea uno por red.</p>
        {REDES_COMPETENCIA.map(([r, n]) => {
          const ya = filas.get(clave(nombre))?.redes.has(r);
          return (
            <label key={r}>{n}{ya && <span className="sutil"> · ya está</span>}
              <input value={handles[r] ?? ""} disabled={ya} onChange={(e) => setHandles({ ...handles, [r]: e.target.value })} placeholder={EJEMPLO_HANDLE[r]} />
            </label>
          );
        })}
        <p className="sutil">El radar captura cada semana seguidores y publicaciones con Apify. Costo aproximado: unos centavos por perfil y semana. LinkedIn y YouTube se pueden cargar, pero todavía no se capturan.</p>
        <button className="boton-pdf" type="submit" disabled={ocupado}>{ocupado ? "Agregando…" : "Agregar"}</button><Aviso texto={aviso} />
      </form>
    </div>
  );
}
