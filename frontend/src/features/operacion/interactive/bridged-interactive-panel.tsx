import { useEffect, useMemo, useState } from "react";
import { Loader2, Play, Square } from "lucide-react";
import type { UseQueryResult } from "@tanstack/react-query";
import type { Period, StageParamField, Step0OptionsResponse } from "@/shared/api/types";
import { Button } from "@/shared/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/shared/ui/card";
import { isSessionRunning, useInteractiveSession, useRestoreLastSession } from "./use-interactive-session";
import { usePeriodOperationGuard } from "../period-operation-context";
import { MailReviewPrompt } from "./mail-review-prompt";
import { ActiveSessionCard } from "./session-recovery-cards";
import { OutlookHealthBanner, outlookBlocksStart } from "./outlook-health-banner";
import { ArrastrePreviewCard } from "../arrastre-preview-card";
import { BridgedDoneCard, GenericPromptCard, TechnicalLog } from "./bridged-session-views";
import { StageParamInput } from "./stage-param-input";
import { Stage5AudiencePicker, useStage5Audience } from "./stage5-audience";

const MAIL_REVIEW_STAGES = new Set([5, 7]);
const EMAIL_SEND_STAGES = new Set([5, 7]);
const OUTLOOK_STAGES = new Set([5, 7]);

const STAGE_PRIMARY_CTA: Record<number, string> = {
  0: "Generar Solicitud del mes",
  5: "Enviar correos de recepción",
  6: "Generar informe final",
  7: "Enviar correos de pago",
  8: "Ejecutar clasificación",
  9: "Ejecutar paso 9",
  10: "Ejecutar revisión de carpetas",
};

type Props = {
  stageNum: number;
  stageTitle: string;
  selectedPeriod: Period;
  options: UseQueryResult<Step0OptionsResponse>;
  baseUrl: string;
  apiKey: string;
  disabled?: boolean;
  maestroFile?: string;
  setMaestroFile?: (v: string) => void;
  bdFile?: string;
  setBdFile?: (v: string) => void;
  onGoToNextStage?: () => void;
  onGoToReminders?: () => void;
  noRecibidos?: number;
};

function initialParams(schema: StageParamField[]): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  for (const f of schema) {
    if (f.type === "boolean") {
      out[f.name] = Boolean(f.default);
    } else if (f.default != null && f.default !== "") {
      out[f.name] = f.default;
    }
  }
  return out;
}

