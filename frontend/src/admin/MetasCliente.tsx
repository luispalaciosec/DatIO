import { useCallback, useEffect, useRef, useState } from "react";
import { FilaMeta } from "../bloques/Metas";
import { api, ErrorApi } from "../lib/api";
import { leerNumero } from "../lib/formato";
import type { MetasDeCliente } from "../lib/tipos";
import { RED } from "./EditorReporte";

const NUMERO_INVALIDO = "Escribe un número mayor que cero, por ejemplo 5.000.";

// El mensaje sale junto al formulario que lo causó: "lista", "agregar" o el id de la meta editada.
type Lugar = "lista" | "agregar" | number;
interface Mensaje { donde: Lugar; texto: string; error: boolean }
const enfocar = (id: string) => requestAnimationFrame(() => document.getElementById(id)?.focus());

// Metas mensuales del cliente: el equipo las fija y el cliente las ve en su reporte.
export function MetasCliente({ clienteId }: { clienteId: number }) {
  const [datos, setDatos] = useState<MetasDeCliente | null>(null);
  const [mensaje, setMensaje] = useState<Mensaje | null>(null);
  const estado = useRef<HTMLParagraphElement>(null);
  const [ocupado, setOcupado] = useState(false);
  const [red, setRed] = useState("");
  const [editando, setEditando] = useState<number | null>(null);

  const cargar = useCallback(() => api.admin.metas(clienteId).then(setDatos), [clienteId]);
  useEffect(() => { cargar().catch((e: ErrorApi) => setMensaje({ donde: "lista", texto: e.message, error: true })); }, [cargar]);

  async function hacer(donde: Lugar, accion: () => Promise<unknown>, texto: string): Promise<boolean> {
    setMensaje(null);
    setOcupado(true);
    try { await accion(); await cargar(); setMensaje({ donde: donde === "agregar" ? donde : "lista", texto, error: false }); return true; } catch (e) { setMensaje({ donde, texto: (e as ErrorApi).message, error: true }); return false; } finally { setOcupado(false); }
  }

  const errorEn = (donde: Lugar) => mensaje?.error && mensaje.donde === donde ? <p className="aviso" role="alert" id={`meta-error-${donde}`}>{mensaje.texto}</p> : null;
  const invalido = (donde: Lugar) => mensaje?.error && mensaje.donde === donde && mensaje.texto === NUMERO_INVALIDO ? { "aria-invalid": true, "aria-describedby": `meta-error-${donde}` } : {};
  const okEn = (donde: Lugar) => mensaje && !mensaje.error && mensaje.donde === donde ? mensaje.texto : null;
  function cerrarEdicion(id: number) { setEditando(null); enfocar(`cambiar-${id}`); }

  if (!datos) return mensaje ? errorEn("lista") : <div className="bloque-cargando" />;

  const libres = datos.opciones.filter((o) => !datos.metas.some((m) => m.plataforma === o.plataforma && m.metrica === o.metrica));
  const redes = [...new Set(libres.map((o) => o.plataforma))];
  const redActual = redes.includes(red) ? red : redes[0];

  function valorDe(form: HTMLFormElement, donde: Lugar): number | null {
    const valor = leerNumero(String(new FormData(form).get("valor")));
    if (!valor) { setMensaje({ donde, texto: NUMERO_INVALIDO, error: true }); (form.elements.namedItem("valor") as HTMLInputElement).focus(); return null; }
    return valor;
  }
  async function agregar(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    const metrica = String(new FormData(form).get("metrica"));
    const valor = valorDe(form, "agregar");
    if (valor && await hacer("agregar", () => api.admin.metaCrear(clienteId, { plataforma: redActual, metrica, valor }), "Meta agregada.")) form.reset();
  }
  async function cambiar(e: React.FormEvent<HTMLFormElement>, id: number) {
    e.preventDefault();
    const valor = valorDe(e.currentTarget, id);
    if (valor && await hacer(id, () => api.admin.metaCambiar(clienteId, id, valor), "Meta actualizada.")) cerrarEdicion(id);
  }

  return (
    <div className="metas-admin">
      {errorEn("lista")}
      <p role="status" className="genoma-aviso" ref={estado} tabIndex={-1}>{okEn("lista")}</p>
      <div className="gastos-columnas">
        {datos.metas.length === 0 ? <div className="vacio">Este cliente todavía no tiene metas. Agrega la primera con la red, la métrica y el valor que acordaron.</div> : (
          <section className="tarjeta metas" aria-label="Metas del mes">
            <ul>
              {datos.metas.map((m) => {
                const nombre = `${m.nombre} en ${RED[m.plataforma] ?? m.plataforma}`;
                return (
                  <FilaMeta key={m.id} meta={m} cerrado={false} red={RED[m.plataforma] ?? m.plataforma}>
                    {editando === m.id ? (
                      <form className="meta-acciones formulario" onSubmit={(e) => cambiar(e, m.id)}>
                        <label>Nuevo valor<input name="valor" inputMode="decimal" autoComplete="off" autoFocus {...invalido(m.id)} defaultValue={String(m.valor).replace(".", ",")} /></label>
                        <button className="boton-pdf" disabled={ocupado}>Guardar</button>
                        <button type="button" className="boton-secundario" onClick={() => { setMensaje(null); cerrarEdicion(m.id); }}>Cancelar</button>
                        {errorEn(m.id)}
                      </form>
                    ) : (
                      <div className="meta-acciones">
                        <button type="button" id={`cambiar-${m.id}`} className="boton-secundario" disabled={ocupado} aria-label={`Cambiar la meta de ${nombre}`} onClick={() => { setMensaje(null); setEditando(m.id); }}>Cambiar</button>
                        <button type="button" className="boton-secundario" disabled={ocupado} aria-label={`Quitar la meta de ${nombre}`}
                          onClick={() => { if (window.confirm(`¿Quitar la meta de ${nombre}? El cliente deja de verla en su reporte.`)) hacer("lista", () => api.admin.metaEliminar(clienteId, m.id), "Meta quitada.").then((ok) => { if (ok) estado.current?.focus(); }); }}>Quitar</button>
                      </div>
                    )}
                  </FilaMeta>
                );
              })}
            </ul>
          </section>
        )}
        {redActual ? (
          <form className="tarjeta formulario" onSubmit={agregar}>
            <h3>Agregar meta</h3>
            <label>Red<select name="red" value={redActual} onChange={(e) => setRed(e.target.value)}>{redes.map((r) => <option key={r} value={r}>{RED[r] ?? r}</option>)}</select></label>
            <label>Métrica<select name="metrica">{libres.filter((o) => o.plataforma === redActual).map((o) => <option key={o.metrica} value={o.metrica}>{o.nombre}</option>)}</select></label>
            <label>Meta al mes<input name="valor" inputMode="decimal" autoComplete="off" required placeholder="5.000" {...invalido("agregar")} /></label>
            <button className="boton-pdf" disabled={ocupado}>Agregar meta</button>
            {errorEn("agregar")}
            <p role="status" className="aviso-ok">{okEn("agregar")}</p>
            <p className="sutil">Se repite cada mes hasta que la cambies. En seguidores, escribe el total que quieres alcanzar, no los nuevos.</p>
          </form>
        ) : <p className="sutil">{datos.opciones.length ? "Todas las métricas disponibles ya tienen meta." : "Conecta una red con datos para poder fijar metas."}</p>}
      </div>
      <p className="sutil gastos-explica">El equipo recibe un correo si, desde el día 10, el cierre proyectado queda por debajo del 90 % de la meta, y otro cuando se cumple. El cliente no recibe avisos.</p>
    </div>
  );
}
