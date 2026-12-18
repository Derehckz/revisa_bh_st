import type { ReactNode } from "react";
import { X } from "lucide-react";
import type { ExcelAvanceRow } from "@/shared/api/types";
import { Button } from "@/shared/ui/button";
import { cn } from "@/shared/lib/utils";
import {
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
  xmlSummary,
} from "./row-logic";

type Props = {
  row: ExcelAvanceRow;
  monthDir: string;
  onClose: () => void;
  fillHeight?: boolean;
};

export function RowDetailPanel({ row, monthDir, onClose, fillHeight = false }: Props) {
  return (
    <aside
      className={cn(
        "flex flex-col overflow-hidden rounded-lg border border-border/80 bg-muted/20 shadow-xs",
        fillHeight ? "h-full min-h-[420px]" : "max-h-[min(70vh,780px)]"
      )}
    >
      <div className="flex items-start justify-between gap-2 border-b border-border/80 px-3 py-2.5">
        <div className="min-w-0">
          <p className="text-2xs font-semibold uppercase tracking-[0.06em] text-muted-foreground">Fila {row.row}</p>
          <h3 className="truncate text-[0.9375rem] font-semibold tracking-tight">{row.name || "Sin nombre"}</h3>
          <p className="truncate text-xs text-muted-foreground">{row.email || "Sin email"}</p>
        </div>
        <Button type="button" variant="ghost" size="sm" className="h-8 w-8 shrink-0 p-0" onClick={onClose}>
          <X className="h-4 w-4" />
        </Button>
      </div>
      <div className="flex-1 space-y-4 overflow-y-auto p-3">
        {hasBoletaDescartada(row) ? <DescarteAviso row={row} /> : null}
        <DetailSection title="Identificación">
          <DetailKV label="EMPLID" value={row.emplid} mono />
          <DetailKV label="RUT sin DV" value={row.rut_sin_dv} mono />
          <DetailKV label="Sede" value={row.sede} />
          <DetailKV label="Location" value={row.location} />
          <DetailKV label="Tipo" value={isProvisionado(row) ? "Provisionado (arrastre)" : "Normal (maestro del mes)"} />
          <DetailKV label="Email DP" value={row.email_dp} />
        </DetailSection>
        <DetailSection title="Razón social">
          <DetailKV label="RUT razón" value={row.rut_razon} mono />
          <DetailKV label="Nombre" value={row.nombre_razon} />
          <DetailKV label="Dirección" value={row.direccion_razon} />
          <DetailKV label="Glosa" value={row.glosa} />
          <DetailKV label="Monto esperado" value={row.monto} />
        </DetailSection>
        <CorreoRecepcionSection row={row} />
        <DetailSection title="XML / boleta">
          <DetailKV label="Estado XML" value={xmlSummary(row)} />
          <DetailKV label="Observaciones XML" value={row.observaciones_xml || "—"} />
          <DetailKV label="Archivo XML" value={row.archivo_xml || "—"} mono />
          <DetailKV label="XML usado" value={row.archivo_xml_usado || "—"} mono />
          <DetailKV label="Nº boleta" value={row.numero_boleta_xml || "—"} />
          <DetailKV label="Fecha boleta" value={row.fecha_boleta_xml || "—"} />
          <DetailKV label="Emisor XML" value={row.rut_emisor_xml || "—"} mono />
          <DetailKV label="Receptor XML" value={row.rut_receptor_xml || "—"} mono />
          <DetailKV label="Nombre receptor" value={row.nombre_receptor_xml || "—"} />
          <DetailKV label="Total XML" value={row.total_honorarios_xml || "—"} />
          <DetailKV label="Líquido XML" value={row.liquido_honorarios_xml || "—"} />
          <DetailKV label="Impuesto XML" value={row.impuesto_honorarios_xml || "—"} />
          <DetailKV label="Descripción XML" value={row.descripcion_xml || "—"} />
        </DetailSection>
        <DetailSection title="Pago">
          <DetailKV label="Estado de pago" value={pagoLabel(row)} />
          <DetailKV label="Obs. pago" value={row.observaciones_pago || "—"} />
        </DetailSection>
        <p className="break-all text-2xs text-muted-foreground">Carpeta: {monthDir}</p>
      </div>
    </aside>
  );
}

function DescarteAviso({ row }: { row: ExcelAvanceRow }) {
  return (
    <div className="rounded-md border border-warning/40 bg-warning/10 px-3 py-2 text-[0.8125rem] text-foreground" role="status">
      <p className="font-semibold tracking-tight text-warning">Boleta en carpeta pero no tomada para esta fila</p>
      <p className="mt-1 leading-snug text-muted-foreground">
        {row.observaciones?.trim() || "Hay archivo(s) del docente que no cuadran con esta línea de la solicitud."}
      </p>
      {row.observacion_descartes?.trim() ? (
        <p className="mt-1.5 break-words font-mono text-2xs text-muted-foreground">{row.observacion_descartes}</p>
      ) : null}
    </div>
  );
}

function CorreoRecepcionSection({ row }: { row: ExcelAvanceRow }) {
  return (
    <DetailSection title="Correo y recepción">
      <DetailKV label="Estado recepción (vista)" value={recepcionStatusLabel(row) || "Pendiente"} />
      {row.estado_recepcion && row.estado_recepcion !== effectiveEstadoRecepcion(row) ? (
        <DetailKV label="Estado en Excel" value={row.estado_recepcion} />
      ) : null}
      {hasGlosaDistinta(row) ? (
        <p className="rounded-md border border-warning/30 bg-warning/10 px-2 py-1.5 text-xs text-warning">
          La glosa del XML no coincide con la pedida en la solicitud. Esta fila se trata como error aunque en Excel
          quede «RECIBIDO».
        </p>
      ) : null}
      {hasGlosaNormalizada(row) ? (
        <p className="rounded-md border border-blue-300/50 bg-blue-50 px-2 py-1.5 text-xs text-blue-700">
          Coincidencia válida por normalización: el XML omite el prefijo institucional (IPST/CFTST), pero el resto de
          la glosa coincide.
        </p>
      ) : null}
      <DetailKV label="Correo enviado" value={row.correo_enviado || "—"} />
      <DetailKV label="Recordatorios" value={recordatoriosLabel(row)} />
      {recepcionFinalizada(row) && recordatoriosNum(row) > 0 ? (
        <p className="rounded-md border border-blue-300/50 bg-blue-50 px-2 py-1.5 text-xs text-blue-700">
          Estos recordatorios son históricos: se enviaron antes de que la boleta quedara recepcionada.
        </p>
      ) : null}
      <DetailKV label="Correo recepción" value={row.correo_recepcion_enviado || "—"} />
      <DetailKV label="Observaciones" value={row.observaciones || "—"} />
      <DetailKV label="Obs. descartes" value={row.observacion_descartes || "—"} />
    </DetailSection>
  );
}

function DetailSection({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="space-y-1.5">
      <h4 className="text-2xs font-semibold uppercase tracking-[0.06em] text-muted-foreground">{title}</h4>
      <dl className="space-y-1.5">{children}</dl>
    </section>
  );
}

function DetailKV({ label, value, mono }: { label: string; value?: string | null; mono?: boolean }) {
  const v = (value ?? "").trim() || "—";
  return (
    <div className="grid grid-cols-[110px_minmax(0,1fr)] gap-2 text-[0.8125rem]">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className={cn("break-words text-foreground", mono && "font-mono text-xs")}>{v}</dd>
    </div>
  );
}
