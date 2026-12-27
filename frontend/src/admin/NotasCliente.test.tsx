// @vitest-environment jsdom
import { cleanup, configure, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { api, ErrorApi } from "../lib/api";
import { NotasCliente } from "./NotasCliente";

configure({ asyncUtilTimeout: 8000 });
vi.setConfig({ testTimeout: 20000 });
vi.mock("../lib/supabase", () => ({ supabase: { auth: { getSession: async () => ({ data: { session: null } }) } } }));

const nota = { id: 5, mes: "2026-11-01", plataforma: "meta_ig", texto: "El pico del 12 fue por el sorteo", origen: "Claude de Luis", creada_por: "equipo@geeks.test", creada_en: "2026-12-27T15:00:00Z" };
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

test("muestra las notas y borra con confirmación", async () => {
  const leer = vi.spyOn(api.admin, "notas").mockResolvedValue([nota]);
  const borrar = vi.spyOn(api.admin, "notaBorrar").mockResolvedValue({ estado: "ok" });
  const confirmar = vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValue(true);
  render(<NotasCliente clienteId={7} />);
  await screen.findByText(nota.texto);
  // El mes no se corre por la zona horaria.
  expect(screen.getByText(/Noviembre de 2026 · Instagram/i)).toBeTruthy();
  expect(screen.getByText(/Claude de Luis/)).toBeTruthy();
  const boton = screen.getByRole("button", { name: /Borrar la nota «El pico del 12/ });
  fireEvent.click(boton);
  expect(borrar).not.toHaveBeenCalled();
  expect(confirmar.mock.calls[0][0]).toMatch(/«El pico del 12.*Noviembre de 2026 · Instagram/);
  leer.mockRejectedValue(new ErrorApi(500, ""));
  fireEvent.click(boton);
  await waitFor(() => expect(borrar).toHaveBeenCalledWith(7, 5));
  await screen.findByText("Nota borrada.");
  expect(screen.getByText(/no tiene notas/)).toBeTruthy();
});

test("si no se pudo leer, lo dice", async () => {
  vi.spyOn(api.admin, "notas").mockRejectedValue(new ErrorApi(500, ""));
  render(<NotasCliente clienteId={7} />);
  expect((await screen.findByRole("alert")).textContent).toMatch(/No se pudieron leer las notas/);
});

test("si no se pudo borrar, lo dice, lleva el foco al aviso y conserva la nota", async () => {
  vi.spyOn(api.admin, "notas").mockResolvedValue([nota]);
  vi.spyOn(api.admin, "notaBorrar").mockRejectedValue(new ErrorApi(500, ""));
  vi.spyOn(window, "confirm").mockReturnValue(true);
  render(<NotasCliente clienteId={7} />);
  fireEvent.click(await screen.findByRole("button", { name: /Borrar la nota/ }));
  const alerta = await screen.findByRole("alert");
  expect(alerta.textContent).toMatch(/No se pudo borrar/);
  await waitFor(() => expect(document.activeElement?.contains(alerta)).toBe(true));
  expect(document.activeElement).not.toBe(document.body);
  expect(screen.getByText(nota.texto)).toBeTruthy();
});
