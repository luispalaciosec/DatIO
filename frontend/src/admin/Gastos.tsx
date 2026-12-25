import { useCallback, useEffect, useState } from "react";
import { api, ErrorApi } from "../lib/api";
import type { GastosMes } from "../lib/tipos";

const PRIMER_MES = "2026-12"; // Apify no conserva el costo de las corridas anteriores al 15 de diciembre
const TAREAS: Record<string, string> = {
  clasificacion: "Etiquetar publicaciones (Genoma)", narrativa: "Redactar informes",
  narrativa_regulado: "Redactar informes de clientes financieros", agente: "Asistente", agente_regulado: "Asistente de clientes financieros",
};
const usd = (v: number) => v.toLocaleString("es-EC", { style: "currency", currency: "USD" });
const monto = (v: number) => (v > 0 && v < 0.01 ? `menos de ${usd(0.01)}` : usd(v));
const nombreMes = (mes: string) => {
  const [a, m] = mes.split("-").map(Number);
  return new Date(a, m - 1, 1).toLocaleDateString("es-EC", { month: "long", year: "numeric" });
};

function mesActual(): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: "America/Guayaquil", year: "numeric", month: "2-digit" }).format(new Date()).slice(0, 7);
}
function mesesHasta(ultimo: string): string[] {
  const meses: string[] = [];
  let [a, m] = ultimo.split("-").map(Number);
  for (let mes = ultimo; mes >= PRIMER_MES; mes = `${a}-${String(m).padStart(2, "0")}`) {
    meses.push(mes);
    if (--m === 0) { m = 12; a--; }
  }
  return meses;
}

