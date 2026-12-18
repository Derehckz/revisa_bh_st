import { useEffect, useMemo, useState } from "react";
import type { RecepcionAudience, RecepcionPreviewCandidate, ReenvioTipo, Step0OptionsResponse } from "@/shared/api/types";
import { cn } from "@/shared/lib/utils";

type RecepcionPreview = NonNullable<NonNullable<Step0OptionsResponse["choices"]>["recepcion_preview"]>;
type Selection = { ok: boolean; error: boolean; recordatorio: boolean; boleta_incorrecta: boolean };

const AUDIENCE_LABEL: Record<RecepcionAudience, string> = {
  ok: "Confirmación",
  error: "Error de boleta",
  reenvio: "Reenvío",
};

const REENVIO_TIPO_LABEL: Record<ReenvioTipo, string> = {
  recordatorio: "Recordatorio",
  boleta_incorrecta: "Boleta incorrecta",
};

function candidateAudienceLabel(c: RecepcionPreviewCandidate): string {
  if (c.audience === "reenvio" && c.reenvio_tipo) {
    return REENVIO_TIPO_LABEL[c.reenvio_tipo];
  }
  return AUDIENCE_LABEL[c.audience];
}

function candidateMatchesSelection(c: RecepcionPreviewCandidate, selected: Selection): boolean {
  if (c.audience === "ok") return selected.ok;
  if (c.audience === "error") return selected.error;
  if (c.audience === "reenvio") {
    if (c.reenvio_tipo === "recordatorio") return selected.recordatorio;
    if (c.reenvio_tipo === "boleta_incorrecta") return selected.boleta_incorrecta;
    return selected.recordatorio || selected.boleta_incorrecta;
  }
  return false;
}

/** Grupos elegidos para los correos de recepción (paso 5) y la vista previa que resulta. */
export function useStage5Audience(
  preview: RecepcionPreview | undefined,
  forceResend: boolean,
  recordatorioDisponible: boolean,
  resetKey: string
) {
  const [selection, setSelection] = useState<Selection>({
    ok: true,
    error: true,
    recordatorio: false,
    boleta_incorrecta: true,
  });

  useEffect(() => {
    setSelection({ ok: true, error: true, recordatorio: recordatorioDisponible, boleta_incorrecta: true });
  }, [recordatorioDisponible, resetKey]);

  const rows = useMemo(
    () =>
      (preview?.candidates ?? []).filter(
        (c) => candidateMatchesSelection(c, selection) && (forceResend || !c.already_sent)
      ),
    [preview?.candidates, selection, forceResend]
  );

  const pendingCounts = useMemo(() => {
    const base = { ok: 0, error: 0, recordatorio: 0, boleta_incorrecta: 0 };
    for (const c of rows) {
      if (c.audience === "ok") base.ok += 1;
      else if (c.audience === "error") base.error += 1;
      else if (c.reenvio_tipo === "recordatorio") base.recordatorio += 1;
      else if (c.reenvio_tipo === "boleta_incorrecta") base.boleta_incorrecta += 1;
    }
    return base;
  }, [rows]);

  const hasSelection = selection.ok || selection.error || selection.recordatorio || selection.boleta_incorrecta;

  function ctaLabel(wantsSend: boolean): string {
    const parts: string[] = [];
    if (selection.ok) parts.push("confirmaciones");
    if (selection.error) parts.push("errores de boleta");
    if (selection.recordatorio) parts.push("recordatorios");
    if (selection.boleta_incorrecta) parts.push("boletas incorrectas");
    if (!parts.length) return "Selecciona al menos un grupo";
    if (parts.length === 4) {
      return wantsSend ? "Enviar todos los correos de recepción" : "Vista previa de todos los correos de recepción";
    }
    return `${wantsSend ? "Enviar" : "Vista previa de"} ${parts.join(" + ")}`;
  }

  function requestFields(): Record<string, boolean> {
    return {
      include_ok: selection.ok,
      include_error: selection.error,
      include_recordatorio: selection.recordatorio,
      include_boleta_incorrecta: selection.boleta_incorrecta,
      include_reenvio: selection.recordatorio || selection.boleta_incorrecta,
    };
  }

  return { selection, setSelection, rows, pendingCounts, hasSelection, ctaLabel, requestFields };
}

export type Stage5Audience = ReturnType<typeof useStage5Audience>;

