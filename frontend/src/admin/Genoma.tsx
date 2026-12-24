import { useCallback, useEffect, useRef, useState } from "react";
import { api, ErrorApi } from "../lib/api";
import type { EtiquetasGenoma, MarcaGenoma, RevisionGenoma } from "../lib/tipos";

type Clave = keyof EtiquetasGenoma;
const PREGUNTAS: Array<{ clave: Clave; nombre: string; ayuda: string; opciones: Array<[string, string]> }> = [
  { clave: "tema", nombre: "Tema", ayuda: "La intención principal de la publicación", opciones: [["educativo", "Educativo"], ["promocional", "Promocional"], ["institucional", "Institucional"], ["fecha_especial", "Fecha especial"], ["testimonial", "Testimonial"]] },
  { clave: "tono", nombre: "Tono", ayuda: "Cómo lo dice", opciones: [["informativo", "Informativo"], ["emocional", "Emocional"], ["urgente", "Tono urgente"], ["aspiracional", "Aspiracional"], ["humoristico", "Humorístico"]] },
  { clave: "tiene_rostro", nombre: "Rostro en la portada", ayuda: "Al menos una cara humana que se distinga", opciones: [["true", "Sí, hay un rostro"], ["false", "No hay rostros"]] },
  { clave: "tiene_texto_img", nombre: "Texto sobre la imagen", ayuda: "Sin contar el logotipo", opciones: [["true", "Sí lleva texto"], ["false", "No lleva texto"]] },
  { clave: "tipo_cta", nombre: "Llamado a la acción", ayuda: "Suave invita, directo pide una acción, urgente además pone plazo", opciones: [["ninguno", "Ninguno"], ["suave", "Suave"], ["directo", "Directo"], ["urgente", "Urgente, con plazo"]] },
];
const RED: Record<string, string> = { meta_ig: "Instagram", tiktok: "TikTok" };
const nombreDe = (clave: Clave, valor: unknown) =>
  PREGUNTAS.find((p) => p.clave === clave)?.opciones.find(([v]) => v === String(valor))?.[1] ?? String(valor);

