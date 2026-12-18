import type { Dispatch, SetStateAction } from "react";
import type { ExcelAvanceResponse } from "@/shared/api/types";
import { cn } from "@/shared/lib/utils";
import { pct, type FilterKey } from "./row-logic";

type Props = {
  data: ExcelAvanceResponse;
  filter: FilterKey;
  setFilter: Dispatch<SetStateAction<FilterKey>>;
  compact: boolean;
};

export function ProgressGrid({ data, filter, setFilter, compact }: Props) {
  const total = data.total_rows;
  const recOk = data.recepcion.recibido;
  const recErr = data.recepcion.recibido_con_error;
  const recibidos = recOk + recErr;
  const rec = data.correo_recepcion;
  const recConf = rec?.confirmacion ?? 0;
  const recObs = rec?.observacion ?? 0;
  const recRec = rec?.recordatorio ?? 0;
  const toggle = (key: FilterKey) => () => setFilter((f) => (f === key ? "todos" : key));

  return (
    <div className={cn("grid shrink-0 gap-2", compact ? "grid-cols-2 lg:grid-cols-5" : "sm:grid-cols-2 xl:grid-cols-5 gap-3")}>
      <ProgressBlock
        compact={compact}
        title="Recepción"
        primary={`${recibidos}/${total}`}
        percent={pct(recibidos, total)}
        active={filter === "pendiente_recepcion" || filter === "con_error"}
        onClick={toggle("pendiente_recepcion")}
        lines={
          compact
            ? [`OK ${recOk} · Err ${recErr} · No rec. ${data.recepcion.no_recibido}`]
            : [
                `OK ${recOk}`,
                `Con error ${recErr}`,
                `No recibido ${data.recepcion.no_recibido}`,
                `Sin marcar ${data.recepcion.pendiente}`,
              ]
        }
      />
      <ProgressBlock
        compact={compact}
        title="Correo solicitud"
        primary={`${data.correo_solicitud.enviado}/${total}`}
        percent={pct(data.correo_solicitud.enviado, total)}
        active={filter === "sin_correo" || filter === "con_recordatorio"}
        onClick={toggle("sin_correo")}
        lines={
          compact
            ? [`Pend. ${data.correo_solicitud.pendiente} · Rec. ${data.recordatorios.con_recordatorio || 0}`]
            : [
                `Enviados ${data.correo_solicitud.enviado}`,
                `Pendientes ${data.correo_solicitud.pendiente}`,
                `Errores ${data.correo_solicitud.error}`,
                `Omitidos ${data.correo_solicitud.omitido}`,
                data.recordatorios.con_recordatorio ? `Con recordatorio ${data.recordatorios.con_recordatorio}` : null,
              ]
        }
      />
      <ProgressBlock
        compact={compact}
        title="Correo recepción"
        primary={`${recConf + recObs + recRec}/${total}`}
        percent={pct(recConf + recObs + recRec, total)}
        lines={
          compact
            ? [`Conf. ${recConf} · Obs. ${recObs} · Rec. ${recRec}`]
            : [
                `Confirmaciones ${recConf}`,
                `Observaciones ${recObs}`,
                `Recordatorios ${recRec}`,
                `Pendientes ${rec?.pendiente ?? 0}`,
              ]
        }
      />
      <ProgressBlock
        compact={compact}
        title="Extracción XML"
        primary={`${data.xml_extract.ok}/${total}`}
        percent={pct(data.xml_extract.ok, total)}
        active={filter === "sin_xml"}
        onClick={toggle("sin_xml")}
        lines={
          compact
            ? [`Obs. ${data.xml_extract.observacion} · Pend. ${data.xml_extract.pendiente}`]
            : [
                `OK ${data.xml_extract.ok}`,
                `Con obs. ${data.xml_extract.observacion}`,
                `Pendiente ${data.xml_extract.pendiente}`,
                `Con archivo ${data.xml_extract.con_archivo}`,
                `Carpeta XML ${data.archivos_mes.xml} · PDF ${data.archivos_mes.pdf}`,
              ]
        }
      />
      <ProgressBlock
        compact={compact}
        title="Pagos (hoja)"
        primary={data.pagos.sheet_exists ? `${data.pagos.enviado}/${data.pagos.total_rows}` : "—"}
        percent={data.pagos.sheet_exists ? pct(data.pagos.enviado, data.pagos.total_rows || 1) : 0}
        lines={
          data.pagos.sheet_exists
            ? compact
              ? [`Pend. ${data.pagos.pendiente} · Err ${data.pagos.error}`]
              : [
                  `Filas ${data.pagos.total_rows}`,
                  `Enviados ${data.pagos.enviado}`,
                  `Pendientes ${data.pagos.pendiente}`,
                  `Errores ${data.pagos.error}`,
                ]
            : ["Hoja Pagos aún no existe"]
        }
      />
    </div>
  );
}

function ProgressBlock({
  title,
  primary,
  percent,
  lines,
  compact = false,
  onClick,
  active = false,
}: {
  title: string;
  primary: string;
  percent: number;
  lines: Array<string | null>;
  compact?: boolean;
  onClick?: () => void;
  active?: boolean;
}) {
  const Tag = onClick ? "button" : "div";
  return (
    <Tag
      {...(onClick ? { type: "button" as const } : {})}
      onClick={onClick}
      className={cn(
        "rounded-lg border border-border/80 text-left",
        compact ? "px-2.5 py-2" : "px-3 py-3",
        onClick && "cursor-pointer transition-colors hover:bg-muted/40",
        active && "border-primary/40 bg-primary/5"
      )}
    >
      <p className="text-2xs font-semibold uppercase tracking-[0.06em] text-muted-foreground">{title}</p>
      <p className={cn("mt-0.5 font-semibold tracking-tight tabular-nums", compact ? "text-lg" : "mt-1 text-xl")}>
        {primary}
      </p>
      <div className={cn("overflow-hidden rounded-full bg-muted", compact ? "mt-1.5 h-1" : "mt-2 h-1.5")}>
        <div className="h-full rounded-full bg-primary" style={{ width: `${Math.min(100, percent)}%` }} />
      </div>
      <ul className={cn("text-xs text-muted-foreground", compact ? "mt-1" : "mt-2 space-y-0.5")}>
        {lines.filter(Boolean).map((line) => (
          <li key={line as string}>{line}</li>
        ))}
      </ul>
    </Tag>
  );
}
