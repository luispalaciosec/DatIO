// Sin sesión: la raíz es la portada pública (requisito de TikTok), el resto pide entrar.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

const estado = vi.hoisted(() => ({ sesion: null as unknown }));
vi.mock("../lib/supabase", () => ({
  supabase: { auth: {
    getSession: () => Promise.resolve({ data: { session: estado.sesion } }),
    onAuthStateChange: () => ({ data: { subscription: { unsubscribe: () => undefined } } }),
  } },
}));
vi.mock("../reporte/Inicio", () => ({ Inicio: () => <p>inicio con sesión</p> }));
import { App } from "../App";

const abrir = (ruta: string) => render(<MemoryRouter initialEntries={[ruta]}><App /></MemoryRouter>);
afterEach(() => { cleanup(); estado.sesion = null; });

describe("Portada", () => {
  it("es pública y enlaza a Términos, Privacidad y Entrar", async () => {
    abrir("/");
    await screen.findByRole("heading", { level: 1, name: "Todas tus redes en un solo reporte" });
    const destinos = screen.getAllByRole("link").map((a) => a.getAttribute("href"));
    expect(destinos).toEqual(expect.arrayContaining(["/terminos/", "/politica-privacidad/", "/entrar"]));
  });
  it.each(["/entrar", "/banco-amazonas", "/admin"])("%s sin sesión muestra el acceso, no la portada", async (ruta) => {
    abrir(ruta);
    await screen.findByRole("button", { name: "Entrar con Google" });
    expect(screen.queryByRole("heading", { level: 1 })).toBeNull();
  });
  it.each(["/", "/entrar"])("%s con sesión lleva al inicio", async (ruta) => {
    estado.sesion = { user: {} };
    abrir(ruta);
    await screen.findByText("inicio con sesión");
  });
});
