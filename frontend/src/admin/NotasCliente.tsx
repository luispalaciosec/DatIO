import { useEffect, useRef, useState } from "react";
import { api, ErrorApi } from "../lib/api";
import type { NotaCliente } from "../lib/tipos";
import { NOMBRE_RED } from "./Alertas";

const fecha = (iso: string) => new Date(iso).toLocaleDateString("es-EC", { day: "numeric", month: "short", year: "numeric" });

function tema(n: NotaCliente): string {
  // El mes viene como AAAA-MM-01: en UTC no se corre al mes anterior.
  const mes = n.mes && new Date(n.mes).toLocaleDateString("es-EC", { month: "long", year: "numeric", timeZone: "UTC" });
  const partes = [mes && mes[0].toUpperCase() + mes.slice(1), n.plataforma && (NOMBRE_RED[n.plataforma] ?? n.plataforma)].filter(Boolean);
  return partes.join(" · ") || "General";
}

/** Para saber cuál es: el comienzo del texto y su tema. */
function resena(n: NotaCliente): string {
  const texto = n.texto.replace(/\s+/g, " ");
  return `«${texto.length > 60 ? `${texto.slice(0, 60).trimEnd()}…` : texto}» (${tema(n)})`;
}

// Notas internas que escriben los agentes sobre los resultados. Solo equipo.
export function NotasCliente({ clienteId }: { clienteId: number }) {
  const [notas, setNotas] = useState<NotaCliente[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [aviso, setAviso] = useState("");
  const [ocupado, setOcupado] = useState(false);
  const estado = useRef<HTMLDivElement>(null);

  useEffect(() => {
    api.admin.notas(clienteId).then(setNotas)
      .catch(() => setError("No se pudieron leer las notas. Recarga la página para intentarlo de nuevo."));
  }, [clienteId]);

  async function borrar(n: NotaCliente) {
    if (!window.confirm(`¿Borrar la nota ${resena(n)}? No se puede deshacer.`)) return;
    setError(null); setAviso(""); setOcupado(true);
    try {
      await api.admin.notaBorrar(clienteId, n.id);
      setNotas((lista) => lista && lista.filter((x) => x.id !== n.id)); setAviso("Nota borrada.");
    } catch (e) {
      setError((e as ErrorApi).message || "No se pudo borrar la nota. Inténtalo de nuevo.");
    } finally { setOcupado(false); estado.current?.focus(); }
  }

  return (
    <div className="llaves">
      <p className="sutil">Notas internas sobre los resultados, escritas por agentes como Claude. El cliente no las ve ni salen en el reporte.</p>
      <div ref={estado} tabIndex={-1}>
        <p role="status" className="genoma-aviso">{aviso}</p>
        {error && <p className="aviso" role="alert">{error}</p>}
      </div>
      {!notas ? !error && <div className="bloque-cargando" /> : notas.length === 0 ? (
        <div className="vacio">Este cliente no tiene notas. Para que Claude las escriba, crea una llave con el permiso «Notas internas».</div>
      ) : (
        <ul className="tarjeta gastos-lista" aria-label="Notas del cliente">
          {notas.map((n) => (
            <li key={n.id}>
              <span>
                <strong>{tema(n)}</strong>
                <span className="nota-texto">{n.texto}</span>
                <small>{fecha(n.creada_en)} · Con la llave «{n.origen}», de {n.creada_por}</small>
              </span>
              <button type="button" className="boton-secundario" disabled={ocupado} aria-label={`Borrar la nota ${resena(n)}`} onClick={() => borrar(n)}>Borrar</button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
