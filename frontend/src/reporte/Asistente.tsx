import { useEffect, useId, useRef, useState } from "react";
import { api, ErrorApi } from "../lib/api";
import { formatearFecha } from "../lib/formato";
import type { Rango, RespuestaAsistente, TablaAsistente } from "../lib/tipos";

const DE_RED: Record<string, string> = { "Sitio web": "del sitio web", "Búsqueda": "de la búsqueda en Google", CRM: "del CRM" };
const SIN_RESPUESTA = "No se pudo obtener la respuesta. Intenta de nuevo en unos minutos.";
/** En pantallas táctiles, enfocar el campo abre el teclado y tapa el panel. */
const conTeclado = () => window.matchMedia?.("(hover: hover) and (pointer: fine)").matches ?? true;

interface Entrada { id: number; pregunta: string; r?: RespuestaAsistente; error?: string }

/** Panel para preguntar a los datos del reporte. Las cifras las calcula la API; la IA solo redacta. */
export function Asistente({ slug, rango, plataforma, nombreRed, tipos }: { slug: string; rango: Rango; plataforma: string; nombreRed: string; tipos: Set<string> }) {
  const dialogo = useRef<HTMLDialogElement>(null);
  const titulo = useRef<HTMLHeadingElement>(null);
  const campo = useRef<HTMLInputElement>(null);
  const cuerpo = useRef<HTMLDivElement>(null);
  const fin = useRef<HTMLLIElement>(null);
  const [entradas, setEntradas] = useState<Entrada[]>([]);
  const [texto, setTexto] = useState("");
  const [ocupado, setOcupado] = useState(false);
  const [restantes, setRestantes] = useState<number | null>(null);

  // Cada pregunta nueva y su respuesta quedan a la vista desde su comienzo. Se mueve solo el panel:
  // scrollIntoView arrastraría también la página de atrás en el celular.
  useEffect(() => {
    if (!dialogo.current || !cuerpo.current || !fin.current) return;
    if (!conTeclado() || !campo.current) fin.current.querySelector("h2")?.focus({ preventScroll: true });
    cuerpo.current.scrollTop = fin.current.offsetTop - cuerpo.current.offsetTop;
    dialogo.current.scrollTop = fin.current.offsetTop; // solo se mueve en pantallas muy bajas
  }, [entradas]);

  // Safari aún no entiende closedby: cerrar al tocar fuera del panel.
  useEffect(() => {
    const d = dialogo.current;
    if (!d || "closedBy" in HTMLDialogElement.prototype) return;
    const fuera = (e: PointerEvent) => { const c = d.getBoundingClientRect(); return e.clientX < c.left || e.clientX > c.right || e.clientY < c.top || e.clientY > c.bottom; };
    let empezoFuera = false;
    const baja = (e: PointerEvent) => { empezoFuera = fuera(e); };
    const sube = (e: PointerEvent) => { if (empezoFuera && fuera(e)) d.close(); };
    d.addEventListener("pointerdown", baja);
    d.addEventListener("pointerup", sube);
    return () => { d.removeEventListener("pointerdown", baja); d.removeEventListener("pointerup", sube); };
  }, []);

  async function enviar(pregunta: string, id = Date.now()) {
    if (ocupado || pregunta.trim().length < 3) return;
    setOcupado(true);
    setEntradas((l) => [...l.filter((e) => e.id !== id), { id, pregunta }]);
    if (conTeclado()) campo.current?.focus(); // el botón de ejemplo o de reintento desaparece
    const cerrar = (cambio: Partial<Entrada>) => setEntradas((l) => l.map((e) => (e.id === id ? { ...e, ...cambio } : e)));
    try {
      const r = await api.asistente(slug, { pregunta: pregunta.trim(), plataforma, ...rango });
      setRestantes(r.restantes);
      cerrar({ r });
    } catch (e) {
      cerrar({ error: (e instanceof ErrorApi && [429, 503].includes(e.status) && e.message) || SIN_RESPUESTA });
    } finally {
      setOcupado(false);
    }
  }

  const deRed = DE_RED[nombreRed] ?? `de ${nombreRed}`;
  const publicaciones = ["tabla_publicaciones", "top_publicaciones"].some((t) => tipos.has(t));
  const temas = ["métricas", ...(publicaciones ? ["publicaciones"] : []), ...(tipos.has("metas") ? ["metas"] : []), ...(tipos.has("benchmark_tabla") ? ["competencia"] : [])];
  const ejemplos = [
    `¿Cómo cambiaron los resultados ${deRed} frente al período anterior?`,
    ...(publicaciones ? [`¿Cuáles fueron las mejores publicaciones de ${nombreRed}?`] : []),
    ...(tipos.has("metas") ? ["¿Cómo vamos con las metas de este mes?"] : []),
    ...(tipos.has("benchmark_tabla") ? [`¿Cómo estamos frente a la competencia en ${nombreRed}?`] : []),
  ];

  return (
    <>
      <button type="button" className="boton-secundario" onClick={() => { dialogo.current?.showModal(); (conTeclado() && campo.current ? campo.current : titulo.current)?.focus(); }}>Preguntar</button>
      <dialog ref={dialogo} className="asistente" aria-labelledby="asistente-titulo" {...{ closedby: "any" }}>
        <header>
          <h1 id="asistente-titulo" ref={titulo} tabIndex={-1}>Pregunta a tus datos</h1>
          <button type="button" className="boton-redondo" aria-label="Cerrar" onClick={() => dialogo.current?.close()}>✕</button>
        </header>
        <div ref={cuerpo} className="asistente-cuerpo">
          {entradas.length === 0 ? (
            <>
              <p>Pregunta por las {new Intl.ListFormat("es", { type: "disjunction" }).format(temas)} de este reporte. Si no indicas red ni fechas, se usan los datos {deRed}, del {formatearFecha(rango.desde)} al {formatearFecha(rango.hasta)}.</p>
              <ul className="asistente-ejemplos">
                {ejemplos.map((p) => <li key={p}><button type="button" onClick={() => enviar(p)}>{p}</button></li>)}
              </ul>
            </>
          ) : (
            <ol className="asistente-lista">
              {entradas.map((e, i) => (
                <li key={e.id} ref={i === entradas.length - 1 ? fin : undefined}>
                  <h2 tabIndex={-1}>{e.pregunta}</h2>
                  {e.error !== undefined && <div role="alert"><p className="aviso">{e.error}</p><button type="button" className="boton-secundario" disabled={ocupado} onClick={() => enviar(e.pregunta, e.id)}>Intentar de nuevo</button></div>}
                  {e.r && <Respuesta r={e.r} />}
                  {!e.r && e.error === undefined && <p className="asistente-espera">Buscando en tus datos… Puede tardar hasta un minuto.</p>}
                </li>
              ))}
            </ol>
          )}
        </div>
        <p className="solo-lectores" role="status">{ocupado ? "Buscando en tus datos" : entradas.at(-1)?.r ? "Respuesta lista" : ""}</p>
        {restantes === 0 ? <p className="asistente-limite">Hoy ya no quedan preguntas. Mañana puedes seguir.</p> : <form onSubmit={(ev) => { ev.preventDefault(); if (!ocupado) { enviar(texto); if (texto.trim().length >= 3) setTexto(""); } }}>
          <label htmlFor="asistente-pregunta">Tu pregunta</label>
          <div>
            <input id="asistente-pregunta" ref={campo} autoComplete="off" required minLength={3} maxLength={300} value={texto} onChange={(ev) => setTexto(ev.target.value)} enterKeyHint="send" />
            <button type="submit" className="boton-pdf" disabled={ocupado}>Enviar</button>
          </div>
          <small>
            Las cifras salen del reporte; una IA redacta el texto. Cada pregunta se responde por separado.
            {restantes !== null && ` ${restantes === 1 ? "Queda 1 pregunta" : `Quedan ${restantes} preguntas`} hoy.`}
          </small>
        </form>}
      </dialog>
    </>
  );
}

