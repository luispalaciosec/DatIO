// @vitest-environment jsdom
import { cleanup, configure, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { act } from "react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, test, vi } from "vitest";
import { api, ErrorApi } from "../lib/api";
import { PorAprobar } from "./PorAprobar";

configure({ asyncUtilTimeout: 3000 });
vi.setConfig({ testTimeout: 20000 });
vi.mock("../lib/supabase", () => ({ supabase: { auth: { getSession: async () => ({ data: { session: null } }) } } }));

const una = {
  id: 3, cliente_id: 7, cliente: "Marca Uno", periodo: "2026-11-01", motivo: "La gerencia lo pidió", persona: "equipo@geeks.test", llave: "Claude de Luis",
  creada_en: new Date().toISOString(), vence_en: new Date(Date.now() + 20 * 3600e3).toISOString(), slug: "marca-uno", destinatarios: ["ana@marca.test", "beto@marca.test"], ultimo_envio: null as string | null, envio_incierto: null as string | null,
};
const abrir = (alLeer = () => {}) => render(<MemoryRouter><PorAprobar alLeer={alLeer} /></MemoryRouter>);
const enviado = { estado: "enviado" as const, destinatarios: una.destinatarios, mensaje: null };
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

test("muestra lo necesario para decidir y envía solo tras confirmar", async () => {
  vi.spyOn(api.admin, "propuestas").mockResolvedValue([una]);
  const aprobar = vi.spyOn(api.admin, "propuestaAprobar").mockResolvedValue(enviado);
  const confirmar = vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValue(true);
  abrir();
  // El mes no se corre por la zona horaria.
  await screen.findByText(/reporte de noviembre de 2026 a Marca Uno/i);
  for (const t of [/La gerencia lo pidió/, /Motivo, según el agente/, /Llegaría a 2 personas/, /Claude de Luis/, /Vence/]) expect(screen.getByText(t)).toBeTruthy();
  expect(screen.getAllByRole("listitem").map((li) => li.textContent)).toContain("beto@marca.test");
  expect(screen.queryByText(/ya se le envió/i)).toBeNull();
  expect(screen.getByRole("link", { name: /Revisar el reporte/ }).getAttribute("href")).toBe("/marca-uno?desde=2026-11-01&hasta=2026-11-30");
  const boton = screen.getByRole("button", { name: /Aprobar y enviar/ });
  fireEvent.click(boton);
  expect(aprobar).not.toHaveBeenCalled();
  expect(confirmar.mock.calls[0][0]).toMatch(/noviembre de 2026 a Marca Uno[^]*\nana@marca.test\nbeto@marca.test\n/);
  fireEvent.click(boton);
  await screen.findByText(/Marca Uno, noviembre de 2026: enviado a ana@marca.test, beto@marca.test/);
  expect(aprobar).toHaveBeenCalledWith(3, una.destinatarios);
  expect(screen.queryByRole("button", { name: /Aprobar/ })).toBeNull();
  await waitFor(() => expect(document.activeElement?.textContent).toMatch(/enviado a/));
});

test("rechazar no envía nada", async () => {
  vi.spyOn(api.admin, "propuestas").mockResolvedValue([una]);
  const aprobar = vi.spyOn(api.admin, "propuestaAprobar");
  const rechazar = vi.spyOn(api.admin, "propuestaRechazar").mockResolvedValue({ estado: "rechazada" });
  abrir();
  fireEvent.click(await screen.findByRole("button", { name: /Rechazar/ }));
  await screen.findByText(/Marca Uno, noviembre de 2026: propuesta rechazada/);
  expect(rechazar).toHaveBeenCalledWith(3);
  expect(aprobar).not.toHaveBeenCalled();
});

test("avisa si ese mes ya se envió", async () => {
  vi.spyOn(api.admin, "propuestas").mockResolvedValue([{ ...una, ultimo_envio: "2026-12-01T11:12:00Z" }]);
  abrir();
  await screen.findByText(/Este mes ya se le envió/i);
  const confirmar = vi.spyOn(window, "confirm").mockReturnValue(false);
  fireEvent.click(screen.getByRole("button", { name: /Aprobar/ }));
  expect(confirmar.mock.calls[0][0]).toMatch(/ya se le envió/);
});

test("avisa si hubo un envío sin confirmar", async () => {
  vi.spyOn(api.admin, "propuestas").mockResolvedValue([{ ...una, envio_incierto: "2026-12-01T11:12:00Z" }]);
  const confirmar = vi.spyOn(window, "confirm").mockReturnValue(false);
  abrir();
  await screen.findByText(/envío de este mes sin confirmar.*Puede que el cliente ya lo tenga/);
  fireEvent.click(screen.getByRole("button", { name: /Aprobar/ }));
  expect(confirmar.mock.calls[0][0]).toMatch(/sin confirmar/);
});

test("si no se pudo enviar, dice por qué y vuelve a leer la lista", async () => {
  const leer = vi.spyOn(api.admin, "propuestas").mockResolvedValueOnce([una]).mockResolvedValue([{ ...una, destinatarios: ["ana@marca.test"] }]);
  vi.spyOn(api.admin, "propuestaAprobar").mockRejectedValue(new ErrorApi(409, "Cambiaron los destinatarios"));
  vi.spyOn(window, "confirm").mockReturnValue(true);
  abrir();
  fireEvent.click(await screen.findByRole("button", { name: /Aprobar/ }));
  expect((await screen.findByRole("alert")).textContent).toMatch(/Cambiaron los destinatarios/);
  await waitFor(() => expect(leer).toHaveBeenCalledTimes(2));
  await waitFor(() => expect(screen.queryByText("beto@marca.test")).toBeNull());
});

test("sin propuestas no ocupa espacio, y si no se pueden leer lo dice", async () => {
  const leer = vi.spyOn(api.admin, "propuestas").mockResolvedValue([]);
  abrir();
  await waitFor(() => expect(leer).toHaveBeenCalled());
  expect(screen.queryByRole("heading")).toBeNull();
  cleanup();
  leer.mockRejectedValue(new ErrorApi(500, ""));
  abrir();
  expect((await screen.findByRole("alert")).textContent).toMatch(/No se pudieron leer las propuestas/);
});

test("mientras envía lo dice junto al botón, sin perder el foco ni repetir el envío", async () => {
  vi.spyOn(api.admin, "propuestas").mockResolvedValue([una]);
  let terminar = (_: typeof enviado) => {};
  const aprobar = vi.spyOn(api.admin, "propuestaAprobar").mockReturnValue(new Promise((r) => { terminar = r; }));
  vi.spyOn(window, "confirm").mockReturnValue(true);
  abrir();
  const boton = await screen.findByRole("button", { name: /Aprobar/ });
  boton.focus(); fireEvent.click(boton);
  const tarjeta = boton.closest("li")!;
  await waitFor(() => expect(tarjeta.textContent).toMatch(/Puede tardar un minuto. No cierres esta página/));
  expect(document.activeElement).toBe(boton);
  fireEvent.click(boton); fireEvent.click(screen.getByRole("button", { name: /Rechazar/ }));
  expect(aprobar).toHaveBeenCalledTimes(1);
  await act(async () => terminar(enviado));
});

test("si se corta la conexión no afirma que no salió", async () => {
  vi.spyOn(api.admin, "propuestas").mockResolvedValue([una]);
  vi.spyOn(window, "confirm").mockReturnValue(true);
  const aprobar = vi.spyOn(api.admin, "propuestaAprobar").mockRejectedValue(new TypeError("Failed to fetch"));
  vi.spyOn(api.admin, "propuestaRechazar").mockRejectedValue(new TypeError("Failed to fetch"));
  abrir();
  for (const e of [new TypeError("Failed to fetch"), new ErrorApi(502, "Bad Gateway")]) {
    aprobar.mockRejectedValue(e);
    fireEvent.click(await screen.findByRole("button", { name: /Aprobar/ }));
    await waitFor(() => expect(screen.getByRole("alert").textContent).toMatch(/Marca Uno, noviembre de 2026: no sabemos si el reporte salió/));
  }
  fireEvent.click(screen.getByRole("button", { name: /Rechazar/ }));
  await waitFor(() => expect(screen.getByRole("alert").textContent).toMatch(/no se pudo rechazar/));
});

test("un envío fallido o incierto se explica como error", async () => {
  vi.spyOn(api.admin, "propuestas").mockResolvedValueOnce([una]).mockResolvedValue([]);
  vi.spyOn(window, "confirm").mockReturnValue(true);
  vi.spyOn(api.admin, "propuestaAprobar").mockResolvedValue({ estado: "incierto", destinatarios: [], mensaje: "Puede que sí haya salido." });
  abrir();
  fireEvent.click(await screen.findByRole("button", { name: /Aprobar/ }));
  expect((await screen.findByRole("alert")).textContent).toBe("Marca Uno, noviembre de 2026: Puede que sí haya salido.");
  expect(screen.queryByRole("button")).toBeNull();
});

test("una propuesta vencida no se puede aprobar, y la lista se relee al volver a la pestaña", async () => {
  const leer = vi.spyOn(api.admin, "propuestas").mockResolvedValueOnce([{ ...una, ultimo_envio: "2026-12-01T11:12:00Z", vence_en: new Date(Date.now() - 1000).toISOString() }]).mockResolvedValue([]);
  const alLeer = vi.fn();
  abrir(alLeer);
  await screen.findByText(/Venció. Pide al agente una propuesta nueva/);
  expect(alLeer).toHaveBeenCalled();
  expect(screen.queryByText(/Si apruebas/)).toBeNull();
  expect(screen.queryByRole("button")).toBeNull();
  fireEvent(document, new Event("visibilitychange"));
  await waitFor(() => expect(screen.queryByText(/Venció/)).toBeNull());
  expect(leer).toHaveBeenCalledTimes(2);
});
