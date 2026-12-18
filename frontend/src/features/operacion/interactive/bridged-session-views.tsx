import { useState } from "react";
import { apiPost, downloadBlob, errorMessage } from "@/shared/api/client";
import type { Period } from "@/shared/api/types";
import { Button } from "@/shared/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/shared/ui/card";
import { useToast } from "@/shared/ui/toast";
import { SessionDoneCard } from "./session-recovery-cards";
import type { InteractiveEvent, PendingPrompt } from "./use-interactive-session";

type Respond = (action: "accept" | "reject" | "skip" | "cancel", value?: unknown) => void;

function parseStage0Stats(events: InteractiveEvent[]) {
  const table = [...events].reverse().find((e) => e.type === "table" && /estad/i.test(String(e.payload?.title ?? "")));
  if (!table) return null;
  const rows = (table.payload.rows as Array<[string, string | number]> | undefined) ?? [];
  const map = new Map(rows.map(([k, v]) => [String(k), v]));
  const num = (label: string) => {
    const n = Number(map.get(label));
    return Number.isFinite(n) ? n : 0;
  };
  return {
    maestro: num("Filas en maestro"),
    prov: num("Provisionados arrastrados"),
    filas: num("Filas en Solicitud.xlsx"),
    sinCorreo: num("Filas sin correo válido"),
  };
}

function doneDetail(stageNum: number, events: InteractiveEvent[], summary: InteractiveEvent | undefined, okPending: number, noRecibidos: number): string {
  if (stageNum === 0) {
    const s = parseStage0Stats(events);
    if (!s) return "Ya puedes enviar las solicitudes (paso 1).";
    return `${s.filas} filas en Solicitud (${s.maestro} del maestro + ${s.prov} PROVISIONADO)${
      s.sinCorreo
        ? `. Atención: ${s.sinCorreo} sin correo válido — completa Docentes (no regeneres el paso 0) antes del envío.`
        : ". Ya puedes enviar el paso 1."
    }`;
  }
  if (stageNum === 5) {
    const stats = (summary?.payload as { stats?: { sent?: number; sent_ok?: number; sent_problema?: number } } | undefined)?.stats;
    return `Se enviaron ${stats?.sent ?? 0} correo(s): ${stats?.sent_ok ?? 0} confirmación(es) y ${stats?.sent_problema ?? 0} observación(es). Quedan ${okPending} confirmación(es) pendientes.${
      noRecibidos > 0 ? ` Hay ${noRecibidos} NO RECIBIDO; los recordatorios se envían cuando corresponda.` : ""
    }`;
  }
  if (stageNum === 6) {
    return "Se actualizó la hoja «Resumen Boletas» en Solicitud.xlsx. Ábrela aquí o continúa al siguiente paso.";
  }
  return "Revisa el detalle si hace falta.";
}

