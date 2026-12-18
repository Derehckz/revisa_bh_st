import type { ExcelAvanceRow } from "@/shared/api/types";

export type FilterKey =
  | "todos"
  | "normales"
  | "provisionados"
  | "pendiente_recepcion"
  | "con_error"
  | "boleta_descartada"
  | "sin_correo"
  | "sin_xml"
  | "con_recordatorio";

export const FILTERS: { id: FilterKey; label: string }[] = [
  { id: "todos", label: "Todos" },
  { id: "normales", label: "Normales" },
  { id: "provisionados", label: "Provisionados" },
  { id: "pendiente_recepcion", label: "Sin recepción" },
  { id: "boleta_descartada", label: "Boleta no tomada" },
  { id: "con_error", label: "Con error" },
  { id: "sin_correo", label: "Sin correo" },
  { id: "sin_xml", label: "Sin XML" },
  { id: "con_recordatorio", label: "Con recordatorio" },
];

const DISCARD_LABELS: Record<string, string> = {
  glosa_provisionado: "Glosa PROVISIONADO",
  asignada_otra_solicitud: "Asignada a otra solicitud",
  monto_distinto: "Monto distinto",
  razon_social_distinta: "Razón social distinta",
  rut_emisor_distinto: "RUT emisor distinto",
};

const PAGO_LABELS: Record<string, string> = {
  PAGADO_AVISADO: "Pagado y avisado",
  PAGADO_SIN_AVISO: "Pagado, aviso pendiente",
  PAGADO_AVISO_ERROR: "Pagado, aviso con error",
};

export function isProvisionado(row: ExcelAvanceRow): boolean {
  if (typeof row.provisionado === "boolean") return row.provisionado;
  const glosa = (row.glosa || "").toLowerCase();
  return glosa.includes("provisionado") || glosa.includes("provisonado") || glosa.includes("provs");
}

export function effectiveEstadoRecepcion(row: ExcelAvanceRow): string {
  return (row.estado_recepcion_efectivo || row.estado_recepcion || "").trim();
}

export function recepcionStatusLabel(row: ExcelAvanceRow): string {
  const raw = (row.estado_recepcion || "").trim();
  const eff = effectiveEstadoRecepcion(row);
  if (raw && eff && raw !== eff) return `${raw} -> ${eff}`;
  return eff || raw;
}

function hasXmlEvidence(row: ExcelAvanceRow): boolean {
  return Boolean(
    row.archivo_xml?.trim() ||
      row.archivo_xml_usado?.trim() ||
      row.numero_boleta_xml?.trim() ||
      row.descripcion_xml?.trim()
  );
}

export function recepcionFinalizada(row: ExcelAvanceRow): boolean {
  const estado = effectiveEstadoRecepcion(row).toUpperCase();
  return estado === "RECIBIDO" || estado === "RECIBIDO CON ERROR";
}

export function hasGlosaDistinta(row: ExcelAvanceRow): boolean {
  return row.glosa_xml_coincide === false && hasXmlEvidence(row) && recepcionFinalizada(row);
}

export function hasGlosaNormalizada(row: ExcelAvanceRow): boolean {
  return row.glosa_xml_coincide === true && row.glosa_match_mode === "prefijo_omitido";
}

export function hasBoletaDescartada(row: ExcelAvanceRow): boolean {
  const estado = effectiveEstadoRecepcion(row).toUpperCase();
  return Boolean(row.observacion_descartes?.trim()) && (estado === "NO RECIBIDO" || estado === "RECIBIDO CON ERROR");
}

/** Resumen corto del descarte (código calculado en el backend; detalle completo en title / panel). */
export function discardLabel(row: ExcelAvanceRow): string {
  return DISCARD_LABELS[row.discard_code || ""] ?? "Boleta no tomada";
}

