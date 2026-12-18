import { AlertTriangle } from "lucide-react";
import type { ExcelAvanceRow } from "@/shared/api/types";
import { cn } from "@/shared/lib/utils";
import { StatusPill } from "@/shared/ui/status-pill";
import {
  discardLabel,
  effectiveEstadoRecepcion,
  hasBoletaDescartada,
  hasGlosaDistinta,
  hasGlosaNormalizada,
  isProvisionado,
  pagoLabel,
  recepcionFinalizada,
  recepcionStatusLabel,
  recordatoriosLabel,
  recordatoriosNum,
  shortMail,
  xmlSummary,
} from "./row-logic";

const COLUMNS = ["#", "Docente", "Tipo", "EMPLID", "Razón", "Recepción", "Correo", "Rec.", "XML / boleta", "Monto", "Pago"];

const WARNING_CHIP =
  "inline-flex max-w-[200px] items-center gap-1 truncate rounded-md bg-warning/15 px-1.5 py-0.5 text-2xs font-semibold text-warning";

export function xmlStatus(r: ExcelAvanceRow): string {
  if (r.xml_clase === "ok") return "OK";
  if (r.xml_clase === "observacion") return "ERROR";
  return "";
}

type Props = {
  rows: ExcelAvanceRow[];
  selectedRow: number | null;
  onSelect: (row: number) => void;
};

export function AvanceTable({ rows, selectedRow, onSelect }: Props) {
  return (
    <table className="w-full min-w-[1040px] text-left text-sm tracking-tight">
      <thead className="sticky top-0 z-[1] border-b border-border bg-muted/95 text-2xs font-semibold uppercase tracking-[0.06em] text-muted-foreground backdrop-blur">
        <tr>
          {COLUMNS.map((c) => (
            <th key={c} className="px-2.5 py-2">
              {c}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {rows.length === 0 ? (
          <tr>
            <td colSpan={COLUMNS.length} className="px-2 py-6 text-center text-muted-foreground">
              Sin filas para este filtro.
            </td>
          </tr>
        ) : (
          rows.map((r) => (
            <AvanceRow key={r.row} row={r} active={r.row === selectedRow} onSelect={onSelect} />
          ))
        )}
      </tbody>
    </table>
  );
}

function AvanceRow({ row: r, active, onSelect }: { row: ExcelAvanceRow; active: boolean; onSelect: (row: number) => void }) {
  const recordatoriosHistoricos = recepcionFinalizada(r) && recordatoriosNum(r) > 0;
  return (
    <tr
      tabIndex={0}
      onClick={() => onSelect(r.row)}
      onKeyDown={(e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          onSelect(r.row);
        }
      }}
      className={cn(
        "cursor-pointer border-b border-border/70 last:border-0 outline-none transition-colors",
        active ? "bg-primary/8" : "hover:bg-muted/40"
      )}
    >
      <td className="px-2 py-1.5 text-xs text-muted-foreground">{r.row}</td>
      <td className="px-2 py-1.5">
        <div className="font-medium">{r.name || "—"}</div>
        <div className="text-xs text-muted-foreground">{[r.sede, r.email].filter(Boolean).join(" · ") || "—"}</div>
      </td>
      <td className="px-2 py-1.5">
        {isProvisionado(r) ? (
          <span
            className="inline-flex rounded-md bg-amber-500/15 px-1.5 py-0.5 text-2xs font-semibold text-amber-800"
            title={r.glosa || "Arrastre de mes anterior (PROVISIONADO)"}
          >
            Provisionado
          </span>
        ) : (
          <span
            className="inline-flex rounded-md bg-muted px-1.5 py-0.5 text-2xs font-medium text-muted-foreground"
            title={r.glosa || "Boleta del mes (maestro)"}
          >
            Normal
          </span>
        )}
      </td>
      <td className="px-2 py-1.5 font-mono text-xs">{r.emplid || "—"}</td>
      <td className="px-2 py-1.5 text-xs">
        <div className="max-w-[160px] truncate" title={r.nombre_razon}>
          {r.nombre_razon || "—"}
        </div>
        <div className="font-mono text-2xs text-muted-foreground">{r.rut_razon || ""}</div>
      </td>
      <td className="px-2 py-1.5">
        <div className="flex flex-col items-start gap-1">
          <StatusPill value={recepcionStatusLabel(r) || "Pendiente"} status={effectiveEstadoRecepcion(r)} />
          {hasGlosaDistinta(r) ? (
            <span className={WARNING_CHIP} title="La glosa del XML no coincide con la solicitada">
              <AlertTriangle className="h-3 w-3 shrink-0" />
              Glosa distinta
            </span>
          ) : null}
          {hasGlosaNormalizada(r) ? (
            <span
              className="inline-flex max-w-[220px] items-center gap-1 truncate rounded-md bg-blue-500/12 px-1.5 py-0.5 text-2xs font-semibold text-blue-700"
              title="La glosa coincide por normalización (prefijo institucional omitido en XML)"
            >
              Glosa normalizada
            </span>
          ) : null}
          {hasBoletaDescartada(r) ? (
            <span className={WARNING_CHIP} title={r.observacion_descartes}>
              <AlertTriangle className="h-3 w-3 shrink-0" />
              {discardLabel(r)}
            </span>
          ) : null}
        </div>
      </td>
      <td className="px-2 py-1.5">
        <StatusPill value={shortMail(r.correo_enviado) || "Pendiente"} status={r.correo_clase} />
      </td>
      <td
        className={cn("px-2 py-1.5 text-xs tabular-nums", recordatoriosHistoricos && "text-muted-foreground")}
        title={recordatoriosHistoricos ? "Recordatorios enviados antes de marcar recepción." : undefined}
      >
        {recordatoriosLabel(r)}
      </td>
      <td className="px-2 py-1.5">
        <StatusPill value={xmlSummary(r)} status={xmlStatus(r)} />
      </td>
      <td className="px-2 py-1.5 text-xs tabular-nums">{r.monto || "—"}</td>
      <td className="px-2 py-1.5">
        {r.estado_pago ? (
          <StatusPill value={pagoLabel(r)} status={r.estado_pago} className="max-w-[160px]" />
        ) : (
          <span className="text-xs text-muted-foreground">—</span>
        )}
      </td>
    </tr>
  );
}
