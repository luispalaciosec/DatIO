// @vitest-environment jsdom
import { cleanup, configure, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { api, ErrorApi } from "../lib/api";
import type { ClienteDetalle, CompetidorAdmin } from "../lib/tipos";
import { CompetidoresCliente } from "./CompetidoresCliente";

configure({ asyncUtilTimeout: 8000 });
vi.setConfig({ testTimeout: 20000 });
vi.mock("../lib/supabase", () => ({ supabase: { auth: { getSession: async () => ({ data: { session: null } }) } } }));

const base: CompetidorAdmin = { id: 1, plataforma: "tiktok", plataforma_nombre: "TikTok", nombre: "Bakano", handle: "bakano.ec", logo_url: null, orden: 0, ultimo_snapshot: null, estado_radar: "pausado", fallo_motivo: "no_existe" };
const cliente = (...competidores: Partial<CompetidorAdmin>[]) =>
  ({ id: 7, nombre: "StackIO", competidores: competidores.map((c) => ({ ...base, ...c })) }) as unknown as ClienteDetalle;
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

test("dice qué perfil está mal y permite corregirlo ahí mismo", async () => {
  const editar = vi.spyOn(api.admin, "editarCompetidor").mockResolvedValue({ estado: "ok" });
  const alGuardar = vi.fn();
  render(<CompetidoresCliente cliente={cliente({})} alGuardar={alGuardar} />);
  expect(screen.getByText(/Este perfil no existe/)).toBeTruthy();
  expect(screen.getByText(/Por corregir: TikTok de Bakano\./)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Corregir el TikTok de Bakano" }));
  const campo = screen.getByLabelText("Usuario de Bakano en TikTok") as HTMLInputElement;
  expect(document.activeElement).toBe(campo);
  expect(campo.value).toBe("bakano.ec");
  fireEvent.change(campo, { target: { value: " @bakano " } });
  fireEvent.submit(campo.form!);
  await waitFor(() => expect(editar).toHaveBeenCalledWith(1, { handle: "@bakano" }));
  await waitFor(() => expect(alGuardar).toHaveBeenCalled());
  expect((await screen.findByRole("status")).textContent).toMatch(/próxima captura/);
});

test("si no se pudo corregir, lo dice y conserva lo escrito", async () => {
  vi.spyOn(api.admin, "editarCompetidor").mockRejectedValue(new ErrorApi(409, "Ese competidor ya está en esta red"));
  render(<CompetidoresCliente cliente={cliente({})} alGuardar={vi.fn()} />);
  fireEvent.click(screen.getByRole("button", { name: /Corregir/ }));
  const campo = screen.getByLabelText(/Usuario de Bakano/) as HTMLInputElement;
  fireEvent.change(campo, { target: { value: "otro" } });
  fireEvent.submit(campo.form!);
  expect((await screen.findByRole("alert")).textContent).toMatch(/ya está en esta red/);
  expect(campo.value).toBe("otro");
  expect(document.activeElement).toBe(campo);
  fireEvent.click(screen.getByRole("button", { name: "Cancelar" }));
  expect(document.activeElement).toBe(screen.getByRole("button", { name: /Corregir/ }));
});

test("distingue cada estado sin culpar al perfil", () => {
  render(<CompetidoresCliente alGuardar={vi.fn()} cliente={cliente(
    { id: 1, plataforma: "meta_ig", estado_radar: "ok", fallo_motivo: null, ultimo_snapshot: "2026-12-24" },
    { id: 2, plataforma: "meta_fb", estado_radar: "sin_servicio", fallo_motivo: "sin_credito", ultimo_snapshot: "2026-12-24" },
    { id: 3, plataforma: "tiktok", estado_radar: "fallo", fallo_motivo: "sin_datos" },
    { id: 4, plataforma: "youtube", estado_radar: "sin_soporte", fallo_motivo: null },
    { id: 5, plataforma: "linkedin", estado_radar: "pendiente", fallo_motivo: null },
  )} />);
  const tabla = within(screen.getByRole("table"));
  // La fecha no se corre un día por la zona horaria.
  expect(tabla.getAllByText(/Capturado el 24\/12\/2026/)).toHaveLength(1);
  expect(tabla.getByText(/crédito de Apify/)).toBeTruthy();
  expect(tabla.getByText(/No devolvió datos.*Se reintenta mañana/)).toBeTruthy();
  expect(tabla.getByText(/YouTube todavía no se captura/)).toBeTruthy();
  expect(tabla.getByText(/Sin capturar todavía/)).toBeTruthy();
  expect(screen.queryByText(/Por corregir/)).toBeNull();
});

test("quitar pide confirmación y avisa si falla", async () => {
  const borrar = vi.spyOn(api.admin, "borrarCompetidor").mockRejectedValue(new ErrorApi(500, "Error del servidor"));
  const confirmar = vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValue(true);
  render(<CompetidoresCliente cliente={cliente({})} alGuardar={vi.fn()} />);
  const boton = screen.getByRole("button", { name: "Quitar el TikTok de Bakano" });
  fireEvent.click(boton);
  expect(borrar).not.toHaveBeenCalled();
  expect(confirmar.mock.calls[0][0]).toMatch(/TikTok de Bakano.*historial/);
  fireEvent.click(boton);
  expect((await screen.findByRole("alert")).textContent).toMatch(/No se pudo quitar/);
});

test("no promete captura en una red que aún no se captura, y el aviso no queda pegado", async () => {
  vi.spyOn(api.admin, "editarCompetidor").mockResolvedValue({ estado: "ok" });
  vi.spyOn(api.admin, "borrarCompetidor").mockResolvedValue({ estado: "ok" });
  vi.spyOn(window, "confirm").mockReturnValue(true);
  render(<CompetidoresCliente alGuardar={vi.fn()} cliente={cliente({ plataforma: "youtube", estado_radar: "sin_soporte", fallo_motivo: null })} />);
  fireEvent.click(screen.getByRole("button", { name: /Corregir/ }));
  fireEvent.submit((screen.getByLabelText(/Usuario de Bakano/) as HTMLInputElement).form!);
  const aviso = await screen.findByRole("status");
  expect(aviso.textContent).toMatch(/YouTube todavía no se captura/);
  expect(aviso.textContent).not.toMatch(/próxima captura/);
  fireEvent.click(screen.getByRole("button", { name: /Quitar/ }));
  await waitFor(() => expect(screen.getByRole("status").textContent).toBe("YouTube de Bakano quitado."));
});
