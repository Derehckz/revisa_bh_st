export const MESES = [
  "Enero",
  "Febrero",
  "Marzo",
  "Abril",
  "Mayo",
  "Junio",
  "Julio",
  "Agosto",
  "Septiembre",
  "Octubre",
  "Noviembre",
  "Diciembre",
];

/** Año y nombre del mes actual ("Diciembre"). */
export function periodoActual(now: Date = new Date()): { year: number; month: string } {
  return { year: now.getFullYear(), month: MESES[now.getMonth()] };
}
