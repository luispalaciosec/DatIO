import { useEffect } from "react";
import { Link } from "react-router-dom";
import "./portada.css";

// Portada pública de datio.work: lo que ve quien llega sin sesión. TikTok exige un sitio
// público (no una pantalla de login) con Términos y Privacidad visibles sin abrir un menú.
// Todas las cifras son de ejemplo y están rotuladas; no usar datos de clientes aquí.

const REDES = [
  { red: "Instagram", interacciones: "6.420", cambio: "+8 %" },
  { red: "TikTok", interacciones: "3.950", cambio: "+35 %" },
  { red: "Facebook", interacciones: "2.180", cambio: "−5 %" },
  { red: "LinkedIn", interacciones: "840", cambio: "+8 %" },
  { red: "YouTube", interacciones: "610", cambio: "+10 %" },
];

const MESES: { mes: string; alto: number; valor?: string }[] = [
  { mes: "Jun", alto: 65, valor: "9.100" },
  { mes: "Jul", alto: 70 },
  { mes: "Ago", alto: 80 },
  { mes: "Sep", alto: 78 },
  { mes: "Oct", alto: 89 },
  { mes: "Nov", alto: 100, valor: "14.000" },
];

const PERMISOS_TIKTOK = [
  { permiso: "user.info.basic", lee: "Nombre visible e identificador de la cuenta", uso: "Para que confirmes que conectaste la cuenta correcta" },
  { permiso: "user.info.profile", lee: "Nombre de usuario", uso: "Para identificar el perfil en el reporte" },
  { permiso: "user.info.stats", lee: "Seguidores, cuentas que sigues, me gusta y número de videos", uso: "Para mostrar cómo crece la cuenta día a día" },
  { permiso: "video.list", lee: "Tus videos públicos: título, descripción, portada, enlace, fecha y duración, con sus vistas, me gusta, comentarios y compartidos", uso: "Para ordenar tus videos por resultado" },
];

// La misma tabla en inglés: los revisores de TikTok comparan cada permiso con su uso.
const PERMISOS_EN = [
  { permiso: "user.info.basic", uso: "Display name and account ID, so the owner can confirm the right account was connected." },
  { permiso: "user.info.profile", uso: "Username, to identify the profile in the report." },
  { permiso: "user.info.stats", uso: "Follower, following and like counts and number of videos, to show account growth day by day." },
  { permiso: "video.list", uso: "The account's public videos (title, description, cover, link, date, duration) with views, likes, comments and shares, to rank videos by performance." },
];

const FUENTES = [
  { nombre: "Facebook e Instagram", detalle: "Alcance, seguidores, interacciones y publicaciones" },
  { nombre: "Meta Ads", detalle: "Inversión, resultados y rendimiento de cada campaña" },
  { nombre: "LinkedIn", detalle: "Seguidores, visitas y publicaciones de tu página de empresa" },
  { nombre: "YouTube", detalle: "Visualizaciones, suscriptores y videos del canal" },
  { nombre: "Google Analytics", detalle: "Sesiones, origen de las visitas y conversiones del sitio" },
  { nombre: "Search Console", detalle: "Clics e impresiones de tu sitio en el buscador de Google" },
];

