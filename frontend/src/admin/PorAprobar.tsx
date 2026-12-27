import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api, ErrorApi } from "../lib/api";
import type { PropuestaEnvio } from "../lib/tipos";

const momento = (iso: string) => new Date(iso).toLocaleString("es-EC", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
// El mes viene como AAAA-MM-01: en UTC no se corre al mes anterior.
const mes = (p: PropuestaEnvio) => new Date(p.periodo).toLocaleDateString("es-EC", { month: "long", year: "numeric", timeZone: "UTC" });

function enlace(p: PropuestaEnvio): string {
  const [anio, m] = p.periodo.split("-").map(Number);
  return `/${p.slug}?desde=${p.periodo}&hasta=${new Date(Date.UTC(anio, m, 0)).toISOString().slice(0, 10)}`;
}

const asunto = (p: PropuestaEnvio) => `${p.cliente}, ${mes(p)}`;

/** Lo que el cliente ya recibió, o quizá recibió, de este mes. */
function previoDe(p: PropuestaEnvio): string | null {
  const dudoso = p.envio_incierto && (!p.ultimo_envio || p.envio_incierto > p.ultimo_envio);
  if (dudoso) return `Hubo un envío de este mes sin confirmar (${momento(p.envio_incierto!)}). Puede que el cliente ya lo tenga.`;
  return p.ultimo_envio && `Este mes ya se le envió al cliente (${momento(p.ultimo_envio)}). Si apruebas, lo recibirá otra vez.`;
}

function pregunta(p: PropuestaEnvio): string {
  const previo = previoDe(p);
  const repetido = previo ? `Ojo: ${previo[0].toLowerCase()}${previo.slice(1)}\n\n` : "";
  return `Se enviará el reporte de ${mes(p)} a ${p.cliente}, a:\n${p.destinatarios.join("\n")}\n\n${repetido}No se puede deshacer. ¿Enviar?`;
}

/** Solo los errores 4xx traen un texto escrito para quien aprueba; el resto no dice si el correo salió. */
function motivoDelError(e: unknown, aprobar: boolean): string {
  if (e instanceof ErrorApi && e.status < 500 && e.message) return e.message;
  return aprobar
    ? "no sabemos si el reporte salió. Espera un par de minutos y, antes de repetirlo, revisa los envíos en la ficha del cliente, pestaña «Reporte»."
    : "no se pudo rechazar la propuesta. Inténtalo de nuevo.";
}

/** El corte de línea cae primero después de la arroba. */
function Correo({ email }: { email: string }) {
  const [usuario, dominio] = email.split("@");
  return <>{usuario}@<wbr />{dominio}</>;
}

// Envíos que propuso un agente. Nada le llega al cliente hasta que una persona del equipo aprueba.
export function PorAprobar({ alLeer }: { alLeer: () => void }) {
  const [lista, setLista] = useState<PropuestaEnvio[]>([]);
  const [ahora, setAhora] = useState(() => Date.now());
  const [ocupada, setOcupada] = useState<{ id: number; enviando: boolean } | null>(null);
  const [aviso, setAviso] = useState("");
  const [error, setError] = useState<string | null>(null);
  const estado = useRef<HTMLDivElement>(null);
  const trabajando = useRef(false);

  const leer = useCallback(async () => { setLista(await api.admin.propuestas()); setAhora(Date.now()); }, []);

  useEffect(() => {
    leer().catch(() => setError("No se pudieron leer las propuestas de envío. Recarga la página para intentarlo de nuevo.")).finally(alLeer);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    // Quien revisa el reporte en otra pestaña vuelve a una lista al día.
    const alVolver = () => { if (document.visibilityState === "visible" && !trabajando.current) leer().catch(() => undefined); };
    document.addEventListener("visibilitychange", alVolver);
    const reloj = setInterval(() => setAhora(Date.now()), 30_000);
    return () => { document.removeEventListener("visibilitychange", alVolver); clearInterval(reloj); };
  }, [leer]);

  async function decidir(p: PropuestaEnvio, aprobar: boolean) {
    if (trabajando.current || (aprobar && !window.confirm(pregunta(p)))) return;
    trabajando.current = true;
    setError(null); setAviso(""); setOcupada({ id: p.id, enviando: aprobar });
    try {
      if (aprobar) {
        const r = await api.admin.propuestaAprobar(p.id, p.destinatarios);
        if (r.estado === "enviado") setAviso(`${asunto(p)}: enviado a ${r.destinatarios.join(", ")}.`);
        else setError(`${asunto(p)}: ${r.mensaje}`);
      } else {
        await api.admin.propuestaRechazar(p.id);
        setAviso(`${asunto(p)}: propuesta rechazada. No se envió nada.`);
      }
      setLista((l) => l.filter((x) => x.id !== p.id));
    } catch (e) {
      setError(`${asunto(p)}: ${motivoDelError(e, aprobar)}`);
      // Pudo decidirla otra persona, vencer o cambiar de destinatarios.
      await leer().catch(() => undefined);
    } finally { trabajando.current = false; setOcupada(null); estado.current?.focus(); }
  }

  return (
    <>
      <div ref={estado} tabIndex={-1} className="por-aprobar-estado">
        <p role="status" className={aviso ? "genoma-aviso" : undefined}>{aviso}</p>
        {error && <p className="aviso" role="alert">{error}</p>}
      </div>
      {lista.length > 0 && (
        <section className="por-aprobar" aria-labelledby="por-aprobar-titulo">
          <h2 id="por-aprobar-titulo">Por aprobar</h2>
          <ul>
            {lista.map((p) => {
              const vencida = Date.parse(p.vence_en) <= ahora;
              const enviando = ocupada?.id === p.id && ocupada.enviando;
              const bloqueo = { "aria-disabled": ocupada ? true : undefined, "aria-describedby": `propuesta-${p.id}` };
              return (
                <li key={p.id} className="tarjeta">
                  <h3 id={`propuesta-${p.id}`}>Enviar el reporte de {mes(p)} a {p.cliente}</h3>
                  <dl>
                    <div>
                      <dt>{p.destinatarios.length > 1 ? `Llegaría a ${p.destinatarios.length} personas` : "Llegaría a"}</dt>
                      <dd>{p.destinatarios.length ? <ul>{p.destinatarios.map((d) => <li key={d}><Correo email={d} /></li>)}</ul> : "Nadie: el cliente ya no tiene usuarios activos."}</dd>
                    </div>
                    <div><dt>Motivo, según el agente</dt><dd className="por-aprobar-motivo">{p.motivo}</dd></div>
                    <div><dt>Lo propone</dt><dd>Un agente con la llave «{p.llave}», de {p.persona}</dd></div>
                    <div><dt>{vencida ? "Venció" : "Vence"}</dt><dd>{momento(p.vence_en)}</dd></div>
                  </dl>
                  {!vencida && previoDe(p) && <p className="por-aprobar-repetido">{previoDe(p)}</p>}
                  {vencida ? <p className="por-aprobar-vencida">Venció. Pide al agente una propuesta nueva.</p> : (
                    <div className="por-aprobar-acciones">
                      {p.destinatarios.length > 0 && <button type="button" className={`boton-pdf${enviando ? " enviando" : ""}`} {...bloqueo} onClick={() => decidir(p, true)}>{enviando ? "Enviando…" : "Aprobar y enviar"}</button>}
                      <button type="button" className="boton-secundario" {...bloqueo} onClick={() => decidir(p, false)}>Rechazar</button>
                      {p.slug && <Link className="enlace" to={enlace(p)} target="_blank">Revisar el reporte (abre otra pestaña)</Link>}
                    </div>
                  )}
                  <p role="status" className="por-aprobar-progreso">{enviando && "Generando el PDF y enviando. Puede tardar un minuto. No cierres esta página."}</p>
                </li>
              );
            })}
          </ul>
        </section>
      )}
    </>
  );
}
