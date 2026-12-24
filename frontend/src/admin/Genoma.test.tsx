// @vitest-environment jsdom
import { cleanup, configure, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { api, ErrorApi } from "../lib/api";
import { Genoma } from "./Genoma";

configure({ asyncUtilTimeout: 8000 }); // con el equipo cargado, 1 s no basta
vi.setConfig({ testTimeout: 20000 });
vi.mock("../lib/supabase", () => ({ supabase: { auth: { getSession: async () => ({ data: { session: null } }) } } }));

const marca = { id: 102, nombre: "Banco", activo: true, visible_cliente: false, publicaciones: 40, clasificadas: 38, revisadas: 3, informe_en: null };
const siguiente = { id: 7, caption: "Ahorra hoy", permalink: "https://instagram.com/p/a", tipo: "reel", plataforma: "meta_ig", publicado_en: "2026-11-03T15:00:00Z", thumbnail_url: "https://x.test/a.jpg" };
const revision = { siguiente, revisadas: 3, meta: 30, acuerdos: { tema: 0.5, tono: 1, tiene_rostro: 1, tiene_texto_img: 1, tipo_cta: 1 }, acuerdo_minimo: 0.8 };
const ia = { tema: "promocional", tono: "informativo", tiene_rostro: true, tiene_texto_img: false, tipo_cta: "suave" };

beforeEach(() => {
  vi.spyOn(api.admin, "genoma").mockResolvedValue({ marcas: [marca], meta_revision: 30 } as never);
  vi.spyOn(api.admin, "genomaRevision").mockResolvedValue(revision as never);
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

const elegir = (nombre: string) => fireEvent.click(screen.getByRole("radio", { name: nombre }));

test("exige las cinco respuestas, guarda y muestra en qué difirió la IA", async () => {
  const guardar = vi.spyOn(api.admin, "genomaEtiquetar").mockResolvedValue({ ia } as never);
  render(<Genoma />);
  const boton = await screen.findByRole("button", { name: "Guardar y ver la siguiente" });
  elegir("Educativo"); elegir("Informativo"); elegir("Sí, hay un rostro"); elegir("No lleva texto");
  fireEvent.submit(boton.closest("form")!);
  expect(guardar).not.toHaveBeenCalled();
  elegir("Suave");
  fireEvent.submit(boton.closest("form")!);
  await waitFor(() => expect(guardar).toHaveBeenCalledWith(102, 7, { ...ia, tema: "educativo" }));
  expect(await screen.findByText(/Tema: la IA dijo «Promocional»/)).toBeTruthy();
});

test("marca el atributo con acuerdo menor al mínimo", async () => {
  render(<Genoma />);
  expect(await screen.findByText("50 % · bajo el mínimo")).toBeTruthy();
  cleanup();
  vi.spyOn(api.admin, "genomaRevision").mockResolvedValue({ ...revision, revisadas: 30 } as never);
  render(<Genoma />);
  expect(await screen.findByText("50 % · no se usa")).toBeTruthy();
});

test("si la portada no carga ofrece abrir la publicación", async () => {
  render(<Genoma />);
  fireEvent.error(await screen.findByRole("img", { name: "Portada de la publicación" }));
  expect(screen.getByText(/Portada no disponible/)).toBeTruthy();
});

test("Revisar lleva a la revisión aunque la marca ya esté elegida", async () => {
  render(<Genoma />);
  fireEvent.click(await screen.findByRole("button", { name: "Revisar" }));
  await waitFor(() => expect(document.activeElement?.textContent).toContain("Revisar a mano: Banco"));
});

test("con la revisión completa invita a recalcular y confirma el resultado", async () => {
  vi.spyOn(api.admin, "genomaRevision").mockResolvedValue({ ...revision, revisadas: 30 } as never);
  const recalcular = vi.spyOn(api.admin, "genomaRecalcular").mockResolvedValue({ estado: "calculado" });
  render(<Genoma />);
  fireEvent.click(await screen.findByRole("button", { name: "Recalcular el informe" }));
  await waitFor(() => expect(recalcular).toHaveBeenCalledWith(102));
  expect(await screen.findByText("Informe de Banco recalculado.")).toBeTruthy();
});

test("muestra el error si no se puede guardar", async () => {
  vi.spyOn(api.admin, "genomaConfigurar").mockRejectedValue(new ErrorApi(409, "Faltan 27 publicaciones por revisar"));
  render(<Genoma />);
  fireEvent.click(await screen.findByRole("checkbox", { name: "Visible para el cliente: Banco" }));
  expect((await screen.findByRole("alert")).textContent).toContain("Faltan 27");
});