export function Portada() {
  useEffect(() => {
    const anterior = document.title;
    document.title = "DatIO · Todas tus redes en un solo reporte";
    return () => { document.title = anterior; };
  }, []);

  return (
    <div className="portada">
      <a className="saltar" href="#contenido">Ir al contenido</a>
      <div className="campo">
        <header className="barra">
          <span className="logo"><img src="/marca/isotipo.svg" alt="" width="42" height="42" /><span>Dat<b>IO</b></span></span>
          <nav aria-label="Principal">
            <a href="/terminos/">Términos</a>
            <a href="/politica-privacidad/">Privacidad</a>
            <Link className="boton" to="/entrar">Entrar</Link>
          </nav>
        </header>
        <div className="apertura">
          <h1 id="contenido" tabIndex={-1}>Todas tus redes en un solo reporte</h1>
          <div className="entrada">
            <p>DatIO reúne cada día las estadísticas de tus redes, tu pauta y tu sitio web. Las ves en un panel y las recibes en un PDF cada mes.</p>
            <Link className="boton grande" to="/entrar">Entrar a mi reporte</Link>
            <a className="en-ingles" href="#about" lang="en" hrefLang="en">About DatIO in English</a>
          </div>
        </div>
      </div>

      <main>
        <figure className="hoja">
          <figcaption>
            <span className="hoja-titulo">Interacciones, noviembre de 2026</span>
            <span className="ejemplo">Marca de ejemplo, cifras ficticias</span>
          </figcaption>
          <div className="hoja-cuerpo">
            <div className="grafico" role="img" aria-label="Interacciones por mes: suben de 9.100 en junio a 14.000 en noviembre">
              {MESES.map((m, i) => (
                <div className="columna" key={m.mes} style={{ "--alto": `${m.alto}%`, "--i": i } as React.CSSProperties}>
                  <div className="pista">{i === MESES.length - 1 && <span className="punto" />}<span className="barra-mes" />{m.valor && <span className="valor">{m.valor}</span>}</div>
                  <span className="mes">{m.mes}</span>
                </div>
              ))}
            </div>
            <table>
              <caption className="oculto">Interacciones de noviembre por red</caption>
              <thead><tr><th scope="col">Red</th><th scope="col">Interacciones</th><th scope="col">Frente a octubre</th></tr></thead>
              <tbody>
                {REDES.map((r) => (
                  <tr key={r.red}><th scope="row">{r.red}</th><td>{r.interacciones}</td><td>{r.cambio}</td></tr>
                ))}
              </tbody>
              <tfoot><tr><th scope="row">Total</th><td>14.000</td><td>+12 %</td></tr></tfoot>
            </table>
          </div>
          <p className="lectura">TikTok creció 35 % y aportó más de 1.000 de las 1.500 interacciones nuevas del mes.</p>
        </figure>

        <section className="tramo">
          <h2>Qué lee DatIO de tu TikTok</h2>
          <p className="intro">La cuenta se conecta desde la página oficial de TikTok, donde su titular ve y acepta estos cuatro permisos. DatIO no pide ninguno para publicar.</p>
          <table className="permisos">
            <thead><tr><th scope="col">Qué lee</th><th scope="col">Para qué lo usa</th><th scope="col">Permiso</th></tr></thead>
            <tbody>
              {PERMISOS_TIKTOK.map((p) => (
                <tr key={p.permiso}><th scope="row">{p.lee}</th><td>{p.uso}</td><td><code>{p.permiso}</code></td></tr>
              ))}
            </tbody>
          </table>
        </section>

        <section className="tramo dos">
          <h2>Y del resto de tus canales</h2>
          <dl>
            {FUENTES.map((f) => (
              <div key={f.nombre}><dt>{f.nombre}</dt><dd>{f.detalle}</dd></div>
            ))}
          </dl>
        </section>

        <section className="control">
          <h2>Tus cuentas siguen siendo tuyas</h2>
          <div className="control-texto">
            <p>DatIO solo consulta estadísticas. Nunca publica, edita ni borra contenido.</p>
            <p>Cada marca ve únicamente sus propios datos, y los permisos de acceso a tus cuentas se guardan cifrados.</p>
            <p>Cuando quieras puedes pedirnos que desconectemos una cuenta y <a href="/eliminacion-datos/">borremos sus datos</a>.</p>
          </div>
        </section>

        <section className="cierre">
          <div>
            <h2>El acceso es por invitación</h2>
            <p>DatIO es el servicio de reportes de Geeks Ecuador para las marcas con las que trabaja. Si tu marca ya es cliente y no tienes acceso, escribe a <a href="mailto:luis.palacios@geeks.com.ec">luis.palacios@geeks.com.ec</a>.</p>
            <Link className="boton grande" to="/entrar">Entrar a mi reporte</Link>
          </div>
        </section>

        <section className="ingles" id="about" lang="en">
          <div>
            <h2>About DatIO</h2>
            <p>DatIO is the reporting platform that Geeks Ecuador, a marketing agency, runs for its clients. It shows a brand's social media, advertising and website statistics in one dashboard and a monthly PDF.</p>
            <p>DatIO uses its permissions only to read data. It never posts, edits or deletes content.</p>
          </div>
          <div>
            <h3>What DatIO reads from a connected TikTok account</h3>
            <p>The account owner approves these four permissions on TikTok's official authorization page.</p>
            <dl>
              {PERMISOS_EN.map((p) => (
                <div key={p.permiso}><dt><code>{p.permiso}</code></dt><dd>{p.uso}</dd></div>
              ))}
            </dl>
            <p>Data is shown only to that brand's users and its Geeks account team. The owner can ask us to disconnect the account and <a href="/eliminacion-datos/">delete its data</a> at any time.</p>
          </div>
        </section>
      </main>

      <footer className="pie-portada">
        <span>DatIO · Geeks Ecuador, Quito</span>
        <nav aria-label="Legal">
          <a href="/terminos/">Términos</a>
          <a href="/politica-privacidad/">Privacidad</a>
          <a href="/eliminacion-datos/">Eliminación de datos</a>
        </nav>
      </footer>
    </div>
  );
}