function Respuesta({ r }: { r: RespuestaAsistente }) {
  return (
    <>
      <p className="asistente-texto">{r.texto ?? "Estos son los datos que responden tu pregunta. Esta vez no hay explicación escrita."}</p>
      {r.tablas.map((t, i) => <Datos key={i} t={t} />)}
      {r.avisos.map((a) => <p key={a} className="asistente-nota">{a}</p>)}
    </>
  );
}

function Datos({ t }: { t: TablaAsistente }) {
  const titulo = useId();
  const ancha = t.columnas.length > 4;
  return (
    <figure>
      <p className="asistente-titulo-tabla" id={titulo}>{t.titulo}</p>
      <div className="asistente-tabla" {...(ancha ? { tabIndex: 0, role: "group", "aria-label": `${t.titulo}: desliza para ver más columnas` } : {})}>
        <table aria-labelledby={titulo}>
          <thead><tr>{t.columnas.map((c) => <th key={c} scope="col">{c}</th>)}</tr></thead>
          <tbody>
            {t.filas.map((f, i) => (
              <tr key={i}>
                <th scope="row">
                  {f[0]}
                  {t.detalles?.[i].texto && <small>{t.detalles[i].texto}</small>}
                  {t.detalles?.[i].enlace && <a href={t.detalles[i].enlace} target="_blank" rel="noreferrer">Ver publicación</a>}
                </th>
                {f.slice(1).map((v, j) => <td key={j}>{v.replace(" %", "\u00a0%")}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {t.nota && <figcaption className="asistente-nota">{t.nota}</figcaption>}
    </figure>
  );
}