// Cuánto cuesta cada cliente: IA, Apify y su parte de los servicios de tarifa fija. Solo equipo.
export function Gastos() {
  const actual = mesActual();
  const [mes, setMes] = useState(actual);
  const [datos, setDatos] = useState<GastosMes | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [aviso, setAviso] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);

  const cargar = useCallback(() => api.admin.gastos(mes).then(setDatos), [mes]);
  useEffect(() => {
    let vigente = true;
    setDatos(null);
    setError(null);
    api.admin.gastos(mes).then((r) => vigente && setDatos(r)).catch((e: ErrorApi) => vigente && setError(e.message));
    return () => { vigente = false; };
  }, [mes]);

  async function hacer(accion: () => Promise<string>): Promise<boolean> {
    setError(null);
    setAviso(null);
    setOcupado(true);
    try { const texto = await accion(); await cargar(); setAviso(texto); return true; } catch (e) { setError((e as ErrorApi).message); return false; } finally { setOcupado(false); }
  }

  const actualizarApify = () => hacer(async () => {
    const r = await api.admin.gastosActualizarApify();
    return `Apify: ${r.leidas} corridas actualizadas${r.fallidas ? `, ${r.fallidas} sin costo disponible` : ""}.`;
  });

  async function agregar(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    const campos = new FormData(form);
    const nombre = String(campos.get("nombre")).trim();
    const costo = Number(String(campos.get("costo")).trim().replace(",", "."));
    if (!nombre || !String(campos.get("costo")).trim() || !Number.isFinite(costo) || costo < 0) {
      setError("Escribe el nombre del servicio y un monto en dólares, por ejemplo 25,50.");
      return;
    }
    if (await hacer(async () => { await api.admin.gastosCrearServicio({ nombre, costo_mensual_usd: costo, desde: String(campos.get("desde")) }); return `${nombre} agregado.`; })) form.reset();
  }

  return (
    <div className="admin-cuerpo gastos">
      <div className="encabezado">
        <h1>Gastos<small>Lo que cuesta cada cliente en IA, Apify y servicios fijos, en dólares</small></h1>
        <div className="gastos-controles">
          <label>Mes <select value={mes} onChange={(e) => setMes(e.target.value)}>{mesesHasta(actual).map((m) => <option key={m} value={m}>{nombreMes(m)}</option>)}</select></label>
          {datos?.apify_configurado && <button className="boton-secundario" disabled={ocupado} onClick={actualizarApify}>{ocupado ? "Trabajando…" : "Actualizar Apify"}</button>}
        </div>
      </div>
      {error && <p className="aviso" role="alert">{error}</p>}
      <p role="status" className="genoma-aviso">{aviso}</p>
      {!datos ? (!error && <div className="bloque-cargando" />) : <>
        <div className="tarjeta tabla-scroll" role="region" aria-label="Gasto por cliente" tabIndex={0}>
          <table className="publicaciones gastos-tabla">
            <thead><tr><th scope="col">Cliente</th><th scope="col" className="num">IA (Claude)</th><th scope="col" className="num">Apify</th><th scope="col" className="num">Servicios fijos</th><th scope="col" className="num">Total</th></tr></thead>
            <tbody>
              {datos.clientes.map((c) => (
                <tr key={c.id ?? "sin"}>
                  <th scope="row">{c.nombre}</th>
                  <td data-col="IA (Claude)" className="num">{monto(c.ia)}{c.ia_sin_costo > 0 && <span className="sutil gastos-nota">{c.ia_sin_costo} {c.ia_sin_costo === 1 ? "llamada sin precio" : "llamadas sin precio"}</span>}</td>
                  <td data-col="Apify" className="num">{monto(c.apify)}</td>
                  <td data-col="Servicios fijos" className="num">{monto(c.fijos)}</td>
                  <td data-col="Total" className="num"><strong>{monto(c.total)}</strong></td>
                </tr>
              ))}
            </tbody>
            <tfoot><tr><th scope="row">Total del mes</th><td data-col="IA (Claude)" className="num">{monto(datos.totales.ia)}</td><td data-col="Apify" className="num">{monto(datos.totales.apify)}</td><td data-col="Servicios fijos" className="num">{monto(datos.totales.fijos)}</td><td data-col="Total" className="num">{monto(datos.totales.total)}</td></tr></tfoot>
          </table>
        </div>
        <p className="sutil gastos-explica">Apify se reparte según los perfiles de competencia consultados para cada cliente. Los servicios fijos se dividen por igual entre los clientes activos.{mes === actual && " El mes sigue abierto: IA y Apify van hasta hoy, los servicios fijos cuentan completos."}{mes === PRIMER_MES && " En diciembre de 2026 el gasto de Apify se conoce solo desde el día 15."}</p>

        <section aria-labelledby="gastos-fijos">
          <h2 id="gastos-fijos">Servicios de tarifa fija</h2>
          <div className="gastos-columnas">
            {datos.servicios.length === 0 ? <div className="vacio">No hay servicios en {nombreMes(mes)}. Agrega los que pagas cada mes, como Railway, Supabase o Vercel.</div> : (
              <ul className="tarjeta gastos-lista">
                {datos.servicios.map((s) => (
                  <li key={s.id}>
                    <span><strong>{s.nombre}</strong><small>Desde {nombreMes(s.desde)}{s.hasta && `, hasta ${nombreMes(s.hasta)}`}</small></span>
                    <span className="gastos-precio">{usd(s.costo_mensual_usd)} al mes</span>
                    <span className="gastos-botones">
                      {!s.hasta && <button className="boton-secundario" disabled={ocupado} aria-label={`Dar de baja ${s.nombre}`} onClick={() => { if (window.confirm(`¿Dar de baja ${s.nombre}? Este mes todavía cuenta y los meses pasados no cambian.`)) hacer(async () => { await api.admin.gastosBajaServicio(s.id); return `${s.nombre} deja de contar desde el próximo mes.`; }); }}>Dar de baja</button>}
                      <button className="boton-secundario" disabled={ocupado} aria-label={`Eliminar ${s.nombre}`} onClick={() => { if (window.confirm(`¿Eliminar ${s.nombre}? Se borra también de los meses pasados. Úsalo solo si lo registraste por error.`)) hacer(async () => { await api.admin.gastosEliminarServicio(s.id); return `${s.nombre} eliminado.`; }); }}>Eliminar</button>
                    </span>
                  </li>
                ))}
              </ul>
            )}
            <form className="tarjeta formulario" onSubmit={agregar}>
              <label>Servicio<input name="nombre" maxLength={80} required autoComplete="off" /></label>
              <label>USD al mes<input name="costo" inputMode="decimal" required autoComplete="off" /></label>
              <label>Se paga desde<select name="desde" defaultValue={actual}>{mesesHasta(actual).map((m) => <option key={m} value={m}>{nombreMes(m)}</option>)}</select></label>
              <button className="boton-pdf" disabled={ocupado}>Agregar servicio</button>
              <p className="sutil">Si cambia el precio, da de baja el anterior y agrégalo de nuevo el mes siguiente.</p>
            </form>
          </div>
        </section>

        <section aria-labelledby="gastos-ia">
          <h2 id="gastos-ia">Modelos de IA</h2>
          <div className="tarjeta tabla-scroll" role="region" aria-labelledby="gastos-ia" tabIndex={0}>
            <table className="publicaciones gastos-tabla">
              <thead><tr><th scope="col">Tarea</th><th scope="col">Modelo configurado</th><th scope="col" className="num">Llamadas</th><th scope="col" className="num">Tokens leídos</th><th scope="col" className="num">Tokens escritos</th><th scope="col" className="num">Costo</th></tr></thead>
              <tbody>
                {Object.entries(datos.modelos).map(([tarea, modelo]) => {
                  const usos = datos.ia_por_tarea.filter((u) => u.tarea === tarea);
                  const suma = (k: "llamadas" | "tokens_entrada" | "tokens_salida" | "costo") => usos.reduce((t, u) => t + (u[k] ?? 0), 0);
                  const otros = [...new Set(usos.map((u) => u.modelo).filter((m) => m !== modelo))];
                  return (
                    <tr key={tarea}>
                      <th scope="row">{TAREAS[tarea] ?? tarea}</th>
                      <td data-col="Modelo configurado">{modelo}{otros.length > 0 && <span className="sutil gastos-nota">Este mes también: {otros.join(", ")}</span>}</td>
                      <td data-col="Llamadas" className="num">{suma("llamadas").toLocaleString("es-EC")}</td>
                      <td data-col="Tokens leídos" className="num">{suma("tokens_entrada").toLocaleString("es-EC")}</td>
                      <td data-col="Tokens escritos" className="num">{suma("tokens_salida").toLocaleString("es-EC")}</td>
                      <td data-col="Costo" className="num">{monto(suma("costo"))}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </section>
      </>}
    </div>
  );
}