export function pagoLabel(row: ExcelAvanceRow): string {
  const estado = (row.estado_pago || "").trim();
  if (!estado) return "—";
  return PAGO_LABELS[estado] ?? estado;
}

export function recordatoriosNum(row: ExcelAvanceRow): number {
  return Number(String(row.recordatorios || "").replace(/[^\d]/g, "") || "0");
}

export function recordatoriosLabel(row: ExcelAvanceRow): string {
  const n = recordatoriosNum(row);
  if (n <= 0) return "0";
  if (recepcionFinalizada(row)) return `${n} (hist.)`;
  return String(n);
}

export function matchesFilter(row: ExcelAvanceRow, filter: FilterKey): boolean {
  const estado = effectiveEstadoRecepcion(row).toUpperCase();
  if (filter === "todos") return true;
  if (filter === "normales") return !isProvisionado(row);
  if (filter === "provisionados") return isProvisionado(row);
  if (filter === "pendiente_recepcion") return !estado || estado === "NO RECIBIDO";
  if (filter === "boleta_descartada") return hasBoletaDescartada(row);
  if (filter === "con_error") {
    return (
      estado === "RECIBIDO CON ERROR" ||
      hasGlosaDistinta(row) ||
      row.correo_clase === "error" ||
      row.xml_clase === "observacion" ||
      Boolean(row.observacion_descartes?.trim())
    );
  }
  if (filter === "sin_correo") return row.correo_clase === "pendiente";
  if (filter === "sin_xml") return row.xml_clase === "pendiente" && !row.archivo_xml;
  if (filter === "con_recordatorio") {
    return recordatoriosNum(row) > 0 || /recordatorio/i.test(row.correo_enviado || "");
  }
  return true;
}

export function countForFilter(rows: ExcelAvanceRow[], filter: FilterKey): number {
  return rows.filter((r) => matchesFilter(r, filter)).length;
}

export function matchesSearch(row: ExcelAvanceRow, needle: string): boolean {
  if (!needle) return true;
  return [
    row.name,
    row.sede,
    row.email,
    row.emplid,
    row.rut_razon,
    row.nombre_razon,
    row.estado_recepcion,
    row.correo_enviado,
    row.observaciones_xml,
    row.observaciones,
    row.observacion_descartes,
    row.numero_boleta_xml,
    row.glosa,
    isProvisionado(row) ? "provisionado" : "normal",
  ]
    .join(" ")
    .toLowerCase()
    .includes(needle);
}

export function pct(part: number, total: number): number {
  if (!total) return 0;
  return Math.round((part / total) * 100);
}

export function shortMail(value: string): string {
  if (!value) return "";
  if (value.length <= 42) return value;
  return `${value.slice(0, 40)}…`;
}

export function xmlSummary(r: ExcelAvanceRow): string {
  // «Glosa no coincide» solo con recepción finalizada + XML asociado.
  if (hasGlosaDistinta(r)) return "Glosa no coincide";
  const estado = effectiveEstadoRecepcion(r).toUpperCase();
  // Sin boleta válida recibida: alinear con Observaciones («aún no recibimos…»).
  if (!estado || estado === "NO RECIBIDO") return "XML no recibido";
  if (r.numero_boleta_xml) return `Boleta ${r.numero_boleta_xml}`;
  if (!hasXmlEvidence(r)) return "Pendiente";
  if (r.xml_clase === "ok") return "OK";
  if (r.observaciones_xml) return shortMail(r.observaciones_xml);
  if (r.archivo_xml) return "Archivo ligado";
  return "Pendiente";
}

export function formatUpdatedAgo(dataUpdatedAt: number): string {
  if (!dataUpdatedAt) return "";
  const sec = Math.max(0, Math.round((Date.now() - dataUpdatedAt) / 1000));
  if (sec < 5) return "actualizados ahora";
  if (sec < 60) return `actualizados hace ${sec} s`;
  const min = Math.round(sec / 60);
  return `actualizados hace ${min} min`;
}
