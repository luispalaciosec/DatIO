// @vitest-environment jsdom
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";
import { leerNumero } from "../lib/formato";
import { Metas } from "./Metas";

afterEach(cleanup);
const base = { id: 1, plataforma: "meta_ig", metrica: "interacciones", nombre: "Interacciones", unidad: "conteo", agregacion: "suma", valor: 5000, acumulado: 2000, avance: 40, proyeccion: 3100, corte: "2026-12-20", estado: "en_riesgo" };
const pintar = (metas: object[], cerrado = false) => render(<Metas respuesta={{ datos: { mes: "2026-12-01", cerrado, metas }, estado: "consolidado", meta: {} } as never} />);

test("cada meta dice avance, cierre proyectado y estado en palabras", () => {
  pintar([base, { ...base, id: 2, nombre: "Seguidores", estado: "cumplida", avance: 104 }]);
  expect(screen.getByRole("heading", { name: "Metas de diciembre" })).toBeTruthy();
  const [riesgo, cumplida] = screen.getAllByRole("listitem");
  expect(within(riesgo).getByText("En riesgo")).toBeTruthy();
  expect(within(riesgo).getByText(/62\s?% de la meta/)).toBeTruthy();
  expect(within(riesgo).getByRole("progressbar", { name: /Interacciones/ }).getAttribute("value")).toBe("40");
  expect(within(cumplida).getByText("Cumplida")).toBeTruthy();
  expect(within(riesgo).getByText(/Del 1 al 20 dic/)).toBeTruthy();
});

test("un mes cerrado no muestra proyección y una meta sin datos lo dice", () => {
  pintar([{ ...base, estado: "no_cumplida" }, { ...base, id: 2, estado: "sin_proyeccion", proyeccion: null, corte: null, acumulado: 12480, avance: 249 }], true);
  expect(screen.queryByText(/Cierre proyectado/)).toBeNull();
  expect(screen.getByText("No cumplida")).toBeTruthy();
  expect(screen.getByText("Sin datos suficientes")).toBeTruthy();
  // El nivel heredado del mes anterior no se presenta como avance de este mes.
  expect(screen.queryByText(/12.?480|249/)).toBeNull();
  expect(screen.getAllByRole("progressbar")[1].getAttribute("value")).toBe("0");
});

test.each([["5000", 5000], ["5.000", 5000], ["5,000", 5000], ["1.250.000", 1250000], ["99,5", 99.5], ["1.200,50", 1200.5], ["cinco", null], ["", null], ["-3", null], ["5.00.0", null]])("leerNumero(%s)", (texto, esperado) => {
  expect(leerNumero(texto)).toBe(esperado);
});