/** Tarjeta de cierre de la sesión: resumen por etapa y acciones siguientes (abrir/descargar informe, recordatorios). */
export function BridgedDoneCard({
  stageNum,
  events,
  baseUrl,
  apiKey,
  selectedPeriod,
  okPending,
  noRecibidos,
  onGoToNextStage,
  onGoToReminders,
}: {
  stageNum: number;
  events: InteractiveEvent[];
  baseUrl: string;
  apiKey: string;
  selectedPeriod: Period;
  okPending: number;
  noRecibidos: number;
  onGoToNextStage?: () => void;
  onGoToReminders?: () => void;
}) {
  const { push } = useToast();
  const [openingReport, setOpeningReport] = useState(false);
  const summary = [...events].reverse().find((e) => e.type === "session.summary");
  const reportReady = events.some((e) => e.type === "report.ready");
  const canOpenReport =
    stageNum === 6 && (reportReady || Boolean((summary?.payload as { report_path?: string } | undefined)?.report_path));
  const reminders = stageNum === 5 && noRecibidos > 0 && onGoToReminders;

  async function openReport() {
    setOpeningReport(true);
    try {
      const res = await apiPost<{ ok: boolean; message?: string; path?: string }>(baseUrl, apiKey, "/operations/local/open", {
        year: selectedPeriod.year,
        month: selectedPeriod.month_name,
        stage_num: 6,
        filename: "Solicitud.xlsx",
      });
      push(res.message || "Abriendo Excel…", "success");
    } catch (e) {
      push(errorMessage(e, "No se pudo abrir el informe"), "error");
    } finally {
      setOpeningReport(false);
    }
  }

  function downloadReport() {
    const path = `/operations/period/file?year=${selectedPeriod.year}&month=${encodeURIComponent(selectedPeriod.month_name)}&filename=Solicitud.xlsx`;
    void downloadBlob(baseUrl, apiKey, path, { filename: "Solicitud.xlsx" })
      .then(() => push("Descarga iniciada", "success"))
      .catch((e) => push(`No se pudo descargar el archivo: ${errorMessage(e)}`, "error"));
  }

  return (
    <SessionDoneCard
      title={stageNum === 0 ? "Solicitud generada" : stageNum === 6 ? "Informe final listo" : "Paso listo"}
      detail={doneDetail(stageNum, events, summary, okPending, noRecibidos)}
      openLabel={canOpenReport ? (openingReport ? "Abriendo…" : "Abrir informe en Excel") : undefined}
      onOpen={canOpenReport ? () => void openReport() : undefined}
      openBusy={openingReport}
      nextLabel={onGoToNextStage ? (stageNum === 0 ? "Ir al paso 1" : "Siguiente paso") : undefined}
      onNext={onGoToNextStage}
      secondaryLabel={
        reminders ? `Paso 1 · solo recordatorios (${noRecibidos})` : canOpenReport ? "Descargar Solicitud.xlsx" : undefined
      }
      onSecondary={reminders ? onGoToReminders : canOpenReport ? downloadReport : undefined}
    />
  );
}

/** Pregunta genérica de la sesión (sí/no, elegir opción o valor por defecto). */
export function GenericPromptCard({ prompt, respond }: { prompt: PendingPrompt; respond: Respond }) {
  return (
    <Card className="border-warning/30 bg-warning/10">
      <CardHeader className="py-3">
        <CardTitle className="text-sm">{prompt.title || "Confirmación"}</CardTitle>
        <p className="text-xs text-muted-foreground whitespace-pre-wrap">{prompt.message}</p>
      </CardHeader>
      <CardContent className="flex flex-wrap gap-2">
        {prompt.kind === "choose" ? (
          ((prompt.payload.options as string[]) ?? []).map((opt) => (
            <Button key={opt} type="button" variant="outline" className="text-sm h-8" onClick={() => respond("accept", opt)}>
              {opt}
            </Button>
          ))
        ) : prompt.kind === "text" ? (
          <Button type="button" className="text-sm h-8" onClick={() => respond("accept", prompt.payload.default)}>
            Usar valor por defecto
          </Button>
        ) : (
          <>
            <Button type="button" className="text-sm h-8" onClick={() => respond("accept")}>
              Sí
            </Button>
            <Button type="button" variant="outline" className="text-sm h-8" onClick={() => respond("reject")}>
              No
            </Button>
          </>
        )}
      </CardContent>
    </Card>
  );
}

export function TechnicalLog({ events }: { events: InteractiveEvent[] }) {
  const logs = events.filter((e) => e.type === "log" || e.type === "table");
  return (
    <details className="rounded-lg border border-border p-3">
      <summary className="text-sm cursor-pointer">Ver detalle técnico</summary>
      <div className="font-mono text-xs max-h-64 overflow-y-auto space-y-0.5 bg-muted/20 rounded p-2 mt-2">
        {logs.length === 0 && <p className="text-muted-foreground">Sin eventos aún.</p>}
        {logs.map((e) => {
          if (e.type === "table") {
            const rows = (e.payload?.rows as Array<[string, string | number]> | undefined) ?? [];
            return (
              <div key={e.seq} className="space-y-0.5 py-1">
                <p className="font-medium text-foreground">{String(e.payload?.title ?? "Tabla")}</p>
                {rows.map(([k, v]) => (
                  <p key={String(k)} className="text-muted-foreground">
                    {k}: {String(v)}
                  </p>
                ))}
              </div>
            );
          }
          const level = e.payload?.level as string;
          return (
            <div key={e.seq} className={level === "error" ? "text-danger" : level === "success" ? "text-green-600" : ""}>
              {String(e.payload?.message ?? "")}
            </div>
          );
        })}
      </div>
    </details>
  );
}
