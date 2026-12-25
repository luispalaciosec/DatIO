import { useEffect, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { api, ErrorApi } from "../lib/api";
import type { Catalogos, ClienteAdmin } from "../lib/tipos";
import { supabase } from "../lib/supabase";
import { FichaCliente } from "./FichaCliente";
import { Capturas } from "./Capturas";
import { Usuarios } from "./Usuarios";
import { Alertas } from "./Alertas";
import { Puente } from "./Puente";
import { Datos } from "./Datos";
import { Comentarios } from "./Comentarios";
import { Genoma } from "./Genoma";
import { Gastos } from "./Gastos";

// Módulo administrador (solo rol equipo). Marca DatIO, no la de un cliente.
export function Admin() {
  return (
    <div className="admin">
      <header className="admin-cabecera">
        <Link to="/admin" className="marca"><img src="/marca/isotipo.svg" alt="" /><span>DatIO · Administración</span></Link>
        <nav className="tabs">
          {[["/admin", "Clientes"], ["/admin/alertas", "Alertas"], ["/admin/comentarios", "Comentarios"], ["/admin/genoma", "Genoma"], ["/admin/puente", "Puente CRM"], ["/admin/datos", "Datos"], ["/admin/gastos", "Gastos"], ["/admin/usuarios", "Usuarios"], ["/admin/capturas", "Capturas"]].map(([ruta, nombre]) => (
            <Link key={ruta} to={ruta} className={window.location.pathname === ruta || (ruta === "/admin" && window.location.pathname.startsWith("/admin/clientes")) ? "activa" : ""}>{nombre}</Link>
          ))}
        </nav>
        <div className="acciones">
          <button className="boton-redondo" title="Cerrar sesión" onClick={() => supabase.auth.signOut()}>⏻</button>
        </div>
      </header>
      <Seccion />
    </div>
  );
}

function Seccion() {
  const { pathname } = useLocation();
  const { id } = useParams();
  if (id) return <FichaCliente />;
  if (pathname.endsWith("/usuarios")) return <Usuarios />;
  if (pathname.endsWith("/capturas")) return <Capturas />;
  if (pathname.endsWith("/alertas")) return <Alertas />;
  if (pathname.endsWith("/comentarios")) return <Comentarios />;
  if (pathname.endsWith("/genoma")) return <Genoma />;
  if (pathname.endsWith("/gastos")) return <Gastos />;
  if (pathname.endsWith("/puente")) return <Puente />;
  if (pathname.endsWith("/datos")) return <Datos />;
  return <ListaClientes />;
}

function ListaClientes() {
  const [clientes, setClientes] = useState<ClienteAdmin[] | null>(null);
  const [catalogos, setCatalogos] = useState<Catalogos | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [nuevo, setNuevo] = useState({ nombre: "", slug: "", sector: "", correos: "" });
  const navigate = useNavigate();

  const cargar = () => api.admin.clientes().then(setClientes).catch((e: ErrorApi) => setError(e.message));
  useEffect(() => { cargar(); api.admin.catalogos().then(setCatalogos).catch(() => null); }, []);

  async function crear(e: React.FormEvent) {
    e.preventDefault();
    try {
      const r = await api.admin.crearCliente({ nombre: nuevo.nombre, slug: nuevo.slug, sector: nuevo.sector || null });
      const correos = nuevo.correos.split(/[\s,;]+/).map((x) => x.trim()).filter(Boolean);
      // Se habilita el acceso ya; la invitación por correo se envía desde la ficha cuando el
      // reporte tenga cuentas conectadas (no invitamos a un reporte vacío).
      if (correos.length) await api.admin.invitar(r.id, correos, false).catch(() => null);
      navigate(`/admin/clientes/${r.id}`);
    } catch (err) {
      setError((err as ErrorApi).message);
    }
  }

  if (error) return <div className="bloque-error">{error}</div>;
  if (!clientes) return <div className="bloque-cargando" />;

  return (
    <div className="admin-cuerpo">
      <div className="encabezado"><h1>Clientes<small>{clientes.length} en total</small></h1></div>
      <div className="grid">
        <div className="bloque" style={{ "--ancho": 8 } as React.CSSProperties}>
          <table className="publicaciones tarjeta">
            <thead><tr><th></th><th>Cliente</th><th>Sector</th><th className="num">Cuentas</th><th className="num">Usuarios</th><th>Reporte</th><th></th></tr></thead>
            <tbody>
              {clientes.map((c) => (
                <tr key={c.id} style={{ opacity: c.activo ? 1 : 0.5 }}>
                  <td><span className="muestra-color" style={{ background: c.color_primario ?? "#ccc" }}>{c.logo_url && <img src={c.logo_url} alt="" />}</span></td>
                  <td><Link to={`/admin/clientes/${c.id}`}><strong>{c.nombre}</strong></Link><div className="sutil">{c.slug}{!c.activo && " · inactivo"}</div></td>
                  <td>{c.sector ?? "—"}</td>
                  <td className="num">{c.cuentas}</td>
                  <td className="num">{c.usuarios}</td>
                  <td>{c.slug_publico ? <Link to={`/${c.slug_publico}`}>ver reporte</Link> : "—"}</td>
                  <td><Link to={`/admin/clientes/${c.id}`} className="boton-pdf">Editar</Link></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="bloque" style={{ "--ancho": 4 } as React.CSSProperties}>
          <form className="tarjeta formulario" onSubmit={crear}>
            <h3>Nuevo cliente</h3>
            <label>Nombre<input required value={nuevo.nombre} onChange={(e) => setNuevo({ ...nuevo, nombre: e.target.value, slug: nuevo.slug || aSlug(e.target.value) })} /></label>
            <label>Slug (URL del reporte)<input required pattern="[a-z0-9]+(-[a-z0-9]+)*" value={nuevo.slug} onChange={(e) => setNuevo({ ...nuevo, slug: aSlug(e.target.value) })} /></label>
            <label>Sector<select value={nuevo.sector} onChange={(e) => setNuevo({ ...nuevo, sector: e.target.value })}>
              <option value="">—</option>
              {catalogos?.sectores.map((s) => <option key={s} value={s}>{s}</option>)}
            </select></label>
            <label>Correos del cliente (opcional)<input value={nuevo.correos} onChange={(e) => setNuevo({ ...nuevo, correos: e.target.value })} placeholder="gerente@cliente.com, marketing@cliente.com" /></label>
            <p className="sutil">Al crearlo te llevamos a su ficha con los pasos de puesta en marcha: marca, cuentas, competidores, reporte e invitación. Se crea con tema por defecto y un reporte con la plantilla RRSS Full. Los clientes del sector banca o financiero usan proveedor de IA occidental.</p>
            <button className="boton-pdf" type="submit">Crear cliente</button>
          </form>
        </div>
      </div>
    </div>
  );
}

export function aSlug(texto: string): string {
  return texto.toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
}