export function Stage5AudiencePicker({
  audience,
  counts,
  forceResend,
  disabled,
  previewError,
}: {
  audience: Stage5Audience;
  counts?: RecepcionPreview["counts"];
  forceResend: boolean;
  disabled?: boolean;
  previewError?: string;
}) {
  const { selection, setSelection, rows, pendingCounts } = audience;
  const toggle = (key: keyof Selection) => (v: boolean) => setSelection((s) => ({ ...s, [key]: v }));
  const totalPending = rows.length;

  return (
    <div className="space-y-3 rounded-lg border border-border bg-muted/20 p-3">
      <div>
        <p className="text-sm font-semibold tracking-tight">¿A quién enviar?</p>
        <p className="text-[0.8125rem] text-muted-foreground">Marca los grupos. La lista de abajo se actualiza al instante.</p>
      </div>
      <div className="grid gap-2 sm:grid-cols-2">
        <AudienceCheck
          checked={selection.ok}
          onChange={toggle("ok")}
          disabled={disabled}
          title="Confirmaciones"
          detail="RECIBIDO — boleta OK"
          count={pendingCounts.ok}
          total={forceResend ? counts?.ok : counts?.ok_pending}
        />
        <AudienceCheck
          checked={selection.error}
          onChange={toggle("error")}
          disabled={disabled}
          title="Errores de boleta recibida"
          detail="RECIBIDO CON ERROR o glosa distinta"
          count={pendingCounts.error}
          total={forceResend ? counts?.error : counts?.error_pending}
        />
        <AudienceCheck
          checked={selection.recordatorio}
          onChange={toggle("recordatorio")}
          disabled={disabled}
          title="Recordatorios"
          detail="NO RECIBIDO — aún no llega boleta"
          count={pendingCounts.recordatorio}
          total={forceResend ? counts?.recordatorio : counts?.recordatorio_pending}
        />
        <AudienceCheck
          checked={selection.boleta_incorrecta}
          onChange={toggle("boleta_incorrecta")}
          disabled={disabled}
          title="Boleta incorrecta"
          detail="NO RECIBIDO — llegó boleta descartada"
          count={pendingCounts.boleta_incorrecta}
          total={forceResend ? counts?.boleta_incorrecta : counts?.boleta_incorrecta_pending}
        />
      </div>
      {previewError ? (
        <p className="text-sm text-danger">No se pudo armar la vista previa: {previewError}</p>
      ) : (
        <div className="space-y-1.5">
          <p className="text-xs font-medium text-muted-foreground">
            Previsualización · {totalPending} correo{totalPending === 1 ? "" : "s"}
            {forceResend ? " (incluye ya enviados)" : ""}
          </p>
          <div className="max-h-56 overflow-auto rounded-md border border-border/80 bg-card">
            {rows.length === 0 ? (
              <p className="px-3 py-4 text-sm text-muted-foreground">
                Nadie en estos grupos{forceResend ? "" : " pendiente"}. Cambia la selección o marca «Forzar reenvío».
              </p>
            ) : (
              <ul className="divide-y divide-border/70">
                {rows.map((r) => (
                  <CandidateItem key={`${r.audience}-${r.row}-${r.email}`} candidate={r} />
                ))}
              </ul>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

function CandidateItem({ candidate: r }: { candidate: RecepcionPreviewCandidate }) {
  return (
    <li className="px-3 py-2 text-sm">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <span className="font-medium">{r.name || "Sin nombre"}</span>
        <span
          className={cn(
            "rounded px-1.5 py-0.5 text-2xs font-semibold",
            r.audience === "ok" && "bg-success/12 text-success",
            r.audience === "error" && "bg-danger/12 text-danger",
            r.reenvio_tipo === "recordatorio" && "bg-blue-500/12 text-blue-700",
            r.reenvio_tipo === "boleta_incorrecta" && "bg-warning/15 text-warning"
          )}
        >
          {candidateAudienceLabel(r)}
          {r.already_sent ? " · ya enviado" : ""}
        </span>
      </div>
      <p className="text-xs text-muted-foreground">
        {[r.email, r.emplid, r.monto || "", r.numero_boleta !== "N/A" ? `#${r.numero_boleta}` : ""].filter(Boolean).join(" · ")}
      </p>
      {r.problema ? <p className="mt-0.5 line-clamp-2 text-2xs text-muted-foreground">{r.problema}</p> : null}
    </li>
  );
}

function AudienceCheck({
  checked,
  onChange,
  disabled,
  title,
  detail,
  count,
  total,
}: {
  checked: boolean;
  onChange: (v: boolean) => void;
  disabled?: boolean;
  title: string;
  detail: string;
  count: number;
  total?: number;
}) {
  return (
    <label
      className={cn(
        "flex cursor-pointer flex-col gap-0.5 rounded-md border px-3 py-2 text-sm transition-colors",
        checked ? "border-primary/40 bg-primary/5" : "border-border bg-card",
        disabled && "cursor-not-allowed opacity-60"
      )}
    >
      <span className="flex items-center gap-2 font-medium">
        <input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} disabled={disabled} />
        {title}
        <span className="ml-auto tabular-nums text-xs text-muted-foreground">{count}</span>
      </span>
      <span className="pl-6 text-2xs text-muted-foreground">
        {detail}
        {typeof total === "number" ? ` · ${total} en Excel` : ""}
      </span>
    </label>
  );
}