// Genoma de contenido (PT-17): qué marcas lo usan y la revisión a mano que mide si la IA acierta.
export function Genoma() {
  const [marcas, setMarcas] = useState<MarcaGenoma[] | null>(null);
  const [meta, setMeta] = useState(30);
  const [elegida, setElegida] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const [calculando, setCalculando] = useState<number | null>(null);
  const [aviso, setAviso] = useState<string | null>(null);
  const [irARevision, setIrARevision] = useState(0); // cada clic en «Revisar» lleva allí

  const cargar = useCallback(() => api.admin.genoma().then((r) => {
    setMarcas(r.marcas);
    setMeta(r.meta_revision);
    setElegida((id) => id ?? r.marcas.find((m) => m.activo)?.id ?? null);
  }).catch((e: ErrorApi) => setError(e.message)), []);
  useEffect(() => { cargar(); }, [cargar]);

  async function hacer(accion: () => Promise<unknown>) {
    setError(null);
    setOcupado(true);
    setAviso(null);
    try { await accion(); await cargar(); } catch (e) { setError((e as ErrorApi).message); } finally { setOcupado(false); }
  }

  async function recalcular(m: MarcaGenoma) {
    setCalculando(m.id);
    await hacer(async () => { await api.admin.genomaRecalcular(m.id); setAviso(`Informe de ${m.nombre} recalculado.`); });
    setCalculando(null);
  }

  const marca = marcas?.find((m) => m.id === elegida && m.activo);
  return (
    <div className="admin-cuerpo">
      <div className="encabezado"><h1>Genoma<small>Qué contenido coincide con más interacciones en cada marca</small></h1></div>
      {error && <p className="aviso" role="alert">{error}</p>}
      <p role="status" className="genoma-aviso">{aviso}</p>
      {!marcas ? (!error && <div className="bloque-cargando" />) : marcas.length === 0 ? (
        <div className="vacio">Ninguna marca tiene Instagram o TikTok conectado.</div>
      ) : (
        <div className="tarjeta tabla-scroll">
          <table className="publicaciones">
            <thead><tr><th>Marca</th><th>Analizar</th><th>Visible para el cliente</th><th className="num">Clasificadas</th><th className="num">Revisadas</th><th>Último cálculo</th><th></th></tr></thead>
            <tbody>
              {marcas.map((m) => (
                <tr key={m.id}>
                  <td><strong>{m.nombre}</strong></td>
                  <td><input type="checkbox" aria-label={`Analizar: ${m.nombre}`} checked={m.activo} disabled={ocupado} onChange={(e) => { const activo = e.target.checked; hacer(async () => { await api.admin.genomaConfigurar(m.id, { activo }); if (activo) setElegida(m.id); }); }} /></td>
                  <td><input type="checkbox" aria-label={`Visible para el cliente: ${m.nombre}`} checked={m.visible_cliente} disabled={ocupado || !m.activo} onChange={(e) => { const visible_cliente = e.target.checked; hacer(() => api.admin.genomaConfigurar(m.id, { visible_cliente })); }} /></td>
                  <td className="num">{m.clasificadas} de {m.publicaciones}</td>
                  <td className="num">{m.revisadas} de {meta}</td>
                  <td>{m.informe_en ? new Date(m.informe_en).toLocaleDateString("es-EC", { day: "numeric", month: "short" }) : "—"}</td>
                  <td className="genoma-acciones">
                    {m.activo && <>
                      <button className="boton-secundario" disabled={ocupado} aria-pressed={m.id === elegida} onClick={() => { setElegida(m.id); setIrARevision((n) => n + 1); }}>Revisar</button>
                      <button className="boton-secundario" disabled={ocupado || m.clasificadas === 0} onClick={() => recalcular(m)}>{calculando === m.id ? "Calculando…" : "Recalcular"}</button>
                    </>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {marca && <Revision key={marca.id} marca={marca} alGuardar={cargar} ir={irARevision} ocupado={ocupado} alRecalcular={() => recalcular(marca)} />}
    </div>
  );
}

function Revision({ marca, alGuardar, ir, ocupado, alRecalcular }: {
  marca: MarcaGenoma; alGuardar: () => void; ir: number; ocupado: boolean; alRecalcular: () => void;
}) {
  const [revision, setRevision] = useState<RevisionGenoma | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [resultado, setResultado] = useState<string | null>(null);
  const [guardando, setGuardando] = useState(false);
  const [sinPortada, setSinPortada] = useState<number | null>(null); // publicación cuya imagen no cargó
  const titulo = useRef<HTMLHeadingElement>(null);

  const cargar = useCallback(() => api.admin.genomaRevision(marca.id).then(setRevision)
    .catch((e: ErrorApi) => setError(e.message)), [marca.id]);
  useEffect(() => { cargar(); }, [cargar]);
  useEffect(() => { if (ir > 0) titulo.current?.focus(); }, [ir]);

  async function guardar(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const datos = new FormData(e.currentTarget);
    if (!revision?.siguiente || PREGUNTAS.some((p) => !datos.get(p.clave))) {
      setError("Responde las cinco preguntas antes de guardar.");
      return;
    }
    const mano: EtiquetasGenoma = {
      tema: String(datos.get("tema")), tono: String(datos.get("tono")), tipo_cta: String(datos.get("tipo_cta")),
      tiene_rostro: datos.get("tiene_rostro") === "true", tiene_texto_img: datos.get("tiene_texto_img") === "true",
    };
    setError(null);
    setGuardando(true);
    try {
      const { ia } = await api.admin.genomaEtiquetar(marca.id, revision.siguiente.id, mano);
      const distintas = PREGUNTAS.filter((p) => ia && ia[p.clave] !== mano[p.clave]);
      setResultado(distintas.length === 0 ? "Guardada. La IA respondió lo mismo."
        : `Guardada. ${distintas.map((p) => `${p.nombre}: la IA dijo «${nombreDe(p.clave, ia![p.clave])}»`).join(". ")}.`);
      await cargar();
      alGuardar();
      titulo.current?.focus();
    } catch (err) {
      setError((err as ErrorApi).message);
    } finally {
      setGuardando(false);
    }
  }

  const s = revision?.siguiente;
  return (
    <section className="genoma-revision" aria-labelledby="genoma-titulo">
      <h2 id="genoma-titulo" ref={titulo} tabIndex={-1}>Revisar a mano: {marca.nombre}</h2>
      <p className="sutil">Etiqueta lo que ves. La respuesta de la IA aparece después de guardar, para que no influya en la tuya.</p>
      {revision && (revision.revisadas < revision.meta ? (
        <p className="genoma-avance">{revision.revisadas} de {revision.meta} revisadas</p>
      ) : (
        <div className="genoma-completa">
          <p>Revisión completa, con {revision.revisadas} publicaciones. Recalcula el informe para que tenga en cuenta tus respuestas. Seguir etiquetando es opcional.</p>
          <button className="boton-pdf" type="button" disabled={ocupado} onClick={alRecalcular}>Recalcular el informe</button>
        </div>
      ))}
      <p role="status" className="genoma-aviso">{resultado}</p>
      {error && !revision?.siguiente && <p className="aviso" role="alert">{error}</p>}
      {!revision ? (!error && <div className="bloque-cargando" />) : (
        <div className="genoma-columnas">
          {s ? (
            <form key={s.id} className="tarjeta genoma-ficha" onSubmit={guardar}>
              <figure>
                {s.thumbnail_url && sinPortada !== s.id ? <img src={s.thumbnail_url} alt="Portada de la publicación" referrerPolicy="no-referrer" onError={() => setSinPortada(s.id)} /> : <div className="vacio">Portada no disponible. Ábrela en la red para verla.</div>}
                <figcaption>
                  <span className="sutil">{RED[s.plataforma] ?? s.plataforma}{s.tipo && ` · ${s.tipo}`} · {new Date(s.publicado_en).toLocaleDateString("es-EC", { day: "numeric", month: "long", year: "numeric" })}</span>
                  <p>{s.caption || "(sin texto)"}</p>
                  {s.permalink && <a href={s.permalink} target="_blank" rel="noreferrer">Abrir la publicación</a>}
                </figcaption>
              </figure>
              <div className="genoma-preguntas">
                {PREGUNTAS.map((p) => (
                  <fieldset key={p.clave}>
                    <legend>{p.nombre}<span>{p.ayuda}</span></legend>
                    {p.opciones.map(([valor, nombre]) => (
                      <label key={valor}><input type="radio" name={p.clave} value={valor} required />{nombre}</label>
                    ))}
                  </fieldset>
                ))}
                {error && <p className="aviso" role="alert">{error}</p>}
                <button className="boton-pdf" type="submit" disabled={guardando}>{guardando ? "Guardando…" : "Guardar y ver la siguiente"}</button>
              </div>
            </form>
          ) : (
            <div className="vacio">{marca.clasificadas === 0 ? "La IA todavía no ha clasificado publicaciones de esta marca. Lo hace cada noche." : "No quedan publicaciones por revisar."}</div>
          )}
          <div className="tarjeta genoma-acuerdo">
            <h3>Acuerdo con la IA</h3>
            <p className="sutil">Con la revisión completa, un atributo por debajo de {Math.round(revision.acuerdo_minimo * 100)} % no se usa en el informe.</p>
            {revision.revisadas > 0 && (
              <dl>
                {PREGUNTAS.map((p) => {
                  const a = revision.acuerdos[p.clave] ?? 0;
                  return <div key={p.clave}><dt>{p.nombre}</dt><dd>{`${Math.round(a * 100)} %${a >= revision.acuerdo_minimo ? "" : revision.revisadas < revision.meta ? " · bajo el mínimo" : " · no se usa"}`}</dd></div>;
                })}
              </dl>
            )}
          </div>
        </div>
      )}
    </section>
  );
}
