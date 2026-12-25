import type { ReactNode } from "react";
import { formatearFecha, formatearValor } from "../lib/formato";
import type { AvanceMeta, RespuestaConsulta } from "../lib/tipos";

const ESTADO: Record<AvanceMeta["estado"], { texto: string; clase: string }> = {
  cumplida: { texto: "Cumplida", clase: "estado-ok" },
  no_cumplida: { texto: "No cumplida", clase: "estado-error" },
  en_riesgo: { texto: "En riesgo", clase: "estado-parcial" },
  en_camino: { texto: "En camino", clase: "estado-corriendo" },
  pronto: { texto: "Aún es pronto", clase: "" },
  sin_proyeccion: { texto: "Sin datos suficientes", clase: "" },
};

export function FilaMeta({ meta: m, cerrado, red, children }: { meta: AvanceMeta; cerrado: boolean; red?: string; children?: ReactNode }) {
  const cifra = (v: number) => formatearValor(v, m.unidad === "moneda" ? "moneda" : "entero");
  const estado = ESTADO[m.estado];
  const proyecta = !cerrado && m.proyeccion != null && m.estado !== "cumplida" && m.estado !== "sin_proyeccion";
  return (
    <li className="meta">
      <div className="meta-nombre"><strong>{m.nombre}</strong>{red && <small>{red}</small>}</div>
      <div className="meta-avance">
        <div className="meta-cifras">{m.corte ? <><span><b>{cifra(m.acumulado)}</b> de {cifra(m.valor)}</span><span>{Math.floor(m.avance)} %</span></> : <span>Meta: {cifra(m.valor)}</span>}</div>
        <progress max={100} value={m.corte ? Math.min(100, m.avance) : 0} aria-label={`Avance de la meta de ${m.nombre}`} aria-valuetext={m.corte ? undefined : "Sin datos este mes"} />
        <small>
          {m.corte ? `${m.agregacion === "suma" ? "Del 1 al" : "Datos al"} ${formatearFecha(m.corte)}` : "Sin datos este mes"}
          {proyecta && <>. Cierre proyectado {cifra(m.proyeccion!)}, <span className="sin-corte">{Math.floor((m.proyeccion! / m.valor) * 100)} % de la meta</span></>}
        </small>
      </div>
      <span className={`estado ${estado.clase}`}>{estado.texto}</span>
      {children}
    </li>
  );
}

// Metas mensuales de la red de la página. La API no entrega el bloque si no hay metas.
export function Metas({ respuesta }: { respuesta: RespuestaConsulta<{ mes: string; cerrado: boolean; metas: AvanceMeta[] }> }) {
  const { mes, cerrado, metas } = respuesta.datos;
  if (!metas.length) return null;
  const [a, m] = mes.split("-").map(Number);
  return (
    <section className="tarjeta metas">
      <h2>Metas de {new Date(a, m - 1, 1).toLocaleDateString("es-EC", { month: "long" })}</h2>
      <ul>{metas.map((x) => <FilaMeta key={x.id} meta={x} cerrado={cerrado} />)}</ul>
    </section>
  );
}
