import { useEffect, useState } from "react";
import { downloadBlob, errorMessage } from "@/shared/api/client";
import { useDocenteBoletas, useDocenteEmails, useDocenteMetrics } from "@/shared/api/queries";
import type { DocenteProfileResponse, Period } from "@/shared/api/types";
import { toCurrency } from "@/shared/lib/display-format";
import { statusTone } from "@/shared/lib/status-tone";
import { Badge } from "@/shared/ui/badge";
import { Button } from "@/shared/ui/button";
import { EmptyState } from "@/shared/ui/empty-state";
import { Pagination } from "@/shared/ui/pagination";
import { Select } from "@/shared/ui/select";
import { Skeleton } from "@/shared/ui/skeleton";
import { TD, TH, Table, TableWrapper } from "@/shared/ui/table";
import { useToast } from "@/shared/ui/toast";
import { EmailsTable } from "./emails-table";
import { MiniMetric } from "./ui-bits";

const BOLETAS_PAGE_SIZE = 12;
const EMAILS_PAGE_SIZE = 12;

type Conn = { baseUrl: string; apiKey: string; docenteId: number };

function totalPages(total: number | undefined, size: number): number {
  return Math.max(1, Math.ceil((total || 0) / size));
}

export function ResumenTab({
  baseUrl,
  apiKey,
  docenteId,
  profile,
  selectedPeriod,
  onOpenPeriod,
  onShowCorreos,
}: Conn & {
  profile: DocenteProfileResponse;
  selectedPeriod?: Period;
  onOpenPeriod: (key: string) => void;
  onShowCorreos: () => void;
}) {
  const metrics = useDocenteMetrics(baseUrl, apiKey, {
    docenteId,
    year: selectedPeriod?.year,
    month: selectedPeriod?.month_name,
  });
  const summary = profile.email_summary;
  return (
    <div className="space-y-5">
      <div>
        <h3 className="mb-2 text-sm font-medium">Actividad de correo</h3>
        <div className="grid gap-2 sm:grid-cols-4">
          <MiniMetric label="Enviados" value={summary?.enviados ?? 0} />
          <MiniMetric label="Error" value={summary?.error ?? 0} />
          <MiniMetric label="Pendientes" value={summary?.pendientes ?? 0} />
          <MiniMetric label="Total" value={summary?.total ?? 0} />
        </div>
        <p className="mt-2 text-xs text-muted-foreground">
          Último envío: {summary?.ultimo_envio ? new Date(summary.ultimo_envio).toLocaleString("es-CL") : "Sin registro"}
        </p>
      </div>

      {metrics.data && (
        <div>
          <h3 className="mb-2 text-sm font-medium">
            Métricas · {selectedPeriod?.month_name} {selectedPeriod?.year}
          </h3>
          <div className="grid gap-2 sm:grid-cols-3">
            <MiniMetric label="Recibidas" value={metrics.data.metrics.recibidas} />
            <MiniMetric label="Con error" value={metrics.data.metrics.con_error} />
            <MiniMetric label="Sin XML" value={metrics.data.metrics.sin_xml} />
          </div>
        </div>
      )}

      <div>
        <h3 className="mb-2 text-sm font-medium">Por período</h3>
        {(profile.period_stats || []).length === 0 ? (
          <EmptyState title="Sin períodos" description="Este docente aún no tiene boletas asociadas." />
        ) : (
          <TableWrapper>
            <Table>
              <thead>
                <tr>
                  <TH>Período</TH>
                  <TH className="text-right">Boletas</TH>
                  <TH className="text-right">Monto</TH>
                </tr>
              </thead>
              <tbody>
                {profile.period_stats.map((p) => (
                  <tr
                    key={p.period_id}
                    className="cursor-pointer hover:bg-muted/50"
                    onClick={() => onOpenPeriod(`${p.year}-${p.month_name}`)}
                  >
                    <TD>
                      {p.month_name} {p.year}
                    </TD>
                    <TD className="text-right">{p.boletas}</TD>
                    <TD className="text-right">{toCurrency(p.monto_total)}</TD>
                  </tr>
                ))}
              </tbody>
            </Table>
          </TableWrapper>
        )}
        <p className="mt-1 text-xs text-muted-foreground">Clic en un período para ver sus boletas.</p>
      </div>

      <div>
        <div className="mb-2 flex items-center justify-between gap-2">
          <h3 className="text-sm font-medium">Últimos correos</h3>
          <Button variant="ghost" className="h-8 px-2 text-xs" onClick={onShowCorreos}>
            Ver todos
          </Button>
        </div>
        <EmailsTable rows={profile.recent_emails ?? []} empty="Sin correos registrados." />
      </div>
    </div>
  );
}

