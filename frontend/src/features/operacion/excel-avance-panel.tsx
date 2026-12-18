import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { Expand, Loader2, RefreshCw } from "lucide-react";
import { useExcelAvance } from "@/shared/api/queries";
import { Button } from "@/shared/ui/button";
import { Input } from "@/shared/ui/input";
import { cn } from "@/shared/lib/utils";
import { AvanceTable } from "./avance/avance-table";
import { ProgressGrid } from "./avance/progress-grid";
import { RowDetailPanel } from "./avance/row-detail-panel";
import { countForFilter, FILTERS, formatUpdatedAgo, matchesFilter, matchesSearch, type FilterKey } from "./avance/row-logic";

type Props = {
  baseUrl: string;
  apiKey: string;
  year?: number;
  month?: string;
  /** Pantalla completa (sin sidebar de Operación). */
  layout?: "embedded" | "full";
};

export function ExcelAvancePanel({ baseUrl, apiKey, year, month, layout = "embedded" }: Props) {
  const q = useExcelAvance(baseUrl, apiKey, year, month);
  const [filter, setFilter] = useState<FilterKey>("todos");
  const [qtext, setQtext] = useState("");
  const [selectedRow, setSelectedRow] = useState<number | null>(null);

  const data = q.data;
  const filtered = useMemo(() => {
    const needle = qtext.trim().toLowerCase();
    return (data?.rows ?? []).filter((r) => matchesFilter(r, filter) && matchesSearch(r, needle));
  }, [data?.rows, filter, qtext]);

  const selected = useMemo(
    () => filtered.find((r) => r.row === selectedRow) ?? data?.rows.find((r) => r.row === selectedRow) ?? null,
    [filtered, data?.rows, selectedRow]
  );

  useEffect(() => {
    // Mantener selección si la fila existe en data aunque no pase el filtro actual
    if (selectedRow != null && !(data?.rows ?? []).some((r) => r.row === selectedRow)) {
      setSelectedRow(null);
    }
  }, [selectedRow, data?.rows]);

  if (!year || !month) {
    return <p className="text-sm text-muted-foreground">Elige un mes para ver el avance del período.</p>;
  }

  if (q.isLoading && !data) {
    return (
      <p className="flex items-center gap-2 text-sm text-muted-foreground">
        <Loader2 className="h-4 w-4 animate-spin" /> Cargando avance del período…
      </p>
    );
  }

  if (!data || ((data.total_rows ?? 0) === 0 && !data.solicitud_exists)) {
    return (
      <div className="space-y-2 text-sm">
        <p className="text-muted-foreground">Aún no hay solicitudes registradas en este período.</p>
        <p className="text-xs text-muted-foreground">{data?.month_dir}</p>
      </div>
    );
  }

  if (data.read_error) {
    return <p className="text-sm text-danger">No se pudo cargar el avance: {data.read_error}</p>;
  }

  const total = data.total_rows;
  const isFull = layout === "full";
  const updatedAgo = formatUpdatedAgo(q.dataUpdatedAt);

  return (
    <div className={cn(isFull ? "flex min-h-0 flex-1 flex-col gap-3 p-3 md:p-4" : "space-y-4")}>
      <div className="flex shrink-0 flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          {!isFull && <h2 className="text-base font-semibold tracking-tight">Avance del período</h2>}
          <p className={cn("text-xs text-muted-foreground", isFull && "md:text-[0.8125rem]")}>
            {month} {year}
            {updatedAgo ? ` · actualizado ${updatedAgo}` : ""}
            {" · "}
            {filtered.length}/{total} fila{total === 1 ? "" : "s"}
            {data.rows_truncated ? " (tabla limitada)" : ""}
            {" · "}
            XML {data.archivos_mes.xml} · PDF {data.archivos_mes.pdf}
          </p>
          <p className="text-2xs text-muted-foreground/90">
            Se actualiza al vuelo (cada ~10 s). El correo sigue al paso 1. Al bajar boletas, Avance cruza los XML de
            la carpeta con la solicitud. El paso 3 deja la marca oficial y el paso 4 completa la extracción.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {layout === "embedded" && (
            <Link
              to="/avance"
              className="inline-flex h-8 items-center justify-center gap-1.5 rounded-md border border-border bg-card px-3 text-xs font-medium tracking-tight text-foreground hover:bg-muted/80"
            >
              <Expand className="h-4 w-4" />
              Vista completa
            </Link>
          )}
          <Button type="button" variant="outline" size="sm" onClick={() => void q.refetch()} disabled={q.isFetching}>
            {q.isFetching ? <Loader2 className="mr-2 h-4 w-4 animate-spin" /> : <RefreshCw className="mr-2 h-4 w-4" />}
            Actualizar
          </Button>
        </div>
      </div>

      <ProgressGrid data={data} filter={filter} setFilter={setFilter} compact={isFull} />

      <div className="flex shrink-0 flex-wrap items-center gap-2">
        <div className="inline-flex flex-wrap gap-0.5 rounded-lg bg-muted/70 p-0.5">
          {FILTERS.map((f) => (
            <button
              key={f.id}
              type="button"
              onClick={() => setFilter(f.id)}
              className={cn(
                "rounded-md px-2.5 py-1 text-xs font-medium tracking-tight transition-colors",
                filter === f.id ? "bg-card text-foreground shadow-xs" : "text-muted-foreground hover:text-foreground"
              )}
            >
              {f.label}
              {f.id !== "todos" ? (
                <span className="ml-1 tabular-nums text-muted-foreground">{countForFilter(data.rows, f.id)}</span>
              ) : null}
            </button>
          ))}
        </div>
        <span className="text-xs text-muted-foreground">
          {countForFilter(data.rows, "normales")} normales · {countForFilter(data.rows, "provisionados")} provisionadas
        </span>
        <Input
          type="search"
          value={qtext}
          onChange={(e) => setQtext(e.target.value)}
          placeholder="Buscar nombre, RUT, email, boleta, glosa…"
          className="ml-auto min-w-[200px] max-w-md flex-1"
        />
      </div>

      <div
        className={cn(
          "grid min-h-0 gap-3",
          isFull ? "flex-1" : "",
          selected
            ? isFull
              ? "lg:grid-cols-[minmax(0,1fr)_minmax(340px,28%)]"
              : "lg:grid-cols-[minmax(0,1fr)_minmax(320px,420px)]"
            : "grid-cols-1"
        )}
      >
        <div
          className={cn(
            "min-h-0 overflow-auto rounded-lg border border-border/80",
            isFull ? "h-full min-h-[420px]" : "max-h-[min(52vh,560px)]"
          )}
        >
          <AvanceTable rows={filtered} selectedRow={selectedRow} onSelect={setSelectedRow} />
        </div>

        {selected && (
          <RowDetailPanel row={selected} monthDir={data.month_dir} onClose={() => setSelectedRow(null)} fillHeight={isFull} />
        )}
      </div>

      {!isFull && (
        <p className="text-xs text-muted-foreground">
          Clic en una fila para ver el detalle completo. Lee el Excel en disco (se refresca cada 15 s).
        </p>
      )}
    </div>
  );
}
