/** Mapa único de estados (recepción, correo, jobs, etapas, pagos) a colores de la UI. */

export type Tone = "default" | "success" | "warning" | "danger";

export const TONE_CLASSES: Record<Tone, string> = {
  default: "bg-muted text-foreground",
  success: "bg-success/12 text-success",
  warning: "bg-warning/12 text-warning",
  danger: "bg-danger/12 text-danger",
};

const TONE_BY_STATUS: Record<string, Tone> = {
  // Recepción de boletas
  RECIBIDO: "success",
  "RECIBIDO CON ERROR": "warning",
  "NO RECIBIDO": "danger",
  // Correos (clases de la vista Avance y estados de envío)
  ENVIADO: "success",
  OMITIDO: "warning",
  PENDIENTE: "warning",
  ERROR: "danger",
  OBSERVACION: "warning",
  // Jobs y corridas
  SUCCESS: "success",
  RUNNING: "warning",
  FAILED: "danger",
  // Etapas
  OK: "success",
  READY: "default",
  BLOCKED: "warning",
  PENDING: "warning",
  // Pago
  PAGADO_AVISADO: "success",
  PAGADO_SIN_AVISO: "warning",
  PAGADO_AVISO_ERROR: "danger",
};

export function statusTone(status: string | null | undefined): Tone {
  const key = (status || "").trim().toUpperCase();
  if (!key) return "default";
  if (key in TONE_BY_STATUS) return TONE_BY_STATUS[key];
  if (key.includes("ERROR")) return "danger";
  return "default";
}

export function statusClasses(status: string | null | undefined): string {
  return TONE_CLASSES[statusTone(status)];
}
