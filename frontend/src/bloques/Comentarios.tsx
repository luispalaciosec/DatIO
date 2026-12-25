import { formatearFecha } from "../lib/formato";
import type { InformeComentarios, RespuestaConsulta, Sentimiento, TemaComentario } from "../lib/tipos";

export const SENTIMIENTO: Record<Sentimiento, string> = { positivo: "Positivo", neutro: "Neutro", negativo: "Negativo" };
const PLURAL: Record<Sentimiento, string> = { positivo: "Positivos", neutro: "Neutros", negativo: "Negativos" };
const TEMA: Record<TemaComentario, string> = { queja: "Quejas", pregunta: "Preguntas", elogio: "Elogios", spam: "Spam", otro: "Otros" };

// Sentimiento de los comentarios del período. Las cifras llegan calculadas de la API.
export function Comentarios({ respuesta }: { respuesta: RespuestaConsulta<InformeComentarios> }) {
  const { total, minimo, spam, sentimientos, temas, ejemplos } = respuesta.datos;
  return (
    <section className="tarjeta comentarios">
      <h2>Qué dice la gente</h2>
      {sentimientos.length === 0 ? (
        <p className="sutil">{total === 0 ? "No hay comentarios en estas fechas." : `Hay ${total} ${total === 1 ? "comentario" : "comentarios"} en estas fechas. Hacen falta ${minimo} para mostrar porcentajes que signifiquen algo.`}</p>
      ) : (
        <>
          <p className="sutil">{total} comentarios de estas fechas{spam > 0 && `, sin contar ${spam} de spam`}. El sentimiento lo estima una IA.</p>
          <div className="sentimiento-barra" aria-hidden="true">
            {sentimientos.filter((s) => s.n > 0).map((s) => <span key={s.sentimiento} className={`s-${s.sentimiento}`} style={{ flexGrow: s.n }} />)}
          </div>
          <ul className="sentimiento-leyenda">
            {sentimientos.map((s) => <li key={s.sentimiento}><i className={`s-${s.sentimiento}`} aria-hidden="true" /><b>{s.porcentaje}&nbsp;%</b> {PLURAL[s.sentimiento]}</li>)}
          </ul>
          <div className="comentarios-detalle">
            <div>
              <h3>Temas</h3>
              <dl>{temas.map((t) => <div key={t.tema}><dt>{TEMA[t.tema]}</dt><dd>{t.n}</dd></div>)}</dl>
            </div>
            {ejemplos.length > 0 && <div>
              <h3>Ejemplos recientes</h3>
              <ul className="comentarios-ejemplos">
                {ejemplos.map((e) => (
                  <li key={e.sentimiento}>
                    <p>{e.texto}</p>
                    <small>{SENTIMIENTO[e.sentimiento]} · {formatearFecha(e.publicado_en.slice(0, 10))}{e.permalink && <> · <a href={e.permalink} target="_blank" rel="noreferrer">Ver publicación</a></>}</small>
                  </li>
                ))}
              </ul>
            </div>}
          </div>
        </>
      )}
    </section>
  );
}
