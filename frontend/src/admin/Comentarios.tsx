import { useCallback, useEffect, useRef, useState } from "react";
import { SENTIMIENTO } from "../bloques/Comentarios";
import { api, ErrorApi } from "../lib/api";
import type { ComentarioPendiente, EtiquetasComentario, FichaComentario, MarcaComentarios, RevisionComentarios } from "../lib/tipos";

const RED: Record<string, string> = { meta_ig: "Instagram", meta_fb: "Facebook" };
type Vista = "responder" | "revisar";
type Clave = keyof EtiquetasComentario;
const PREGUNTAS: Array<{ clave: Clave; nombre: string; ayuda: string; opciones: Array<[string, string]> }> = [
  { clave: "sentimiento", nombre: "Sentimiento", ayuda: "Lo que la persona siente hacia la marca", opciones: [["positivo", "Positivo"], ["neutro", "Neutro"], ["negativo", "Negativo"]] },
  { clave: "tema", nombre: "Tema", ayuda: "Otro incluye etiquetar amigos o participar en un sorteo", opciones: [["queja", "Queja"], ["pregunta", "Pregunta"], ["elogio", "Elogio"], ["spam", "Spam"], ["otro", "Otro"]] },
  { clave: "requiere_respuesta", nombre: "¿Necesita respuesta?", ayuda: "La persona espera algo de la marca", opciones: [["true", "Sí, responder"], ["false", "No hace falta"]] },
];
const nombreDe = (clave: Clave, valor: unknown) => PREGUNTAS.find((p) => p.clave === clave)!.opciones.find(([v]) => v === String(valor))?.[1] ?? String(valor);
const SIN_CLASIFICAR = "Todavía no hay comentarios clasificados. La captura los lee cada noche.";
const fecha = (iso: string) => new Date(iso).toLocaleDateString("es-EC", { day: "numeric", month: "short", year: "numeric" });

function leer(form: HTMLFormElement): EtiquetasComentario | null {
  const d = new FormData(form);
  if (PREGUNTAS.some((p) => !d.get(p.clave))) return null;
  return { sentimiento: d.get("sentimiento"), tema: d.get("tema"), requiere_respuesta: d.get("requiere_respuesta") === "true" } as EtiquetasComentario;
}

function Preguntas({ actual }: { actual?: EtiquetasComentario }) {
  return <>{PREGUNTAS.map((p) => (
    <fieldset key={p.clave}>
      <legend>{p.nombre}<span>{p.ayuda}</span></legend>
      {p.opciones.map(([valor, nombre]) => (
        <label key={valor}><input type="radio" name={p.clave} value={valor} required defaultChecked={actual && String(actual[p.clave]) === valor} />{nombre}</label>
      ))}
    </fieldset>
  ))}</>;
}

function Ficha({ c }: { c: FichaComentario }) {
  return (
    <div className="comentario-ficha">
      <p>{c.texto}</p>
      <small>
        {RED[c.plataforma] ?? c.plataforma} · {fecha(c.publicado_en)}
        {c.publicacion && <> · en «{c.publicacion.length > 70 ? `${c.publicacion.slice(0, 70).trimEnd()}…` : c.publicacion}»</>}
      </small>
    </div>
  );
}

