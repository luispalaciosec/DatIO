// @vitest-environment jsdom
import { cleanup, configure, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { api, ErrorApi } from "../lib/api";
import { Asistente } from "./Asistente";

configure({ asyncUtilTimeout: 8000 });
vi.setConfig({ testTimeout: 20000 });
vi.mock("../lib/supabase", () => ({ supabase: { auth: { getSession: async () => ({ data: { session: null } }) } } }));
// jsdom no abre diálogos modales: basta con marcar el atributo.
HTMLDialogElement.prototype.showModal = function () { this.open = true; };
HTMLDialogElement.prototype.close = function () { this.open = false; };

const rango = { desde: "2026-11-01", hasta: "2026-11-30" };
const tabla = { titulo: "Instagram, noviembre", columnas: ["Publicación", "Interacciones"], filas: [["reel del 12 de noviembre de 2026", "77"]], nota: "Se muestran 1 de 1.", detalles: [{ texto: "Ahorra hoy", enlace: "https://red.test/p" }] };
const respuesta = { estado: "respondida", texto: "El mejor reel tuvo 77 interacciones.", tablas: [tabla], avisos: [], restantes: 19 };
const abrir = (tipos = ["tabla_publicaciones"]) => {
  render(<Asistente slug="banco" rango={rango} plataforma="meta_ig" nombreRed="Instagram" tipos={new Set(tipos)} />);
  fireEvent.click(screen.getByRole("button", { name: "Preguntar" }));
};
const preguntar = (texto: string) => {
  fireEvent.change(screen.getByLabelText("Tu pregunta"), { target: { value: texto } });
  fireEvent.click(screen.getByRole("button", { name: "Enviar" }));
};

beforeEach(() => { vi.spyOn(api, "asistente").mockResolvedValue(respuesta as never); });
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

test("responde con el texto y los datos que lo respaldan", async () => {
  abrir();
  preguntar("¿Mi mejor reel?");
  expect(await screen.findByText(respuesta.texto)).toBeTruthy();
  expect(api.asistente).toHaveBeenCalledWith("banco", { pregunta: "¿Mi mejor reel?", plataforma: "meta_ig", ...rango });
  expect(screen.getByRole("table", { name: "Instagram, noviembre" })).toBeTruthy();
  expect(screen.getByRole("link", { name: /Ver publicación/ }).getAttribute("href")).toBe("https://red.test/p");
  expect(screen.getByText(/Quedan 19 preguntas hoy/)).toBeTruthy();
  expect((screen.getByLabelText("Tu pregunta") as HTMLInputElement).value).toBe("");
});

test("al abrir, el cursor queda listo para escribir", () => {
  abrir();
  expect(document.activeElement).toBe(screen.getByLabelText("Tu pregunta"));
});

test("las preguntas de ejemplo dependen de lo que tiene la red y se envían al tocarlas", async () => {
  abrir(["kpi_fila"]);
  expect(screen.queryByRole("button", { name: /mejores publicaciones/ })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: /período anterior/ }));
  expect(await screen.findByText(respuesta.texto)).toBeTruthy();
  await waitFor(() => expect(document.activeElement).toBe(screen.getByLabelText("Tu pregunta")));
});

test("si no hay redacción muestra los datos y lo dice", async () => {
  vi.spyOn(api, "asistente").mockResolvedValue({ ...respuesta, estado: "solo_datos", texto: null, avisos: ["No hay datos de Alcance."] } as never);
  abrir();
  preguntar("¿Mi mejor reel?");
  expect(await screen.findByText(/Esta vez no hay explicación escrita/)).toBeTruthy();
  expect(screen.getByText("No hay datos de Alcance.")).toBeTruthy();
  expect(screen.getByRole("table")).toBeTruthy();
});

test("un error se explica en su pregunta y se puede reintentar", async () => {
  vi.spyOn(api, "asistente").mockRejectedValueOnce(new ErrorApi(503, "El asistente no está disponible"));
  abrir();
  preguntar("¿Mi mejor reel?");
  expect((await screen.findByRole("alert")).textContent).toContain("no está disponible");
  fireEvent.click(screen.getByRole("button", { name: "Intentar de nuevo" }));
  expect(await screen.findByText(respuesta.texto)).toBeTruthy();
  expect(screen.queryByRole("alert")).toBeNull();
  expect(screen.getAllByText("¿Mi mejor reel?")).toHaveLength(1);
});

test("en pantallas táctiles no abre el teclado: el foco va al título y a la pregunta", async () => {
  vi.stubGlobal("matchMedia", () => ({ matches: false }));
  abrir();
  expect(document.activeElement).toBe(screen.getByRole("heading", { name: "Pregunta a tus datos" }));
  preguntar("¿Mi mejor reel?");
  expect(document.activeElement).toBe(screen.getByRole("heading", { name: "¿Mi mejor reel?" }));
  expect(await screen.findByText(respuesta.texto)).toBeTruthy();
});

test("al llegar al límite del día lo dice y deja de aceptar preguntas", async () => {
  const limite = "Ya se usaron las 20 preguntas de hoy. Podrás preguntar de nuevo mañana.";
  vi.spyOn(api, "asistente").mockResolvedValue({ estado: "limite", texto: limite, tablas: [], avisos: [], restantes: 0 } as never);
  abrir();
  preguntar("¿Mi mejor reel?");
  expect(await screen.findByText(limite)).toBeTruthy();
  expect(screen.queryByLabelText("Tu pregunta")).toBeNull();
  expect(screen.queryByRole("button", { name: "Intentar de nuevo" })).toBeNull();
  expect(document.activeElement).toBe(screen.getByRole("heading", { name: "¿Mi mejor reel?" }));
});

test("un error sin explicación útil dice qué hacer", async () => {
  vi.spyOn(api, "asistente").mockRejectedValueOnce(new ErrorApi(500, ""));
  abrir();
  preguntar("¿Mi mejor reel?");
  expect((await screen.findByRole("alert")).textContent).toContain("Intenta de nuevo en unos minutos");
});

test("la introducción solo ofrece lo que tiene la red y dice qué fechas usa", () => {
  abrir(["kpi_fila", "metas"]);
  expect(screen.getByText(/Pregunta por las métricas o metas de este reporte/).textContent).toMatch(/datos de Instagram, del .*nov.* al .*nov/);
});
