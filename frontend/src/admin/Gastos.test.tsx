// @vitest-environment jsdom
import { cleanup, configure, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { api, ErrorApi } from "../lib/api";
import { Gastos } from "./Gastos";

configure({ asyncUtilTimeout: 8000 });
vi.setConfig({ testTimeout: 20000 });
vi.mock("../lib/supabase", () => ({ supabase: { auth: { getSession: async () => ({ data: { session: null } }) } } }));

const datos = {
  clientes: [
    { id: 102, nombre: "Banco", activo: true, ia: 0.004, llamadas_ia: 12, ia_sin_costo: 2, apify: 1.5, fijos: 20, total: 21.504 },
    { id: 46, nombre: "Geeks", activo: true, ia: 0, llamadas_ia: 0, ia_sin_costo: 0, apify: 0, fijos: 20, total: 20 },
  ],
  servicios: [{ id: 1, nombre: "Railway", costo_mensual_usd: 40, desde: "2026-12-01", hasta: null }],
  totales: { ia: 0.004, apify: 1.5, fijos: 40, total: 41.504 },
  ia_por_tarea: [{ tarea: "clasificacion", modelo: "claude-haiku-5-5", llamadas: 12, tokens_entrada: 1000, tokens_salida: 200, costo: 0.004 }],
  modelos: { clasificacion: "claude-haiku-5-5", narrativa: "claude-sonnet-5-6" },
  apify_configurado: true,
};
beforeEach(() => { vi.spyOn(api.admin, "gastos").mockResolvedValue(datos as never); });
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

test("muestra el gasto de cada cliente y no redondea a cero lo que sí costó", async () => {
  render(<Gastos />);
  const fila = (await screen.findByRole("rowheader", { name: "Banco" })).closest("tr")!;
  expect(within(fila).getByText(/menos de/)).toBeTruthy();
  expect(within(fila).getByText(/2 llamadas sin precio/)).toBeTruthy();
  expect(screen.getByText("claude-sonnet-5-6")).toBeTruthy();
});

test("agrega un servicio con coma decimal y muestra el error del servidor", async () => {
  const crear = vi.spyOn(api.admin, "gastosCrearServicio").mockRejectedValueOnce(new ErrorApi(422, "Monto inválido")).mockResolvedValue({ id: 2 } as never);
  render(<Gastos />);
  fireEvent.change(await screen.findByLabelText("Servicio"), { target: { value: "Supabase" } });
  fireEvent.change(screen.getByLabelText("USD al mes"), { target: { value: "25,50" } });
  const boton = screen.getByRole("button", { name: "Agregar servicio" });
  fireEvent.submit(boton.closest("form")!);
  expect((await screen.findByRole("alert")).textContent).toBe("Monto inválido");
  fireEvent.submit(boton.closest("form")!);
  await waitFor(() => expect(crear).toHaveBeenLastCalledWith(expect.objectContaining({ nombre: "Supabase", costo_mensual_usd: 25.5 })));
});