// Comentarios de Facebook e Instagram: qué responder y revisión a mano de la IA. Solo equipo.
export function Comentarios() {
  const [marcas, setMarcas] = useState<MarcaComentarios[] | null>(null);
  const [meta, setMeta] = useState(50);
  const [elegida, setElegida] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const [vista, setVista] = useState<Vista>("responder"); // una a la vez: la lista muestra lo que dijo la IA
  const [ir, setIr] = useState(0); // cada clic en un botón de la fila lleva a su sección

  const cargar = useCallback(() => api.admin.comentarios().then((r) => {
    setMarcas(r.marcas);
    setMeta(r.meta_revision);
    setElegida((id) => id ?? r.marcas.find((m) => m.activo)?.id ?? null);
  }).catch((e: ErrorApi) => setError(e.message)), []);
  useEffect(() => { cargar(); }, [cargar]);

  async function configurar(m: MarcaComentarios, cambios: { activo?: boolean; visible_cliente?: boolean }) {
    setError(null);
    setOcupado(true);
    try { await api.admin.comentariosConfigurar(m.id, cambios); if (cambios.activo) setElegida(m.id); await cargar(); } catch (e) { setError((e as ErrorApi).message); } finally { setOcupado(false); }
  }

  const marca = marcas?.find((m) => m.id === elegida && m.activo);
  return (
    <div className="admin-cuerpo comentarios-admin">
      <div className="encabezado"><h1>Comentarios<small>Qué dice la gente en Facebook e Instagram y a quién hay que responder</small></h1></div>
      {error && <p className="aviso" role="alert">{error}</p>}
      {!marcas ? (!error && <div className="bloque-cargando" />) : marcas.length === 0 ? (
        <div className="vacio">Ninguna marca tiene Facebook o Instagram conectado.</div>
      ) : (
        <div className="tarjeta tabla-scroll">
          <table className="publicaciones">
            <thead><tr><th>Marca</th><th>Analizar</th><th>Visible para el cliente</th><th className="num">Por responder</th><th className="num">Clasificados</th><th className="num">Revisados</th><th></th></tr></thead>
            <tbody>
              {marcas.map((m) => (
                <tr key={m.id}>
                  <td><strong>{m.nombre}</strong></td>
                  <td><input type="checkbox" aria-label={`Analizar: ${m.nombre}`} checked={m.activo} disabled={ocupado} onChange={(e) => configurar(m, { activo: e.target.checked })} /></td>
                  <td><input type="checkbox" aria-label={`Visible para el cliente: ${m.nombre}`} checked={m.visible_cliente} disabled={ocupado || !m.activo} onChange={(e) => configurar(m, { visible_cliente: e.target.checked })} /></td>
                  <td className="num">{m.pendientes}</td>
                  <td className="num">{m.clasificados} de {m.comentarios}</td>
                  <td className="num">{m.revisados} de {meta}</td>
                  <td className="genoma-acciones">{m.activo && ([["responder", "Responder"], ["revisar", "Revisar a la IA"]] as Array<[Vista, string]>).map(([v, nombre]) => (
                    <button key={v} type="button" className="boton-secundario" aria-pressed={m.id === elegida && v === vista} aria-label={`${nombre}: ${m.nombre}`} onClick={() => { setElegida(m.id); setVista(v); setIr((n) => n + 1); }}>{nombre}</button>
                  ))}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {marca && vista === "responder" && <Pendientes key={marca.id} marca={marca} alGuardar={cargar} ir={ir} />}
      {marca && vista === "revisar" && <Revision key={marca.id} marca={marca} alGuardar={cargar} ir={ir} />}
    </div>
  );
}

function Pendientes({ marca, alGuardar, ir }: { marca: MarcaComentarios; alGuardar: () => void; ir: number }) {
  const [datos, setDatos] = useState<{ total: number; comentarios: ComentarioPendiente[] } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const titulo = useRef<HTMLHeadingElement>(null);

  useEffect(() => { api.admin.comentariosPendientes(marca.id).then(setDatos).catch((e: ErrorApi) => setError(e.message)); }, [marca.id]);
  useEffect(() => { if (ir > 0) titulo.current?.focus(); }, [ir]);

  return (
    <section className="genoma-revision" aria-labelledby="pendientes-titulo">
      <h2 id="pendientes-titulo" ref={titulo} tabIndex={-1}>Por responder: {marca.nombre}</h2>
      <p className="sutil">De los últimos 30 días, primero los negativos. Si la marca ya contestó en la red, salen solos de la lista tras la captura nocturna.</p>
      {error && <p className="aviso" role="alert">{error}</p>}
      {!datos ? (!error && <div className="bloque-cargando" />) : datos.comentarios.length === 0 ? (
        <div className="vacio">{marca.clasificados === 0 ? SIN_CLASIFICAR : "No hay comentarios por responder."}</div>
      ) : (
        <>
          <ul className="tarjeta comentarios-lista">{datos.comentarios.map((c) => <Pendiente key={c.id} inicial={c} clienteId={marca.id} alGuardar={alGuardar} />)}</ul>
          {datos.total > datos.comentarios.length && <p className="sutil">Se muestran {datos.comentarios.length} de {datos.total}.</p>}
        </>
      )}
    </section>
  );
}

// Cada fila se resuelve en su sitio: la lista no se recarga ni pierde la posición de quien la recorre.
function Pendiente({ inicial, clienteId, alGuardar }: { inicial: ComentarioPendiente; clienteId: number; alGuardar: () => void }) {
  const [c, setC] = useState(inicial);
  const [estado, setEstado] = useState<"abierto" | "corrigiendo" | "atendido" | "descartado">("abierto");
  const [error, setError] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const foco = useRef<HTMLElement | null>(null);
  const enfocar = () => requestAnimationFrame(() => foco.current?.focus()); // el control pulsado ya no está
  const guardarRef = (e: HTMLElement | null) => { foco.current = e; };

  async function hacer(accion: () => Promise<unknown>, listo: () => void) {
    setError(null);
    setOcupado(true);
    try { await accion(); listo(); alGuardar(); enfocar(); } catch (e) { setError((e as ErrorApi).message); } finally { setOcupado(false); }
  }
  const atender = (atendido: boolean) => hacer(() => api.admin.comentariosAtender(clienteId, c.id, atendido), () => setEstado(atendido ? "atendido" : "abierto"));
  function corregir(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const mano = leer(e.currentTarget);
    if (mano) hacer(() => api.admin.comentariosEtiquetar(clienteId, c.id, mano, false), () => {
      setC({ ...c, ...mano });
      setEstado(mano.requiere_respuesta && mano.tema !== "spam" ? "abierto" : "descartado");
    });
  }

  const aviso = error && <p className="aviso" role="alert">{error}</p>;
  if (estado === "atendido") return <li><p className="comentarios-hecho">Marcado como atendido. <button ref={guardarRef} type="button" className="enlace" disabled={ocupado} onClick={() => atender(false)}>Deshacer</button></p>{aviso}</li>;
  if (estado === "descartado") return <li><p className="comentarios-hecho" ref={guardarRef} tabIndex={-1}>Corrección guardada. Ya no está por responder.</p></li>;
  return (
    <li>
      <Ficha c={c} />
      <span className={`estado ${c.sentimiento === "negativo" ? "estado-error" : c.sentimiento === "positivo" ? "estado-ok" : ""}`}>{SENTIMIENTO[c.sentimiento]} · {nombreDe("tema", c.tema)}</span>
      <div className="comentarios-botones">
        {c.permalink && <a className="boton-pdf" href={c.permalink} target="_blank" rel="noreferrer">Responder en la red</a>}
        <button type="button" className="boton-secundario" disabled={ocupado} onClick={() => atender(true)}>Ya está atendido</button>
        <button ref={guardarRef} type="button" className="boton-secundario" aria-expanded={estado === "corrigiendo"} onClick={() => { setError(null); setEstado(estado === "corrigiendo" ? "abierto" : "corrigiendo"); }}>Corregir a la IA</button>
      </div>
      {estado === "corrigiendo" && (
        <form className="genoma-preguntas" onSubmit={corregir}>
          <Preguntas actual={c} />
          <button className="boton-pdf" type="submit" disabled={ocupado}>Guardar corrección</button>
        </form>
      )}
      {aviso}
    </li>
  );
}

function Revision({ marca, alGuardar, ir }: { marca: MarcaComentarios; alGuardar: () => void; ir: number }) {
  const [revision, setRevision] = useState<RevisionComentarios | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [resultado, setResultado] = useState<string | null>(null);
  const [guardando, setGuardando] = useState(false);
  const titulo = useRef<HTMLHeadingElement>(null);

  const cargar = useCallback(() => api.admin.comentariosRevision(marca.id).then(setRevision).catch((e: ErrorApi) => setError(e.message)), [marca.id]);
  useEffect(() => { cargar(); }, [cargar]);
  useEffect(() => { if (ir > 0) titulo.current?.focus(); }, [ir]);
  const s = revision?.siguiente;

  async function guardar(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const mano = leer(e.currentTarget);
    if (!s || !mano) { setError("Responde las tres preguntas antes de guardar."); return; }
    setError(null);
    setGuardando(true);
    try {
      const { ia } = await api.admin.comentariosEtiquetar(marca.id, s.id, mano, true);
      const distintas = PREGUNTAS.filter((p) => ia && ia[p.clave] !== mano[p.clave]);
      setResultado(distintas.length === 0 ? "Guardado. La IA respondió lo mismo." : `Guardado. ${distintas.map((p) => `${p.nombre} La IA dijo «${nombreDe(p.clave, ia![p.clave])}»`.replace(/^(Sentimiento|Tema) /, "$1: ")).join(". ")}.`);
      await cargar();
      alGuardar();
      titulo.current?.focus();
    } catch (err) { setError((err as ErrorApi).message); } finally { setGuardando(false); }
  }

  return (
    <section className="genoma-revision" aria-labelledby="revision-titulo">
      <h2 id="revision-titulo" ref={titulo} tabIndex={-1}>Revisar a la IA: {marca.nombre}</h2>
      <p className="sutil">Etiqueta el comentario según tu criterio. La respuesta de la IA aparece después de guardar, para que no influya en la tuya.</p>
      {revision && <p className="genoma-avance">{revision.revisados < revision.meta ? `${revision.revisados} de ${revision.meta} revisados` : `Revisión completa, con ${revision.revisados} comentarios. Seguir es opcional.`}</p>}
      <p role="status" className="genoma-aviso">{resultado}</p>
      {error && !s && <p className="aviso" role="alert">{error}</p>}
      {!revision ? (!error && <div className="bloque-cargando" />) : (
        <div className="genoma-columnas">
          {s ? (
            <form key={s.id} className="tarjeta genoma-preguntas" onSubmit={guardar}>
              <Ficha c={s} />
              <Preguntas />
              {error && <p className="aviso" role="alert">{error}</p>}
              <button className="boton-pdf" type="submit" disabled={guardando}>{guardando ? "Guardando…" : "Guardar y ver el siguiente"}</button>
            </form>
          ) : <div className="vacio">{marca.clasificados === 0 ? SIN_CLASIFICAR : "No quedan comentarios por revisar."}</div>}
          <div className="tarjeta genoma-acuerdo">
            <h3>Acuerdo con la IA</h3>
            <p className="sutil">Para mostrarlo al cliente hacen falta {revision.meta} comentarios revisados y {Math.round(revision.acuerdo_minimo * 100)} % de acuerdo en sentimiento.</p>
            {revision.revisados > 0 && <dl>{PREGUNTAS.map((p) => <div key={p.clave}><dt>{p.nombre}</dt><dd>{Math.round((revision.acuerdos[p.clave] ?? 0) * 100)} %{p.clave === "sentimiento" && (revision.acuerdos[p.clave] ?? 0) < revision.acuerdo_minimo && " · bajo el mínimo"}</dd></div>)}</dl>}
          </div>
        </div>
      )}
    </section>
  );
}
