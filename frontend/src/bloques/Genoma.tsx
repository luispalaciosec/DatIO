import { formatearCompacto } from "../lib/formato";
import type { HallazgoGenoma, InformeGenoma, RespuestaConsulta } from "../lib/tipos";

const RED: Record<string, string> = { meta_ig: "Instagram", tiktok: "TikTok" };
const mesLargo = (iso: string) => {
  const [a, m] = iso.split("-").map(Number);
  return new Date(a, m - 1, 1).toLocaleDateString("es-EC", { month: "long", year: "numeric" });
};

export function Genoma({ respuesta }: { respuesta: RespuestaConsulta<InformeGenoma | null> }) {
  const informe = respuesta.datos;
  if (!informe) return <div className="vacio">Todavía no hay un informe de contenido para estas fechas.</div>;
  const favor = informe.hallazgos.filter((h) => h.direccion === "funciona");
  const contra = informe.hallazgos.filter((h) => h.direccion === "no_funciona");
  return (
    <div className="genoma">
      <p className="genoma-contexto">
        Informe de {mesLargo(informe.mes)}, con {informe.analizadas} publicaciones de los últimos seis meses.
        Compara las interacciones de cada publicación con las demás de su red y formato.
        Son coincidencias, no causas: un indicio pasa a ser patrón cuando se repite dos meses seguidos.
      </p>
      {!informe.con_revision && (
        <p className="genoma-preliminar">Versión preliminar: faltan publicaciones por revisar a mano. Solo la ve el equipo de Geeks.</p>
      )}
      {informe.hallazgos.length === 0 && (
        <div className="vacio">Este mes no hay evidencia suficiente para afirmar que un tipo de contenido rinde mejor o peor que otro.</div>
      )}
      <Lista titulo="Lo que funciona" hallazgos={favor} />
      <Lista titulo="Lo que no funciona" hallazgos={contra} />
      {informe.ideas.length > 0 && (
        <section>
          <h3>Ideas para el próximo mes</h3>
          <ul className="genoma-ideas">{informe.ideas.map((i) => <li key={i}>{i}</li>)}</ul>
        </section>
      )}
    </div>
  );
}

function Lista({ titulo, hallazgos }: { titulo: string; hallazgos: HallazgoGenoma[] }) {
  if (hallazgos.length === 0) return null;
  return (
    <section>
      <h3>{titulo}</h3>
      <ul className="genoma-hallazgos">
        {hallazgos.map((h) => (
          <li key={h.texto}>
            <p>{h.texto.replace(/ %/g, "\u00a0%")}</p>
            <span className="genoma-estado">{h.estado === "patron" ? "Patrón" : "Indicio"}</span>
            <details>
              <summary>{h.publicaciones.length === 1 ? "Ver la publicación" : `Ver las ${h.publicaciones.length} publicaciones`}</summary>
              <ul>
                {h.publicaciones.map((p) => (
                  <li key={p.id}>
                    {p.permalink ? <a href={p.permalink} target="_blank" rel="noreferrer">{p.caption || "(sin texto)"}</a> : (p.caption || "(sin texto)")}
                    <span className="sutil">
                      {RED[h.plataforma] ?? h.plataforma} · {new Date(p.publicado_en).toLocaleDateString("es-EC", { day: "numeric", month: "short" })} · {formatearCompacto(p.interacciones)} interacciones
                    </span>
                  </li>
                ))}
              </ul>
            </details>
          </li>
        ))}
      </ul>
    </section>
  );
}
