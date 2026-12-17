import { useEffect, useRef, useState } from "react";
import { AlertTriangle, Loader2, Mail, Play, Square } from "lucide-react";
import type { Period, Step0OptionsResponse } from "@/shared/api/types";
import { Button } from "@/shared/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/shared/ui/card";
import { Input } from "@/shared/ui/input";
import type { UseQueryResult } from "@tanstack/react-query";
import { isSessionRunning, useInteractiveSession, useRestoreLastSession } from "./use-interactive-session";
import { usePeriodOperationGuard } from "../period-operation-context";
import { MailReviewPrompt } from "./mail-review-prompt";
import { ActiveSessionCard, SessionDoneCard } from "./session-recovery-cards";
import {
  InteractivePeriodExcelFields,
  usePeriodExcelDefaults,
  useSyncPeriodExcelDefaults,
  type PeriodExcelFieldValues,
} from "./interactive-period-excel-fields";
import { OutlookHealthBanner, outlookBlocksStart } from "./outlook-health-banner";

const MESES = [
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

function collapseSpaces(value: string): string {
  return value.trim().replace(/\s+/g, " ");
}

function toDateInput(value: string): string {
  const text = collapseSpaces(value);
  if (/^\d{4}-\d{2}-\d{2}$/.test(text)) return text;
  const written = text.match(/^(\d{1,2}) ([A-Za-zÁÉÍÓÚáéíóú]+) (\d{4})$/);
  if (written) {
    const month = MESES.findIndex((mes) => mes.toLowerCase() === written[2].toLowerCase()) + 1;
    if (month > 0) {
      return `${written[3]}-${String(month).padStart(2, "0")}-${written[1].padStart(2, "0")}`;
    }
  }
  const slash = text.match(/^(\d{1,2})[/-](\d{1,2})[/-](\d{4})$/);
  if (!slash) return "";
  return `${slash[3]}-${slash[2].padStart(2, "0")}-${slash[1].padStart(2, "0")}`;
}

function toTimeInput(value: string): string {
  const match = collapseSpaces(value).match(/^(\d{1,2}):(\d{2})(?::\d{2})?$/);
  if (!match) return "";
  const hour = Number(match[1]);
  const minute = Number(match[2]);
  if (hour > 23 || minute > 59) return "";
  return `${String(hour).padStart(2, "0")}:${match[2]}`;
}

function plazoEscrito(fechaIso: string, hora: string): string {
  const fecha = toDateInput(fechaIso);
  const horario = toTimeInput(hora);
  if (!fecha || !horario) return "";
  const [year, month, day] = fecha.split("-").map(Number);
  return `${day} ${MESES[month - 1]} ${year} a las ${horario}`;
}

type Props = {
  selectedPeriod: Period;
  options: UseQueryResult<Step0OptionsResponse>;
  baseUrl: string;
  apiKey: string;
  disabled?: boolean;
  onGoToNextStage?: () => void;
  /** Prefija el modo «solo recordatorios» (p.ej. desde la sugerencia post 3/5). */
  remindersOnlyInitial?: boolean;
};

export function Stage1InteractivePanel({
  selectedPeriod,
  options,
  baseUrl,
  apiKey,
  disabled,
  onGoToNextStage,
  remindersOnlyInitial = false,
}: Props) {
  const excelDefaults = usePeriodExcelDefaults(selectedPeriod, options);
  const { confirmBeforeOperation } = usePeriodOperationGuard();
  const {
    session,
    events,
    pendingPrompt,
    connected,
    error,
    activeSessionId,
    startSession,
    restoreLastSession,
    attachToSession,
    cancelSessionById,
    respond,
    cancelSession,
  } = useInteractiveSession(baseUrl, apiKey);
  useRestoreLastSession(
    restoreLastSession,
    1,
    selectedPeriod.year,
    selectedPeriod.month_name,
    session
  );
  const [periodExcel, setPeriodExcel] = useState<PeriodExcelFieldValues>(excelDefaults);
  useSyncPeriodExcelDefaults(excelDefaults, setPeriodExcel);

  const [sendReal, setSendReal] = useState(false);
  const [sendConfirm, setSendConfirm] = useState(false);
  const [forceResend, setForceResend] = useState(false);
  const [onlyEmplids, setOnlyEmplids] = useState("");
  const [remindersOnly, setRemindersOnly] = useState(remindersOnlyInitial);
  const [fechaLimiteRecepcion, setFechaLimiteRecepcion] = useState("");
  const [horarioRecepcion, setHorarioRecepcion] = useState("19:00");
  const [fechaLimiteRecordatorio, setFechaLimiteRecordatorio] = useState("");
  const [horarioRecordatorio, setHorarioRecordatorio] = useState("19:00");
  const [starting, setStarting] = useState(false);
  const [localError, setLocalError] = useState<string | null>(null);
  const [sessionSendEnabled, setSessionSendEnabled] = useState(false);
  const [outlookOverride, setOutlookOverride] = useState(false);
  const outlookHealth = options.data?.outlook_health ?? null;
  const outlookBlocks = outlookBlocksStart(outlookHealth, outlookOverride);

  // Plazos: hidratar una sola vez por período (no pisar ediciones si options se refetch).
  const deadlinesHydratedFor = useRef<string>("");
  useEffect(() => {
    setRemindersOnly(remindersOnlyInitial);
  }, [remindersOnlyInitial, selectedPeriod.year, selectedPeriod.month_name]);
  useEffect(() => {
    deadlinesHydratedFor.current = "";
  }, [selectedPeriod.year, selectedPeriod.month_name]);
  useEffect(() => {
    const periodKey = `${selectedPeriod.year}|${selectedPeriod.month_name}`;
    const schema = options.data?.params_schema ?? [];
    if (!schema.length) return;
    if (deadlinesHydratedFor.current === periodKey) return;
    const pick = (name: string) => schema.find((f) => f.name === name)?.default;
    const fr = pick("fecha_limite_recepcion");
    const hr = pick("horario_recepcion");
    const frec = pick("fecha_limite_recordatorio");
    const hrec = pick("horario_recordatorio");
    if (fr != null && String(fr).trim()) setFechaLimiteRecepcion(toDateInput(String(fr)));
    if (hr != null && String(hr).trim()) setHorarioRecepcion(toTimeInput(String(hr)) || "19:00");
    if (frec != null && String(frec).trim()) setFechaLimiteRecordatorio(toDateInput(String(frec)));
    if (hrec != null && String(hrec).trim()) setHorarioRecordatorio(toTimeInput(String(hrec)) || "09:00");
    deadlinesHydratedFor.current = periodKey;
  }, [selectedPeriod.year, selectedPeriod.month_name, options.data?.params_schema]);

  const canStart = (!sendReal || sendConfirm) && !outlookBlocks;

  async function handleStart() {
    setLocalError(null);
    if (outlookBlocks) {
      setLocalError("Outlook no está listo. Ábrelo o confirma continuar de todos modos.");
      return;
    }
    if (!periodExcel.monthDir.trim()) {
      setLocalError("Indica la carpeta del período.");
      return;
    }
    if (!periodExcel.excelFile.trim()) {
      setLocalError("Selecciona el archivo Excel.");
      return;
    }
    if (!periodExcel.sheet.trim()) {
      setLocalError("Indica la hoja del Excel.");
      return;
    }
    if (!toDateInput(fechaLimiteRecepcion) || !toTimeInput(horarioRecepcion)) {
      setLocalError("Completa la fecha y la hora límite de recepción antes de enviar.");
      return;
    }
    if (!toDateInput(fechaLimiteRecordatorio) || !toTimeInput(horarioRecordatorio)) {
      setLocalError("Completa la fecha y la hora límite del recordatorio antes de enviar.");
      return;
    }
    if (sendReal && !sendConfirm) {
      setLocalError("Confirma el envío real a producción antes de iniciar.");
      return;
    }
    if (!(await confirmBeforeOperation())) return;
    setStarting(true);
    try {
      setSessionSendEnabled(sendReal);
      await startSession(1, {
        year: selectedPeriod.year,
        month: selectedPeriod.month_name,
        month_dir: periodExcel.monthDir.trim(),
        excel_file: periodExcel.excelFile.trim(),
        sheet: periodExcel.sheet.trim(),
        send: sendReal,
        force_resend: forceResend,
        strict: false,
        reminders_only: remindersOnly,
        only_emplids: onlyEmplids.trim() || undefined,
        fecha_limite_recepcion: toDateInput(fechaLimiteRecepcion),
        horario_recepcion: toTimeInput(horarioRecepcion),
        fecha_limite_recordatorio: toDateInput(fechaLimiteRecordatorio),
        horario_recordatorio: toTimeInput(horarioRecordatorio),
        supervision_mode: "batch",
        streamlined: true,
      });
    } catch (e) {
      setLocalError(e instanceof Error ? e.message : "No se pudo iniciar el paso");
      setSessionSendEnabled(false);
    } finally {
      setStarting(false);
    }
  }

  async function handleResumeActive() {
    if (!activeSessionId) return;
    try {
      await attachToSession(activeSessionId);
    } catch (e) {
      setLocalError(e instanceof Error ? e.message : "No se pudo continuar");
    }
  }

  async function handleCancelActive() {
    if (!activeSessionId) return;
    try {
      await cancelSessionById(activeSessionId);
    } catch (e) {
      setLocalError(e instanceof Error ? e.message : "No se pudo cancelar");
    }
  }

  const logs = events.filter((e) => e.type === "log");
  const lastPreview = [...events].reverse().find((e) => e.type === "mail.preview");
  const summary = [...events].reverse().find((e) => e.type === "session.summary");
  const analysisReady = [...events].reverse().find((e) => e.type === "analysis.ready");
  const recipients = Array.isArray(analysisReady?.payload?.recipients)
    ? (analysisReady.payload.recipients as Array<{
        name?: string;
        emplid?: string;
        email?: string;
        valid?: boolean;
        tipo?: string;
        fila?: number;
      }>)
    : [];
  const invalidEmails = Array.isArray(analysisReady?.payload?.invalid_emails)
    ? (analysisReady.payload.invalid_emails as Array<{
        name?: string;
        emplid?: string;
        email?: string;
        fila?: number;
      }>)
    : recipients.filter((r) => r.valid === false);
  const done = session?.status === "completed" || Boolean(summary);
  const running = isSessionRunning(session?.status);
  const sessionSend = running
    ? sessionSendEnabled
    : Boolean(session?.params?.send) || sessionSendEnabled || sendReal;

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader className="pb-2">
          <CardTitle className="flex items-center gap-2 text-[0.9375rem]">
            <Mail className="h-4 w-4 text-muted-foreground" strokeWidth={1.75} />
            Paso 1 — Enviar solicitudes
          </CardTitle>
          <p className="text-[0.8125rem] font-normal leading-snug text-muted-foreground">
            {remindersOnly
              ? "Modo solo recordatorios: contacta docentes NO RECIBIDO sin reenviar solicitudes originales."
              : "Envía el lote por Outlook con una sola confirmación. Outlook debe estar abierto en esta máquina."}
          </p>
        </CardHeader>
        <CardContent className="space-y-3">
          <OutlookHealthBanner
            health={outlookHealth}
            blockStart
            override={outlookOverride}
            onOverrideChange={setOutlookOverride}
          />
          <label className="flex items-center gap-2 rounded-md border border-border/80 bg-muted/20 px-3 py-2 text-sm tracking-tight">
            <input
              type="checkbox"
              className="rounded border-border"
              checked={remindersOnly}
              onChange={(e) => setRemindersOnly(e.target.checked)}
              disabled={running || disabled}
            />
            Solo recordatorios (NO RECIBIDO)
          </label>
          <label className="flex items-center gap-2 text-sm tracking-tight">
            <input
              type="checkbox"
              className="rounded border-border"
              checked={sendReal}
              onChange={(e) => {
                setSendReal(e.target.checked);
                if (!e.target.checked) setSendConfirm(false);
              }}
              disabled={running || disabled}
            />
            Enviar correos reales (producción / Outlook)
          </label>
          {sendReal && (
            <label className="flex items-center gap-2 rounded-md border border-danger/30 bg-danger/10 p-3 text-sm font-medium text-danger">
              <input
                type="checkbox"
                className="rounded border-border"
                checked={sendConfirm}
                onChange={(e) => setSendConfirm(e.target.checked)}
                disabled={running || disabled}
              />
              Confirmo envío real a docentes
            </label>
          )}
          {!sendReal && (
            <p className="text-[0.8125rem] text-muted-foreground">Solo vista previa: no se envían correos.</p>
          )}

          <div className="space-y-3 rounded-md border border-border/80 bg-muted/20 p-3">
            <p className="text-2xs font-semibold uppercase tracking-[0.06em] text-muted-foreground">
              Plazos que irán en el correo
            </p>
            <div className="grid gap-3 sm:grid-cols-2">
              <div className="space-y-2">
                <p className="text-[0.8125rem] font-medium tracking-tight">Correo original</p>
                <label className="grid gap-1 text-[0.8125rem]">
                  <span className="text-muted-foreground">Fecha límite recepción</span>
                  <Input
                    type="date"
                    value={fechaLimiteRecepcion}
                    onChange={(e) => setFechaLimiteRecepcion(e.target.value)}
                    disabled={running || disabled}
                  />
                </label>
                <label className="grid gap-1 text-[0.8125rem]">
                  <span className="text-muted-foreground">Horario</span>
                  <Input
                    type="time"
                    value={horarioRecepcion}
                    onChange={(e) => setHorarioRecepcion(e.target.value)}
                    disabled={running || disabled}
                  />
                </label>
                {plazoEscrito(fechaLimiteRecepcion, horarioRecepcion) && (
                  <p className="text-[0.8125rem] text-muted-foreground">
                    En el correo: {plazoEscrito(fechaLimiteRecepcion, horarioRecepcion)}
                  </p>
                )}
              </div>
              <div className="space-y-2">
                <p className="text-[0.8125rem] font-medium tracking-tight">Recordatorio</p>
                <label className="grid gap-1 text-[0.8125rem]">
                  <span className="text-muted-foreground">Fecha límite</span>
                  <Input
                    type="date"
                    value={fechaLimiteRecordatorio}
                    onChange={(e) => setFechaLimiteRecordatorio(e.target.value)}
                    disabled={running || disabled}
                  />
                </label>
                <label className="grid gap-1 text-[0.8125rem]">
                  <span className="text-muted-foreground">Horario</span>
                  <Input
                    type="time"
                    value={horarioRecordatorio}
                    onChange={(e) => setHorarioRecordatorio(e.target.value)}
                    disabled={running || disabled}
                  />
                </label>
                {plazoEscrito(fechaLimiteRecordatorio, horarioRecordatorio) && (
                  <p className="text-[0.8125rem] text-muted-foreground">
                    En el correo: {plazoEscrito(fechaLimiteRecordatorio, horarioRecordatorio)}
                  </p>
                )}
              </div>
            </div>
            <p className="text-2xs text-muted-foreground">
              Se guardan para {selectedPeriod.month_name} {selectedPeriod.year} al iniciar. El correo las escribe como 17 Diciembre 2026 a las 19:00.
            </p>
          </div>

          <details className="rounded-md border border-border/80 bg-muted/20">
            <summary className="cursor-pointer px-3 py-2 text-[0.8125rem] text-muted-foreground hover:text-foreground">
              Opciones (archivo, reenvío)
            </summary>
            <div className="space-y-3 border-t border-border/80 px-3 py-3">
              <InteractivePeriodExcelFields
                selectedPeriod={selectedPeriod}
                options={options}
                values={periodExcel}
                onChange={setPeriodExcel}
                disabled={running || disabled}
              />
              <label className="flex items-center gap-2 text-sm">
                <input
                  type="checkbox"
                  className="rounded border-border"
                  checked={forceResend}
                  onChange={(e) => setForceResend(e.target.checked)}
                  disabled={running || disabled}
                />
                Forzar reenvío a quien ya recibió
              </label>
              <label className="grid gap-1 text-[0.8125rem]">
                <span className="text-muted-foreground">Solo estos RUT (opcional, separados por coma)</span>
                <Input
                  value={onlyEmplids}
                  onChange={(e) => setOnlyEmplids(e.target.value)}
                  placeholder="18157697-9"
                  disabled={running || disabled}
                />
              </label>
            </div>
          </details>
          <div className="flex flex-wrap gap-2 pt-1">
            <Button
              type="button"
              onClick={() => void handleStart()}
              disabled={disabled || starting || running || !canStart}
            >
              {starting ? <Loader2 className="h-4 w-4 animate-spin" /> : <Play className="h-4 w-4" />}
              {sendReal ? (remindersOnly ? "Enviar recordatorios" : "Enviar solicitudes") : "Solo vista previa"}
            </Button>
            {running && (
              <Button type="button" variant="outline" onClick={() => void cancelSession()}>
                <Square className="h-4 w-4" />
                Cancelar
              </Button>
            )}
          </div>
          {running && (
            <p className="text-xs text-muted-foreground">
              En curso{connected ? " · en vivo" : " · reconectando…"}
              {sessionSend ? " · envío real" : " · solo preview"}
            </p>
          )}
          {(localError || error) && (
            <p className="text-sm text-danger">{localError || error}</p>
          )}
        </CardContent>
      </Card>

      {recipients.length > 0 && (
        <Card>
          <CardHeader className="py-3">
            <CardTitle className="text-sm">
              Destinatarios de este envío ({recipients.filter((r) => r.valid).length} válidos / {recipients.length})
            </CardTitle>
          </CardHeader>
          <CardContent className="max-h-56 space-y-1 overflow-y-auto text-sm">
            {recipients.map((row, i) => (
              <p key={`${row.emplid ?? ""}-${row.tipo ?? ""}-${i}`} className={row.valid === false ? "text-danger" : ""}>
                {row.valid === false ? "⚠ " : ""}
                {row.name || "—"} ({row.emplid || "sin RUT"}) — {row.email || "(vacío)"}
                {row.tipo === "recordatorio" ? " · recordatorio" : ""}
              </p>
            ))}
          </CardContent>
        </Card>
      )}

      {invalidEmails.length > 0 && (
        <Card className="border-warning/40 bg-warning/10">
          <CardHeader className="py-3">
            <CardTitle className="flex items-center gap-2 text-sm">
              <AlertTriangle className="h-4 w-4" />
              {invalidEmails.length} fila(s) sin correo válido — no se envían
            </CardTitle>
            <p className="text-xs font-normal text-muted-foreground">
              Están sin correo válido. Complétalos en Docentes (correo y sede) y vuelve a este paso;
              no hace falta regenerar el paso 0.
            </p>
          </CardHeader>
          <CardContent className="space-y-1 text-sm">
            {invalidEmails.map((row, i) => (
              <p key={`${row.emplid ?? ""}-${row.fila ?? i}`}>
                {row.name || "—"} ({row.emplid || "sin RUT"}) — {row.email || "(vacío)"}
              </p>
            ))}
          </CardContent>
        </Card>
      )}

      {activeSessionId && (
        <ActiveSessionCard
          sessionId={activeSessionId}
          onResume={() => void handleResumeActive()}
          onCancel={() => void handleCancelActive()}
        />
      )}

      {done && (
        <SessionDoneCard
          title="Paso 1 listo"
          detail={
            invalidEmails.length
              ? `Enviados los que tenían correo. ${invalidEmails.length} sin correo no se enviaron: completa Docentes y reintenta este paso (sin regenerar el 0).`
              : "Revisa el detalle si hace falta. Siguiente: bajar boletas del correo."
          }
          nextLabel={onGoToNextStage ? "Ir al paso 2" : undefined}
          onNext={onGoToNextStage}
        />
      )}

      {pendingPrompt &&
        (pendingPrompt.kind === "mail_review" ? (
          <MailReviewPrompt
            pendingPrompt={pendingPrompt}
            lastPreviewEvent={lastPreview}
            onAccept={() => respond("accept")}
            onSkip={() => respond("skip")}
            onCancel={() => respond("cancel")}
            acceptLabel={sessionSend ? "Enviar todos" : "Continuar (sin enviar)"}
          />
        ) : (
          <Card className="border-warning/30 bg-warning/10">
            <CardHeader className="py-3">
              <CardTitle className="text-sm">{pendingPrompt.title}</CardTitle>
              <p className="whitespace-pre-wrap text-xs text-muted-foreground">{pendingPrompt.message}</p>
            </CardHeader>
            <CardContent className="flex flex-wrap gap-2">
              <Button type="button" className="text-sm h-8 px-3" onClick={() => respond("accept")}>
                {sessionSend && pendingPrompt.title?.toLowerCase().includes("envío")
                  ? "Sí, enviar todos"
                  : "Sí / Continuar"}
              </Button>
              <Button type="button" className="text-sm h-8 px-3" variant="outline" onClick={() => respond("reject")}>
                No / Cancelar
              </Button>
            </CardContent>
          </Card>
        ))}

      <details className="rounded-lg border border-border p-3">
        <summary className="cursor-pointer text-sm text-muted-foreground">Ver detalle técnico</summary>
        <div className="font-mono text-xs max-h-64 overflow-y-auto space-y-0.5 bg-muted/20 rounded p-2 mt-2">
          {logs.length === 0 && <p className="text-muted-foreground">Sin eventos aún.</p>}
          {logs.map((e) => (
            <div
              key={e.seq}
              className={
                (e.payload?.level as string) === "error"
                  ? "text-danger"
                  : (e.payload?.level as string) === "success"
                    ? "text-green-600"
                    : ""
              }
            >
              {String(e.payload?.message ?? "")}
            </div>
          ))}
        </div>
      </details>
    </div>
  );
}
