import { Mail, Receipt, UserRound } from "lucide-react";
import { useDirectores, useDocenteProfile } from "@/shared/api/queries";
import type { Period } from "@/shared/api/types";
import { toCurrency } from "@/shared/lib/display-format";
import { Badge } from "@/shared/ui/badge";
import { Button } from "@/shared/ui/button";
import { EmptyState } from "@/shared/ui/empty-state";
import { ErrorState } from "@/shared/ui/error-state";
import { Skeleton } from "@/shared/ui/skeleton";
import { BoletasTab, CorreosTab, ResumenTab } from "./detail-tabs";
import { DocenteForm } from "./docente-form";
import type { DocenteEditor } from "./use-docente-editor";
import { StatPill, TabChip } from "./ui-bits";

export type DetailTab = "resumen" | "boletas" | "correos";

type Props = {
  baseUrl: string;
  apiKey: string;
  selectedDocenteId?: number;
  profile: ReturnType<typeof useDocenteProfile>;
  editor: DocenteEditor;
  detailTab: DetailTab;
  setDetailTab: (tab: DetailTab) => void;
  periods: Period[];
  periodKey: string;
  setPeriodKey: (key: string) => void;
  selectedPeriod?: Period;
};

export function DocenteDetail(props: Props) {
  const { baseUrl, apiKey, selectedDocenteId, profile, editor, detailTab, setDetailTab } = props;
  const directores = useDirectores(baseUrl, apiKey);
  const sedeEmails = directores.data?.data || [];
  const { form, setForm, isEditing, setIsEditing } = editor;

  return (
    <section className="flex min-h-0 flex-col overflow-hidden rounded-lg border border-border bg-card">
      {!selectedDocenteId && !isEditing && (
        <div className="flex flex-1 items-center justify-center p-8">
          <EmptyState
            title="Selecciona un docente"
            description="Usa la lista de la izquierda o el modo Provisionados para abrir un perfil."
          />
        </div>
      )}

      {!selectedDocenteId && isEditing && (
        <div className="p-4">
          <h2 className="mb-3 text-lg font-semibold tracking-tight">Nuevo docente</h2>
          <DocenteForm form={form} onChange={setForm} sedeEmails={sedeEmails} />
          <div className="mt-3 flex gap-2">
            <Button onClick={() => void editor.save()} disabled={editor.creating}>
              Agregar docente
            </Button>
            <Button variant="outline" onClick={() => setIsEditing(false)}>
              Cancelar
            </Button>
          </div>
        </div>
      )}

      {selectedDocenteId && profile.isLoading && (
        <div className="space-y-3 p-4">
          <Skeleton className="h-20 w-full" />
          <Skeleton className="h-10 w-64" />
          <Skeleton className="h-64 w-full" />
        </div>
      )}

      {selectedDocenteId && profile.isError && (
        <div className="p-4">
          <ErrorState title="No pudimos cargar el perfil" description="Intenta de nuevo." onRetry={() => profile.refetch()} />
        </div>
      )}

      {selectedDocenteId && profile.data && (
        <>
          <div className="shrink-0 border-b border-border p-4">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="min-w-0 space-y-1">
                <div className="flex items-center gap-2">
                  <UserRound className="h-5 w-5 shrink-0 text-muted-foreground" />
                  <h2 className="truncate text-lg font-semibold">{profile.data.docente.nombre_completo}</h2>
                </div>
                <p className="text-sm text-muted-foreground">
                  {profile.data.docente.rut}
                  {profile.data.docente.sede ? ` · ${profile.data.docente.sede}` : ""}
                </p>
                <p className="truncate text-xs text-muted-foreground">
                  {profile.data.docente.email_personal || "Sin email personal"}
                  {profile.data.docente.email_dp ? ` · DP: ${profile.data.docente.email_dp}` : ""}
                </p>
              </div>
              <div className="flex flex-wrap gap-2">
                <Badge tone={form.activo === "false" ? "warning" : "success"}>
                  {form.activo === "false" ? "Inactivo" : "Activo"}
                </Badge>
                <Button variant="outline" size="sm" onClick={() => setIsEditing(!isEditing)}>
                  {isEditing ? "Ocultar edición" : "Editar perfil"}
                </Button>
                <Button variant="outline" size="sm" onClick={() => void editor.disable()} disabled={editor.disabling}>
                  Deshabilitar
                </Button>
                <Button variant="danger" size="sm" onClick={() => void editor.remove()} disabled={editor.deleting}>
                  Eliminar
                </Button>
                <StatPill label="Boletas" value={String(profile.data.docente.boletas_count)} />
                <StatPill label="Monto" value={toCurrency(profile.data.docente.monto_total)} />
                <StatPill label="Correos OK" value={String(profile.data.email_summary?.enviados ?? 0)} />
                {(profile.data.email_summary?.error ?? 0) > 0 && (
                  <StatPill label="Errores mail" value={String(profile.data.email_summary.error)} danger />
                )}
              </div>
            </div>

            <div className="mt-4 flex gap-1 border-b border-transparent">
              <TabChip active={detailTab === "resumen"} onClick={() => setDetailTab("resumen")} icon={<UserRound className="h-3.5 w-3.5" />}>
                Resumen
              </TabChip>
              <TabChip active={detailTab === "boletas"} onClick={() => setDetailTab("boletas")} icon={<Receipt className="h-3.5 w-3.5" />}>
                Boletas
              </TabChip>
              <TabChip active={detailTab === "correos"} onClick={() => setDetailTab("correos")} icon={<Mail className="h-3.5 w-3.5" />}>
                Correos
              </TabChip>
            </div>
          </div>

          <div className="min-h-0 flex-1 overflow-y-auto p-4">
            {isEditing && (
              <div className="mb-4 rounded-lg border border-border bg-muted/30 p-3">
                <p className="mb-2 text-sm font-medium">Editar datos del docente</p>
                <DocenteForm form={form} onChange={setForm} sedeEmails={sedeEmails} />
                <div className="mt-3 flex gap-2">
                  <Button onClick={() => void editor.save()} disabled={editor.updating}>
                    Guardar cambios
                  </Button>
                  <Button
                    variant="outline"
                    onClick={() => setForm({ ...form, activo: form.activo === "false" ? "true" : "false" })}
                  >
                    Marcar {form.activo === "false" ? "activo" : "inactivo"}
                  </Button>
                </div>
              </div>
            )}

            {detailTab === "resumen" && (
              <ResumenTab
                baseUrl={baseUrl}
                apiKey={apiKey}
                docenteId={selectedDocenteId}
                profile={profile.data}
                selectedPeriod={props.selectedPeriod}
                onOpenPeriod={(key) => {
                  props.setPeriodKey(key);
                  setDetailTab("boletas");
                }}
                onShowCorreos={() => setDetailTab("correos")}
              />
            )}
            {detailTab === "boletas" && (
              <BoletasTab
                baseUrl={baseUrl}
                apiKey={apiKey}
                docenteId={selectedDocenteId}
                periods={props.periods}
                periodKey={props.periodKey}
                setPeriodKey={props.setPeriodKey}
                selectedPeriod={props.selectedPeriod}
              />
            )}
            {detailTab === "correos" && <CorreosTab baseUrl={baseUrl} apiKey={apiKey} docenteId={selectedDocenteId} />}
          </div>
        </>
      )}
    </section>
  );
}