export function BridgedInteractivePanel(props: Props) {
  const { stageNum, stageTitle, selectedPeriod, options, baseUrl, apiKey, disabled, maestroFile, bdFile, noRecibidos = 0 } = props;
  const schema = options.data?.params_schema ?? [];
  const choices = options.data?.choices;
  const [params, setParams] = useState<Record<string, unknown>>(() => initialParams(schema));
  const [sendConfirm, setSendConfirm] = useState(false);
  const [sessionSendEnabled, setSessionSendEnabled] = useState(false);
  const [starting, setStarting] = useState(false);
  const [resolvingActive, setResolvingActive] = useState(false);
  const [localError, setLocalError] = useState<string | null>(null);
  const [outlookOverride, setOutlookOverride] = useState(false);
  const [overwriteConfirm, setOverwriteConfirm] = useState(false);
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
  useRestoreLastSession(restoreLastSession, stageNum, selectedPeriod.year, selectedPeriod.month_name, session);

  const forceResend = Boolean(params.force_resend);
  const recepcionPreview = choices?.recepcion_preview;
  const audience = useStage5Audience(
    recepcionPreview,
    forceResend,
    Boolean(choices?.recordatorio_disponible),
    `${stageNum}-${selectedPeriod.year}-${selectedPeriod.month_name}`
  );

  useEffect(() => {
    setParams(initialParams(options.data?.params_schema ?? []));
    setSendConfirm(false);
    setSessionSendEnabled(false);
    setOutlookOverride(false);
    setOverwriteConfirm(false);
  }, [stageNum, options.data?.params_schema, selectedPeriod.year, selectedPeriod.month_name]);

  const summary = [...events].reverse().find((e) => e.type === "session.summary");
  const lastPreview = [...events].reverse().find((e) => e.type === "mail.preview");
  const done = session?.status === "completed" || Boolean(summary);
  const running = isSessionRunning(session?.status);
  const fieldsDisabled = running || Boolean(disabled);
  const wantsSend = EMAIL_SEND_STAGES.has(stageNum) && Boolean(params.send);
  const sessionSend = running ? sessionSendEnabled : Boolean(session?.params?.send) || sessionSendEnabled;
  const needsOverwriteConfirm = stageNum === 0 && Boolean(choices?.solicitud_con_envios);
  const primaryCta =
    stageNum === 5
      ? audience.ctaLabel(wantsSend)
      : EMAIL_SEND_STAGES.has(stageNum) && !wantsSend
        ? `Vista previa: ${stageTitle}`
        : STAGE_PRIMARY_CTA[stageNum] ?? `Ejecutar: ${stageTitle}`;
  const outlookHealth = OUTLOOK_STAGES.has(stageNum) ? options.data?.outlook_health ?? null : null;
  const outlookBlocks = outlookBlocksStart(outlookHealth, outlookOverride);

  const sheetOptions = useMemo(
    () => (choices?.solicitud_sheets ?? []).map((s) => ({ value: s, label: s })),
    [choices?.solicitud_sheets]
  );

  function setField(name: string, value: unknown) {
    setParams((p) => ({ ...p, [name]: value }));
    if (name === "send" && !value) setSendConfirm(false);
  }

  function startBlocker(): string | null {
    if (outlookBlocks) return "Outlook no está listo. Ábrelo o confirma continuar de todos modos.";
    if (stageNum === 0 && (!maestroFile || !bdFile)) return "Selecciona archivo maestro y BD docentes.";
    if (needsOverwriteConfirm && !overwriteConfirm) {
      return "Ya hay correos enviados. Regenerar la solicitud borra las marcas de envío. Confirma solo si es necesario.";
    }
    if (stageNum === 8 && !String(params.map_csv ?? "").trim()) {
      return "Indica el CSV de clasificación (map) antes de iniciar el paso 8.";
    }
    if (wantsSend && !sendConfirm) return "Confirma el envío real a producción antes de iniciar.";
    if (stageNum === 5 && !audience.hasSelection) {
      return "Elige al menos un grupo: confirmaciones, errores, recordatorios o boletas incorrectas.";
    }
    if (stageNum === 7 && wantsSend && !String(params.fecha_pago ?? "").trim()) {
      return "Indica la fecha de pago antes de enviar correos del paso 7.";
    }
    return null;
  }

  async function handleStart() {
    const blocker = startBlocker();
    setLocalError(blocker);
    if (blocker) return;
    if (!(await confirmBeforeOperation())) return;
    setStarting(true);
    try {
      const body: Record<string, unknown> = {
        year: selectedPeriod.year,
        month: selectedPeriod.month_name,
        streamlined: true,
        ...params,
      };
      if (stageNum === 5) Object.assign(body, audience.requestFields());
      if (stageNum === 0) {
        body.maestro_file = maestroFile;
        body.bd_file = bdFile;
        if (overwriteConfirm) body.confirm_overwrite_sent = true;
      }
      if (schema.some((f) => f.name === "sheet") && !body.sheet) {
        body.sheet = choices?.solicitud_sheet_auto ?? sheetOptions[0]?.value ?? "Solicitud";
      }
      setSessionSendEnabled(Boolean(body.send));
      await startSession(stageNum, body);
    } catch (e) {
      setLocalError(e instanceof Error ? e.message : "No se pudo iniciar el paso");
      setSessionSendEnabled(false);
    } finally {
      setStarting(false);
    }
  }

  async function resolveActive(action: (id: string) => Promise<unknown>, fallback: string) {
    if (!activeSessionId) return;
    setResolvingActive(true);
    try {
      await action(activeSessionId);
    } catch (e) {
      setLocalError(e instanceof Error ? e.message : fallback);
    } finally {
      setResolvingActive(false);
    }
  }

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader className="py-3">
          <CardTitle className="text-base">{stageNum === 0 ? "Paso 0 — Generar Solicitud" : stageTitle}</CardTitle>
          <p className="text-xs text-muted-foreground font-normal">
            {stageNum === 0
              ? "Crea la planilla del mes con maestro y BD docentes. Un solo clic."
              : "Ejecuta el paso con los datos ya elegidos. Confirma solo envíos reales."}
          </p>
        </CardHeader>
        <CardContent className="space-y-3">
          {OUTLOOK_STAGES.has(stageNum) && (
            <OutlookHealthBanner health={outlookHealth} blockStart override={outlookOverride} onOverrideChange={setOutlookOverride} />
          )}
          <p className="text-sm">
            Período:{" "}
            <strong>
              {selectedPeriod.month_name} {selectedPeriod.year}
            </strong>
          </p>
          {(options.data?.warnings ?? []).map((warning) => (
            <p key={warning.code} className="rounded-md border border-warning/30 bg-warning/10 p-3 text-sm text-foreground">
              {warning.message}
            </p>
          ))}
          {stageNum === 0 && <ArrastrePreviewCard preview={options.data?.arrastre_preview} loading={options.isFetching} />}
          {needsOverwriteConfirm && (
            <label className="flex items-start gap-2 rounded-md border border-danger/30 bg-danger/10 p-3 text-sm text-danger">
              <input
                type="checkbox"
                className="mt-0.5 rounded border-border"
                checked={overwriteConfirm}
                onChange={(e) => setOverwriteConfirm(e.target.checked)}
                disabled={fieldsDisabled}
              />
              <span>
                Ya hay correos enviados este mes. Regenerar borra las marcas de envío. Confirmo que quiero regenerar la
                solicitud.
              </span>
            </label>
          )}
          {stageNum === 5 && (
            <Stage5AudiencePicker
              audience={audience}
              counts={recepcionPreview?.counts}
              forceResend={forceResend}
              disabled={fieldsDisabled}
              previewError={recepcionPreview?.error}
            />
          )}
          {schema.map((field) => (
            <StageParamInput
              key={field.name}
              field={field}
              params={params}
              setField={setField}
              options={options.data}
              sheetOptions={sheetOptions}
              disabled={fieldsDisabled}
              maestroFile={maestroFile}
              setMaestroFile={props.setMaestroFile}
              bdFile={bdFile}
              setBdFile={props.setBdFile}
            />
          ))}
          {wantsSend && (
            <label className="flex items-center gap-2 rounded-md border border-red-200 bg-red-50 p-3 text-sm font-medium text-red-900">
              <input type="checkbox" checked={sendConfirm} onChange={(e) => setSendConfirm(e.target.checked)} disabled={fieldsDisabled} />
              Confirmo envío real a docentes (producción / Outlook)
            </label>
          )}
          {EMAIL_SEND_STAGES.has(stageNum) && !wantsSend && (
            <p className="rounded-md border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900">
              Sin envío real solo se revisa el flujo; no se despachan correos.
            </p>
          )}
          <div className="flex flex-wrap gap-2">
            <Button
              type="button"
              disabled={
                fieldsDisabled ||
                starting ||
                outlookBlocks ||
                (wantsSend && !sendConfirm) ||
                (stageNum === 5 && !audience.hasSelection) ||
                (needsOverwriteConfirm && !overwriteConfirm)
              }
              onClick={() => void handleStart()}
            >
              {starting ? <Loader2 className="h-4 w-4 mr-2 animate-spin" /> : <Play className="h-4 w-4 mr-2" />}
              {primaryCta}
            </Button>
            {running && (
              <Button type="button" variant="outline" onClick={() => void cancelSession()}>
                <Square className="h-4 w-4 mr-2" />
                Cancelar
              </Button>
            )}
          </div>
          {running && (
            <p className="text-xs text-muted-foreground">
              En curso{connected ? " · en vivo" : " · reconectando…"}
              {EMAIL_SEND_STAGES.has(stageNum) ? (sessionSend ? " · envío real" : " · solo preview") : ""}
            </p>
          )}
          {(localError || error) && <p className="text-sm text-danger">{localError || error}</p>}
        </CardContent>
      </Card>

      {activeSessionId && (
        <ActiveSessionCard
          sessionId={activeSessionId}
          busy={resolvingActive || starting}
          onResume={() => void resolveActive(attachToSession, "No se pudo continuar")}
          onCancel={() => void resolveActive(cancelSessionById, "No se pudo cancelar")}
        />
      )}

      {done && (
        <BridgedDoneCard
          stageNum={stageNum}
          events={events}
          baseUrl={baseUrl}
          apiKey={apiKey}
          selectedPeriod={selectedPeriod}
          okPending={recepcionPreview?.counts?.ok_pending ?? 0}
          noRecibidos={noRecibidos}
          onGoToNextStage={props.onGoToNextStage}
          onGoToReminders={props.onGoToReminders}
        />
      )}

      {pendingPrompt &&
        (pendingPrompt.kind === "mail_review" && MAIL_REVIEW_STAGES.has(stageNum) ? (
          <MailReviewPrompt
            pendingPrompt={pendingPrompt}
            lastPreviewEvent={lastPreview}
            onAccept={() => respond("accept")}
            onSkip={() => respond("skip")}
            onCancel={() => respond("cancel")}
            acceptLabel={sessionSend ? "Enviar este correo" : "Continuar (sin enviar)"}
          />
        ) : (
          <GenericPromptCard prompt={pendingPrompt} respond={respond} />
        ))}

      <TechnicalLog events={events} />
    </div>
  );
}
