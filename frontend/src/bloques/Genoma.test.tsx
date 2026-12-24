// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";
import type { InformeGenoma, RespuestaConsulta } from "../lib/tipos";
import { Genoma } from "./Genoma";

afterEach(cleanup);

const informe: InformeGenoma = {
  mes: "2026-12-01", ideas: ["Probar más reels con rostro."], fuente: "reglas", con_revision: false, analizadas: 40,
  generado_en: "2026-12-23T12:00:00Z",
  hallazgos: [{
    plataforma: "meta_ig", direccion: "funciona", estado: "indicio", texto: "Con rostro coincide con 1,8 veces.",
    publicaciones: [{ id: 1, permalink: "https://instagram.com/p/a", tipo: "reel", publicado_en: "2026-11-03T15:00:00Z", caption: "Ahorra", interacciones: 90 }],
  }],
};
const respuesta = (datos: InformeGenoma | null) => ({ datos, estado: "consolidado", meta: {} }) as RespuestaConsulta<InformeGenoma | null>;

test("muestra hallazgos, estado, publicaciones e ideas", () => {
  render(<Genoma respuesta={respuesta(informe)} />);
  expect(screen.getByRole("heading", { name: "Lo que funciona" })).toBeTruthy();
  expect(screen.queryByRole("heading", { name: "Lo que no funciona" })).toBeNull();
  expect(screen.getByText("Indicio")).toBeTruthy();
  expect(screen.getByText("Ver la publicación")).toBeTruthy();
  expect(document.querySelector("a")?.getAttribute("href")).toBe("https://instagram.com/p/a");
  expect(screen.getByText("Probar más reels con rostro.")).toBeTruthy();
  expect(screen.getByText(/Versión preliminar/)).toBeTruthy();
});

test("sin evidencia suficiente lo dice y no propone ideas", () => {
  render(<Genoma respuesta={respuesta({ ...informe, hallazgos: [], ideas: [] })} />);
  expect(screen.getByText(/no hay evidencia suficiente/i)).toBeTruthy();
  expect(screen.queryByRole("heading", { name: /Ideas/ })).toBeNull();
});

test("sin informe avisa que aún no se calcula", () => {
  render(<Genoma respuesta={respuesta(null)} />);
  expect(screen.getByText(/todavía no hay un informe/i)).toBeTruthy();
});
