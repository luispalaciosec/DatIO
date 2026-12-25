// @vitest-environment jsdom
import { cleanup, configure, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { api, ErrorApi } from "../lib/api";
import { MetasCliente } from "./MetasCliente";

configure({ asyncUtilTimeout: 8000 });
vi.setConfig({ testTimeout: 20000 });
vi.mock("../lib/supabase", () => ({ supabase: { auth: { getSession: async () => ({ data: { session: null } }) } } }));

const meta = { id: 9, plataforma: "meta_ig", metrica: "interacciones", nombre: "Interacciones", unidad: "conteo", agregacion: "suma", valor: 5000, acumulado: 2000, avance: 40, proyeccion: 3100, corte: "2026-12-20", estado: "en_riesgo" };
const opcion = (plataforma: string, metrica: string, nombre: string) => ({ plataforma, metrica, nombre, unidad: "conteo" });
const datos = { metas: [meta], opciones: [opcion("meta_ig", "interacciones", "Interacciones"), opcion("meta_ig", "alcance", "Alcance"), opcion("tiktok", "seguidores", "Seguidores")] };
beforeEach(() => { vi.spyOn(api.admin, "metas").mockResolvedValue(datos as never); });
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

test("agrega una meta y no ofrece la que ya existe", async () => {
  const crear = vi.spyOn(api.admin, "metaCrear").mockRejectedValueOnce(new ErrorApi(409, "Ya hay una meta")).mockResolvedValue({ id: 10 });
  render(<MetasCliente clienteId={102} />);
  const metrica = await screen.findByLabelText("Métrica") as HTMLSelectElement;
  expect([...metrica.options].map((o) => o.text)).toEqual(["Alcance"]);
  fireEvent.change(screen.getByLabelText("Red"), { target: { value: "tiktok" } });
  expect([...metrica.options].map((o) => o.text)).toEqual(["Seguidores"]);
  fireEvent.change(screen.getByLabelText("Meta al mes"), { target: { value: "12.000" } });
  const form = screen.getByRole("button", { name: "Agregar meta" }).closest("form")!;
  fireEvent.submit(form);
  const aviso = await screen.findByRole("alert");
  expect(aviso.textContent).toBe("Ya hay una meta");
  expect(form.contains(aviso)).toBe(true);
  fireEvent.submit(form);
  await waitFor(() => expect(crear).toHaveBeenLastCalledWith(102, { plataforma: "tiktok", metrica: "seguidores", valor: 12000 }));
});

test("cambia el valor y quita una meta con confirmación", async () => {
  const cambiar = vi.spyOn(api.admin, "metaCambiar").mockResolvedValue({ estado: "guardado" });
  const eliminar = vi.spyOn(api.admin, "metaEliminar").mockResolvedValue({ estado: "eliminada" });
  const confirmar = vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValue(true);
  render(<MetasCliente clienteId={102} />);
  fireEvent.click(await screen.findByRole("button", { name: /Cambiar la meta de Interacciones/ }));
  let campo = screen.getByLabelText("Nuevo valor");
  fireEvent.change(campo, { target: { value: "mil" } });
  fireEvent.submit(campo.closest("form")!);
  expect(campo.closest("form")!.contains(screen.getByRole("alert"))).toBe(true);
  expect(campo.getAttribute("aria-invalid")).toBe("true");
  fireEvent.click(screen.getByRole("button", { name: "Cancelar" }));
  expect(screen.queryByRole("alert")).toBeNull();
  const abrir = await screen.findByRole("button", { name: /Cambiar la meta de Interacciones/ });
  await waitFor(() => expect(document.activeElement).toBe(abrir));
  fireEvent.click(abrir);
  campo = screen.getByLabelText("Nuevo valor");
  fireEvent.change(campo, { target: { value: "4.000" } });
  fireEvent.submit(campo.closest("form")!);
  await waitFor(() => expect(cambiar).toHaveBeenCalledWith(102, 9, 4000));
  const quitar = await screen.findByRole("button", { name: /Quitar la meta de Interacciones/ });
  await waitFor(() => expect(quitar.hasAttribute("disabled")).toBe(false));
  fireEvent.click(quitar);
  expect(eliminar).not.toHaveBeenCalled();
  fireEvent.click(quitar);
  await waitFor(() => expect(eliminar).toHaveBeenCalledWith(102, 9));
  expect(confirmar).toHaveBeenCalledTimes(2);
});
