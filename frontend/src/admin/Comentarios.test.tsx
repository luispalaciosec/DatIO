// @vitest-environment jsdom
import { cleanup, configure, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { Comentarios as Bloque } from "../bloques/Comentarios";
import { api, ErrorApi } from "../lib/api";
import { Comentarios } from "./Comentarios";

configure({ asyncUtilTimeout: 8000 });
vi.setConfig({ testTimeout: 20000 });
vi.mock("../lib/supabase", () => ({ supabase: { auth: { getSession: async () => ({ data: { session: null } }) } } }));

const marca = { id: 102, nombre: "Banco", activo: true, visible_cliente: false, comentarios: 40, clasificados: 38, revisados: 3, pendientes: 1 };
const ficha = { id: 7, texto: "La app no abre", publicado_en: "2026-12-20T15:00:00Z", plataforma: "meta_ig", permalink: "https://instagram.com/p/a", publicacion: "Ahorra hoy" };
const ia = { sentimiento: "negativo", tema: "queja", requiere_respuesta: true };

beforeEach(() => {
  vi.spyOn(api.admin, "comentarios").mockResolvedValue({ marcas: [marca], meta_revision: 50 } as never);
  vi.spyOn(api.admin, "comentariosPendientes").mockResolvedValue({ total: 1, comentarios: [{ ...ficha, ...ia }] } as never);
  vi.spyOn(api.admin, "comentariosRevision").mockResolvedValue({ siguiente: { ...ficha, id: 8, texto: "Buen servicio" }, revisados: 3, meta: 50, acuerdos: { sentimiento: 1, tema: 0.67, requiere_respuesta: 1 }, acuerdo_minimo: 0.8 } as never);
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

const abrirRevision = async () => fireEvent.click(await screen.findByRole("button", { name: "Revisar a la IA: Banco" }));

test("la revisión a ciegas no comparte pantalla con lo que dijo la IA", async () => {
  render(<Comentarios />);
  expect(await screen.findByText("Negativo · Queja")).toBeTruthy();
  await abrirRevision();
  const titulo = await screen.findByRole("heading", { name: "Revisar a la IA: Banco" });
  await waitFor(() => expect(document.activeElement).toBe(titulo));
  expect(screen.queryByText("Negativo · Queja")).toBeNull();
  expect(screen.getByText(/hacen falta 50 comentarios revisados y 80 % de acuerdo/)).toBeTruthy();
});

test("sin nada clasificado no dice que la revisión terminó", async () => {
  vi.spyOn(api.admin, "comentarios").mockResolvedValue({ marcas: [{ ...marca, clasificados: 0 }], meta_revision: 50 } as never);
  vi.spyOn(api.admin, "comentariosRevision").mockResolvedValue({ siguiente: null, revisados: 0, meta: 50, acuerdos: {}, acuerdo_minimo: 0.8 } as never);
  render(<Comentarios />);
  await abrirRevision();
  expect(await screen.findByText(/Todavía no hay comentarios clasificados/)).toBeTruthy();
});

test("el error al atender sale en la fila del comentario", async () => {
  vi.spyOn(api.admin, "comentariosAtender").mockRejectedValue(new ErrorApi(500, "No se pudo guardar"));
  render(<Comentarios />);
  const boton = await screen.findByRole("button", { name: "Ya está atendido" });
  fireEvent.click(boton);
  expect(boton.closest("li")!.contains(await screen.findByRole("alert"))).toBe(true);
});

test("marca un comentario como atendido y permite deshacerlo", async () => {
  const atender = vi.spyOn(api.admin, "comentariosAtender").mockResolvedValue({ estado: "guardado" });
  render(<Comentarios />);
  fireEvent.click(await screen.findByRole("button", { name: "Ya está atendido" }));
  const deshacer = await screen.findByRole("button", { name: "Deshacer" });
  await waitFor(() => expect(document.activeElement).toBe(deshacer));
  fireEvent.click(deshacer);
  expect(await screen.findByText("La app no abre")).toBeTruthy();
  await waitFor(() => expect(atender.mock.calls).toEqual([[102, 7, true], [102, 7, false]]));
});

test("corregir parte de lo que dijo la IA y no cuenta como revisión a ciegas", async () => {
  const guardar = vi.spyOn(api.admin, "comentariosEtiquetar").mockResolvedValue({ ia } as never);
  render(<Comentarios />);
  fireEvent.click(await screen.findByRole("button", { name: "Corregir a la IA" }));
  const form = screen.getByRole("button", { name: "Guardar corrección" }).closest("form")!;
  expect((within(form).getByRole("radio", { name: "Queja" }) as HTMLInputElement).checked).toBe(true);
  fireEvent.click(within(form).getByRole("radio", { name: "Neutro" }));
  fireEvent.submit(form);
  await waitFor(() => expect(guardar).toHaveBeenCalledWith(102, 7, { ...ia, sentimiento: "neutro" }, false));
  expect(await screen.findByText("Neutro · Queja")).toBeTruthy();
});

test("la revisión a ciegas exige todo y luego dice en qué difirió la IA", async () => {
  const guardar = vi.spyOn(api.admin, "comentariosEtiquetar").mockResolvedValue({ ia } as never);
  render(<Comentarios />);
  await abrirRevision();
  const form = (await screen.findByRole("button", { name: "Guardar y ver el siguiente" })).closest("form")!;
  fireEvent.click(within(form).getByRole("radio", { name: "Positivo" }));
  fireEvent.submit(form);
  expect(guardar).not.toHaveBeenCalled();
  expect(screen.getByRole("alert").textContent).toMatch(/tres preguntas/);
  fireEvent.click(within(form).getByRole("radio", { name: "Queja" }));
  fireEvent.click(within(form).getByRole("radio", { name: "Sí, responder" }));
  fireEvent.submit(form);
  await waitFor(() => expect(guardar).toHaveBeenCalledWith(102, 8, { ...ia, sentimiento: "positivo" }, true));
  expect(await screen.findByText("Guardado. Sentimiento: La IA dijo «Negativo».")).toBeTruthy();
});

test("muestra por qué no se puede hacer visible", async () => {
  vi.spyOn(api.admin, "comentariosConfigurar").mockRejectedValue(new ErrorApi(409, "Faltan 47 comentarios por revisar"));
  render(<Comentarios />);
  fireEvent.click(await screen.findByRole("checkbox", { name: "Visible para el cliente: Banco" }));
  expect((await screen.findByRole("alert")).textContent).toMatch(/Faltan 47/);
});

test("el bloque del reporte dice los porcentajes y no los da con pocos comentarios", () => {
  const datos = { total: 20, minimo: 20, spam: 2, sentimientos: [{ sentimiento: "positivo", n: 5, porcentaje: 25 }, { sentimiento: "neutro", n: 0, porcentaje: 0 }, { sentimiento: "negativo", n: 15, porcentaje: 75 }], temas: [{ tema: "queja", n: 15 }], ejemplos: [{ sentimiento: "negativo", texto: "La app no abre", publicado_en: "2026-12-20T15:00:00Z", permalink: null }] };
  const { rerender } = render(<Bloque respuesta={{ datos } as never} />);
  expect(screen.getByText(/20 comentarios de estas fechas, sin contar 2 de spam/)).toBeTruthy();
  expect(screen.getAllByRole("listitem").some((l) => /75\s%.*Negativos/.test(l.textContent!))).toBe(true);
  rerender(<Bloque respuesta={{ datos: { ...datos, total: 8, sentimientos: [], temas: [], ejemplos: [] } } as never} />);
  expect(screen.getByText(/Hacen falta 20/)).toBeTruthy();
});
