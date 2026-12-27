// @vitest-environment jsdom
import { cleanup, configure, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { api, ErrorApi } from "../lib/api";
import { LlavesCliente } from "./LlavesCliente";

configure({ asyncUtilTimeout: 8000 });
vi.setConfig({ testTimeout: 20000 });
vi.mock("../lib/supabase", () => ({ supabase: { auth: { getSession: async () => ({ data: { session: null } }) } } }));

const base = { prefijo: "datio_ab12", permisos: ["read:metricas"], creada_por: "equipo@geeks.test", creada_en: "2026-12-26T15:00:00Z", vence_en: "2027-12-26T15:00:00Z", ultimo_uso: null, revocada_por: null, revocada_en: null };
const activa = { ...base, id: 1, nombre: "n8n", estado: "activa" };
const revocada = { ...base, id: 2, nombre: "Vieja", estado: "revocada", revocada_por: "otra@geeks.test", revocada_en: "2026-12-27T15:00:00Z" };
const con = (llaves: unknown[], bloqueo: string | null = null) => vi.spyOn(api.admin, "llaves").mockResolvedValue({ llaves, bloqueo } as never);
const LLAVE = "datio_una-llave-completa";

const cambio = { id: 9, creada_en: "2026-12-27T15:00:00Z", accion: "add_report_note", persona: "equipo@geeks.test", llave: "n8n", resumen: "El pico fue por el sorteo" };
const cambios = (lista: unknown[]) => vi.spyOn(api.admin, "cambios").mockResolvedValue(lista as never);

beforeEach(() => { con([activa, revocada]); cambios([]); });
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

async function crearUna() {
  fireEvent.change(await screen.findByLabelText("Nombre"), { target: { value: "Claude de Luis" } });
  fireEvent.click(screen.getByLabelText("Reporte"));
  fireEvent.submit(screen.getByRole("button", { name: "Crear llave" }).closest("form")!);
  return await screen.findByLabelText("Llave nueva") as HTMLInputElement;
}

test("crea una llave, la muestra una vez y la copia", async () => {
  const crear = vi.spyOn(api.admin, "llaveCrear").mockResolvedValue({ id: 3, llave: LLAVE, vence_en: base.vence_en });
  const escribir = vi.fn().mockResolvedValue(undefined);
  vi.stubGlobal("navigator", { clipboard: { writeText: escribir } });
  render(<LlavesCliente clienteId={7} />);
  const campo = await crearUna();
  expect(crear).toHaveBeenCalledWith(7, { nombre: "Claude de Luis", permisos: ["read:metricas", "read:reporte"] });
  expect(campo.value).toBe(LLAVE);
  expect(document.getElementById(campo.getAttribute("aria-describedby")!)!.textContent).toMatch(/cambias de pestaña/);
  // Crear otra ahora borraría de la pantalla una llave que quizá no se ha guardado.
  expect(screen.queryByRole("button", { name: "Crear llave" })).toBeNull();
  await waitFor(() => expect(document.activeElement).toBe(campo));
  fireEvent.click(screen.getByRole("button", { name: "Copiar llave" }));
  await screen.findByText("Copiada");
  expect(escribir).toHaveBeenCalledWith(LLAVE);
  fireEvent.click(screen.getByRole("button", { name: "Ya la guardé" }));
  expect(screen.queryByLabelText("Llave nueva")).toBeNull();
  expect(document.body.innerHTML).not.toContain(LLAVE);
  expect(screen.getByRole("button", { name: "Crear llave" })).toBeTruthy();
});

test("si no se puede copiar, lo dice y deja la llave seleccionada", async () => {
  vi.spyOn(api.admin, "llaveCrear").mockResolvedValue({ id: 3, llave: LLAVE, vence_en: base.vence_en });
  vi.stubGlobal("navigator", {});
  render(<LlavesCliente clienteId={7} />);
  const campo = await crearUna();
  fireEvent.click(screen.getByRole("button", { name: "Copiar llave" }));
  await screen.findByText(/No se pudo copiar/);
  expect([campo.selectionStart, campo.selectionEnd]).toEqual([0, LLAVE.length]);
});

test("pide al menos un permiso y muestra el error del servidor junto al formulario", async () => {
  const crear = vi.spyOn(api.admin, "llaveCrear").mockRejectedValue(new ErrorApi(500, "Falló"));
  render(<LlavesCliente clienteId={7} />);
  const nombre = await screen.findByLabelText("Nombre");
  const form = screen.getByRole("button", { name: "Crear llave" }).closest("form")!;
  fireEvent.submit(form);
  expect((await within(form).findByRole("alert")).textContent).toMatch(/Escribe un nombre/);
  expect(document.activeElement).toBe(nombre);
  expect(nombre.getAttribute("aria-invalid")).toBe("true");
  fireEvent.change(nombre, { target: { value: "n8n" } });
  fireEvent.click(screen.getByLabelText("Métricas"));
  fireEvent.submit(form);
  expect((await within(form).findByRole("alert")).textContent).toMatch(/al menos/);
  expect(crear).not.toHaveBeenCalled();
  fireEvent.click(within(screen.getByRole("group", { name: "Qué puede leer" })).getByLabelText("Alertas"));
  fireEvent.submit(form);
  await waitFor(() => expect(within(form).getByRole("alert").textContent).toBe("Falló"));
});

test("revoca con confirmación; una revocada ya no se puede revocar", async () => {
  const revocar = vi.spyOn(api.admin, "llaveRevocar").mockResolvedValue({ estado: "revocada" });
  vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValue(true);
  render(<LlavesCliente clienteId={7} />);
  const boton = await screen.findByRole("button", { name: "Revocar la llave n8n" });
  expect(screen.queryByRole("button", { name: "Revocar la llave Vieja" })).toBeNull();
  expect(screen.getByText(/Revocada el 27 dic 2026 por otra@geeks.test/)).toBeTruthy();
  fireEvent.click(boton);
  expect(revocar).not.toHaveBeenCalled();
  fireEvent.click(boton);
  await waitFor(() => expect(revocar).toHaveBeenCalledWith(7, 1));
  await screen.findByText("Llave revocada.");
});

test("un cliente bloqueado no tiene formulario y explica el motivo", async () => {
  con([], "Este cliente es financiero o no tiene sector definido.");
  render(<LlavesCliente clienteId={7} />);
  await screen.findByText(/es financiero/);
  expect(screen.queryByRole("button", { name: "Crear llave" })).toBeNull();
});

test("si algo falla, vuelve a leer la lista: puede haber cambiado", async () => {
  const leer = con([activa]);
  vi.spyOn(api.admin, "llaveRevocar").mockRejectedValue(new ErrorApi(404, "Llave no encontrada o ya revocada"));
  vi.spyOn(window, "confirm").mockReturnValue(true);
  render(<LlavesCliente clienteId={7} />);
  const boton = await screen.findByRole("button", { name: "Revocar la llave n8n" });
  leer.mockResolvedValue({ llaves: [{ ...revocada, id: 1, nombre: "n8n" }], bloqueo: null } as never);
  fireEvent.click(boton);
  expect((await screen.findByRole("alert")).textContent).toMatch(/ya revocada/);
  expect(screen.queryByRole("button", { name: "Revocar la llave n8n" })).toBeNull();
});

test("los permisos de escritura empiezan desmarcados y se piden aparte", async () => {
  const crear = vi.spyOn(api.admin, "llaveCrear").mockResolvedValue({ id: 3, llave: LLAVE, vence_en: base.vence_en });
  render(<LlavesCliente clienteId={7} />);
  const grupo = await screen.findByRole("group", { name: "Qué puede escribir" });
  const casillas = within(grupo).getAllByRole("checkbox") as HTMLInputElement[];
  expect(casillas.map((c) => c.checked)).toEqual([false, false, false, false]);
  fireEvent.click(within(grupo).getByLabelText("Notas internas"));
  await crearUna();
  expect(crear).toHaveBeenCalledWith(7, { nombre: "Claude de Luis", permisos: ["read:metricas", "read:reporte", "write:notas"] });
});

test("muestra qué lee y escribe cada llave, y los cambios que hizo", async () => {
  con([{ ...activa, permisos: ["read:metricas", "write:alertas"] }, { ...activa, id: 4, nombre: "Solo notas", permisos: ["write:notas"] }]);
  cambios([cambio]);
  render(<LlavesCliente clienteId={7} />);
  await screen.findByText(/Lee: Métricas · Escribe: Alertas · Creada por/);
  expect(screen.getByText(/^Escribe: Notas internas · Creada por/)).toBeTruthy();
  const lista = await screen.findByRole("list", { name: "Últimos cambios hechos con las llaves" });
  expect(within(lista).getByText("Nota agregada")).toBeTruthy();
  expect(within(lista).getByText(/El pico fue por el sorteo/)).toBeTruthy();
  expect(within(lista).getByText(/n8n/)).toBeTruthy();
  expect(screen.queryByText(/20 más recientes/)).toBeNull();
  cleanup();
  cambios(Array.from({ length: 20 }, (_, i) => ({ ...cambio, id: i })));
  render(<LlavesCliente clienteId={7} />);
  await screen.findByText(/20 más recientes/);
});

test("si el registro de cambios no carga, lo dice sin esconder las llaves", async () => {
  vi.spyOn(api.admin, "cambios").mockRejectedValue(new ErrorApi(500, "Falló"));
  render(<LlavesCliente clienteId={7} />);
  await screen.findByText(/No se pudo leer el registro/);
  expect(screen.getByRole("button", { name: "Revocar la llave n8n" })).toBeTruthy();
});