export function BoletasTab({
  baseUrl,
  apiKey,
  docenteId,
  periods,
  periodKey,
  setPeriodKey,
  selectedPeriod,
}: Conn & {
  periods: Period[];
  periodKey: string;
  setPeriodKey: (key: string) => void;
  selectedPeriod?: Period;
}) {
  const { push } = useToast();
  const [estado, setEstado] = useState("");
  const [page, setPage] = useState(1);
  useEffect(() => setPage(1), [periodKey]);
  const boletas = useDocenteBoletas(baseUrl, apiKey, {
    docenteId,
    year: selectedPeriod?.year,
    month: selectedPeriod?.month_name,
    estado,
    page,
    pageSize: BOLETAS_PAGE_SIZE,
  });

  async function openBoletaFile(row: { id: number; year?: number | null; month_name?: string | null }, fileType: "xml" | "pdf") {
    if (!row.year || !row.month_name) {
      push("No se pudo determinar el período de la boleta.", "error");
      return;
    }
    const path = `/period/${row.year}/${row.month_name}/boletas/${row.id}/files/${fileType}`;
    try {
      await downloadBlob(baseUrl, apiKey, path, { mode: "open" });
    } catch (e) {
      push(`No se pudo abrir ${fileType.toUpperCase()}: ${errorMessage(e)}`, "error");
    }
  }

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-end gap-2">
        <label className="grid gap-1 text-xs text-muted-foreground">
          Período
          <Select value={periodKey} onChange={(e) => setPeriodKey(e.target.value)}>
            {periods.map((p) => (
              <option key={p.id} value={`${p.year}-${p.month_name}`}>
                {p.month_name} {p.year}
              </option>
            ))}
          </Select>
        </label>
        <label className="grid gap-1 text-xs text-muted-foreground">
          Estado
          <Select
            value={estado}
            onChange={(e) => {
              setEstado(e.target.value);
              setPage(1);
            }}
          >
            <option value="">Todos</option>
            <option value="RECIBIDO">RECIBIDO</option>
            <option value="RECIBIDO CON ERROR">RECIBIDO CON ERROR</option>
            <option value="NO RECIBIDO">NO RECIBIDO</option>
          </Select>
        </label>
        <p className="pb-2 text-sm text-muted-foreground">
          <strong className="text-foreground">{boletas.data?.pagination.total ?? 0}</strong> boletas
        </p>
      </div>

      <TableWrapper>
        <Table>
          <thead>
            <tr>
              <TH>ID</TH>
              <TH>Período</TH>
              <TH>Estado</TH>
              <TH className="text-right">Monto</TH>
              <TH>Archivos</TH>
            </tr>
          </thead>
          <tbody>
            {boletas.isLoading &&
              Array.from({ length: 5 }).map((_, i) => (
                <tr key={i}>
                  <TD colSpan={5}>
                    <Skeleton className="h-5 w-full" />
                  </TD>
                </tr>
              ))}
            {!boletas.isLoading &&
              (boletas.data?.data || []).map((row) => (
                <tr key={row.id}>
                  <TD className="tabular-nums">{row.id}</TD>
                  <TD>{row.month_name && row.year ? `${row.month_name} ${row.year}` : "—"}</TD>
                  <TD>
                    <Badge tone={statusTone(row.estado_recepcion)}>{row.estado_recepcion || "—"}</Badge>
                  </TD>
                  <TD className="text-right tabular-nums">{toCurrency(row.monto_bruto)}</TD>
                  <TD>
                    {row.has_xml_file ? (
                      <div className="flex gap-1">
                        <Button variant="ghost" className="h-8 px-2 text-xs" onClick={() => void openBoletaFile(row, "xml")}>
                          XML
                        </Button>
                        <Button variant="ghost" className="h-8 px-2 text-xs" onClick={() => void openBoletaFile(row, "pdf")}>
                          PDF
                        </Button>
                      </div>
                    ) : (
                      <span className="text-xs text-muted-foreground">Sin XML/PDF recibido</span>
                    )}
                  </TD>
                </tr>
              ))}
            {!boletas.isLoading && (boletas.data?.data.length || 0) === 0 && (
              <tr>
                <TD colSpan={5}>
                  <EmptyState title="Sin boletas" description="Cambia período o estado para ver más resultados." />
                </TD>
              </tr>
            )}
          </tbody>
        </Table>
      </TableWrapper>
      <Pagination
        page={page}
        totalPages={totalPages(boletas.data?.pagination.total, BOLETAS_PAGE_SIZE)}
        onPrev={() => setPage((p) => p - 1)}
        onNext={() => setPage((p) => p + 1)}
      />
    </div>
  );
}

export function CorreosTab({ baseUrl, apiKey, docenteId }: Conn) {
  const [tipo, setTipo] = useState("");
  const [estado, setEstado] = useState("");
  const [page, setPage] = useState(1);
  const emails = useDocenteEmails(baseUrl, apiKey, {
    docenteId,
    tipo: tipo || undefined,
    estado: estado || undefined,
    page,
    pageSize: EMAILS_PAGE_SIZE,
  });
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-end gap-2">
        <label className="grid gap-1 text-xs text-muted-foreground">
          Tipo
          <Select
            value={tipo}
            onChange={(e) => {
              setTipo(e.target.value);
              setPage(1);
            }}
          >
            <option value="">Todos</option>
            <option value="SOLICITUD">SOLICITUD</option>
            <option value="RECORDATORIO">RECORDATORIO</option>
            <option value="RECEPCION">RECEPCION</option>
            <option value="PAGO">PAGO</option>
          </Select>
        </label>
        <label className="grid gap-1 text-xs text-muted-foreground">
          Estado
          <Select
            value={estado}
            onChange={(e) => {
              setEstado(e.target.value);
              setPage(1);
            }}
          >
            <option value="">Todos</option>
            <option value="ENVIADO">ENVIADO</option>
            <option value="ERROR">ERROR</option>
            <option value="PENDIENTE">PENDIENTE</option>
          </Select>
        </label>
        <p className="pb-2 text-sm text-muted-foreground">
          <strong className="text-foreground">{emails.data?.pagination.total ?? 0}</strong> correos
        </p>
      </div>
      {emails.isLoading ? (
        <Skeleton className="h-40 w-full" />
      ) : (
        <EmailsTable rows={emails.data?.data || []} empty="Sin correos para estos filtros." />
      )}
      <Pagination
        page={page}
        totalPages={totalPages(emails.data?.pagination.total, EMAILS_PAGE_SIZE)}
        onPrev={() => setPage((p) => p - 1)}
        onNext={() => setPage((p) => p + 1)}
      />
    </div>
  );
}
