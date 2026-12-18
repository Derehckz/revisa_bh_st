import { useMemo } from "react";
import { Search } from "lucide-react";
import { useBoletas, useDocentes } from "@/shared/api/queries";
import type { DocenteItem, Period } from "@/shared/api/types";
import { toCurrency } from "@/shared/lib/display-format";
import { cn } from "@/shared/lib/utils";
import { Button } from "@/shared/ui/button";
import { EmptyState } from "@/shared/ui/empty-state";
import { ErrorState } from "@/shared/ui/error-state";
import { Input } from "@/shared/ui/input";
import { Pagination } from "@/shared/ui/pagination";
import { Skeleton } from "@/shared/ui/skeleton";
import { ModeChip } from "./ui-bits";

export const DOCENTES_PAGE_SIZE = 20;

export type ListMode = "todos" | "provisionados" | "directores";

type ProvisionadoGroup = { key: string; emplid: string; docente_nombre: string; boletas_count: number; monto_total: number };

type Props = {
  baseUrl: string;
  apiKey: string;
  listMode: ListMode;
  setListMode: (mode: ListMode) => void;
  q: string;
  debouncedQ: string;
  setQ: (q: string) => void;
  page: number;
  setPage: (updater: (p: number) => number) => void;
  selectedPeriod?: Period;
  selectedDocenteId?: number;
  onSelect: (item: DocenteItem, editing: boolean) => void;
  onSelectProvisionado: (emplid: string) => void;
};

export function DocenteList(props: Props) {
  const { baseUrl, apiKey, listMode, setListMode, q, debouncedQ, setQ, page, setPage, selectedPeriod } = props;
  const docentes = useDocentes(baseUrl, apiKey, {
    q: listMode === "todos" ? debouncedQ : "",
    page: listMode === "todos" ? page : 1,
    pageSize: listMode === "todos" ? DOCENTES_PAGE_SIZE : 1,
  });
  const provisionadosBoletas = useBoletas(baseUrl, apiKey, {
    year: selectedPeriod?.year,
    month: selectedPeriod?.month_name,
    q: "PROVISIONADO",
    estado: "",
    page: 1,
    pageSize: 200,
    enabled: listMode === "provisionados",
  });

  const provisionadosGroups = useMemo(() => {
    const grouped = new Map<string, ProvisionadoGroup>();
    for (const row of provisionadosBoletas.data?.data || []) {
      const docenteNombre = row.docente_nombre?.trim() || "Docente sin nombre";
      const emplid = row.emplid?.trim() || "-";
      const key = `${emplid}::${docenteNombre}`;
      const cur = grouped.get(key);
      if (!cur) {
        grouped.set(key, { key, emplid, docente_nombre: docenteNombre, boletas_count: 1, monto_total: row.monto_bruto ?? 0 });
      } else {
        cur.boletas_count += 1;
        cur.monto_total += row.monto_bruto ?? 0;
      }
    }
    return [...grouped.values()].sort((a, b) => b.boletas_count - a.boletas_count);
  }, [provisionadosBoletas.data?.data]);

  const filteredProvisionados = useMemo(() => {
    const term = debouncedQ.trim().toLowerCase();
    if (!term) return provisionadosGroups;
    return provisionadosGroups.filter(
      (g) => g.docente_nombre.toLowerCase().includes(term) || g.emplid.toLowerCase().includes(term)
    );
  }, [provisionadosGroups, debouncedQ]);

  const totalPages = Math.max(1, Math.ceil((docentes.data?.pagination.total || 0) / DOCENTES_PAGE_SIZE));
  const listCount = listMode === "todos" ? docentes.data?.pagination.total ?? 0 : filteredProvisionados.length;

  return (
    <aside className="flex min-h-0 flex-col overflow-hidden rounded-lg border border-border bg-card">
      <div className="space-y-3 border-b border-border p-3">
        {docentes.isError && (
          <ErrorState
            title="No pudimos cargar docentes"
            description="Revisa conexión o API key e intenta de nuevo."
            onRetry={() => docentes.refetch()}
          />
        )}
        <div className="relative">
          <Search className="pointer-events-none absolute left-2.5 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
          <Input
            value={q}
            onChange={(e) => {
              setQ(e.target.value);
              setPage(() => 1);
            }}
            placeholder={listMode === "todos" ? "Nombre, RUT o sede…" : "Filtrar provisionados…"}
            className="pl-8"
            aria-label="Buscar docentes"
          />
        </div>
        <div className="flex gap-1 rounded-md bg-muted p-0.5">
          <ModeChip active={listMode === "todos"} onClick={() => setListMode("todos")}>
            Todos
          </ModeChip>
          <ModeChip active={listMode === "provisionados"} onClick={() => setListMode("provisionados")}>
            Provisionados
            {listMode === "provisionados" && provisionadosGroups.length > 0 && (
              <span className="ml-1 tabular-nums opacity-80">({provisionadosGroups.length})</span>
            )}
          </ModeChip>
        </div>
        <p className="text-xs text-muted-foreground">
          <strong className="text-foreground">{listCount}</strong>{" "}
          {listMode === "todos"
            ? "docentes"
            : `con glosa PROVISIONADO en ${selectedPeriod?.month_name ?? ""} ${selectedPeriod?.year ?? ""}`}
        </p>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto">
        {listMode === "todos" ? (
          <TodosList
            loading={docentes.isLoading}
            items={docentes.data?.data || []}
            selectedDocenteId={props.selectedDocenteId}
            onSelect={props.onSelect}
          />
        ) : (
          <ProvisionadosList
            loading={provisionadosBoletas.isLoading}
            error={provisionadosBoletas.isError}
            onRetry={() => void provisionadosBoletas.refetch()}
            items={filteredProvisionados}
            monthName={selectedPeriod?.month_name}
            onSelect={props.onSelectProvisionado}
          />
        )}
      </div>

      {listMode === "todos" && (
        <div className="border-t border-border p-2">
          <Pagination
            page={page}
            totalPages={totalPages}
            onPrev={() => setPage((p) => p - 1)}
            onNext={() => setPage((p) => p + 1)}
          />
        </div>
      )}
    </aside>
  );
}

function TodosList({
  loading,
  items,
  selectedDocenteId,
  onSelect,
}: {
  loading: boolean;
  items: DocenteItem[];
  selectedDocenteId?: number;
  onSelect: (item: DocenteItem, editing: boolean) => void;
}) {
  if (loading) {
    return (
      <div className="space-y-2 p-3">
        {Array.from({ length: 8 }).map((_, i) => (
          <Skeleton key={i} className="h-14 w-full" />
        ))}
      </div>
    );
  }
  if (items.length === 0) {
    return (
      <div className="p-4">
        <EmptyState title="Sin resultados" description="Prueba otro nombre o RUT." />
      </div>
    );
  }
  return (
    <>
      {items.map((item) => (
        <button
          key={item.id}
          type="button"
          onClick={() => onSelect(item, false)}
          className={cn(
            "flex w-full flex-col gap-0.5 border-b border-border px-3 py-2.5 text-left transition-colors",
            selectedDocenteId === item.id
              ? "bg-primary/10 border-l-2 border-l-primary"
              : "hover:bg-muted/60 border-l-2 border-l-transparent"
          )}
        >
          <span className="truncate text-sm font-medium">{item.nombre_completo}</span>
          <span className="flex items-center justify-between gap-2 text-xs text-muted-foreground">
            <span className="truncate">
              {item.rut}
              {item.sede ? ` · ${item.sede}` : ""}
            </span>
            <span className="shrink-0 tabular-nums">{item.boletas_count} BH</span>
          </span>
          <span className="mt-1 flex gap-1">
            <Button
              type="button"
              variant="ghost"
              className="h-7 px-2 text-2xs"
              onClick={(e) => {
                e.stopPropagation();
                onSelect(item, false);
              }}
            >
              Ver perfil
            </Button>
            <Button
              type="button"
              variant="outline"
              className="h-7 px-2 text-2xs"
              onClick={(e) => {
                e.stopPropagation();
                onSelect(item, true);
              }}
            >
              Editar
            </Button>
          </span>
        </button>
      ))}
    </>
  );
}

function ProvisionadosList({
  loading,
  error,
  onRetry,
  items,
  monthName,
  onSelect,
}: {
  loading: boolean;
  error: boolean;
  onRetry: () => void;
  items: ProvisionadoGroup[];
  monthName?: string;
  onSelect: (emplid: string) => void;
}) {
  if (loading) {
    return (
      <div className="space-y-2 p-3">
        {Array.from({ length: 6 }).map((_, i) => (
          <Skeleton key={i} className="h-14 w-full" />
        ))}
      </div>
    );
  }
  return (
    <>
      {error && (
        <div className="p-3">
          <ErrorState title="No se cargaron provisionados" description="Revisa API key o conexión." onRetry={onRetry} />
        </div>
      )}
      {items.map((item) => (
        <button
          key={item.key}
          type="button"
          onClick={() => onSelect(item.emplid)}
          className="flex w-full flex-col gap-0.5 border-b border-border border-l-2 border-l-transparent px-3 py-2.5 text-left transition-colors hover:bg-muted/60"
        >
          <span className="truncate text-sm font-medium">{item.docente_nombre}</span>
          <span className="flex items-center justify-between gap-2 text-xs text-muted-foreground">
            <span className="truncate">{item.emplid}</span>
            <span className="shrink-0 tabular-nums">
              {item.boletas_count} · {toCurrency(item.monto_total)}
            </span>
          </span>
        </button>
      ))}
      {items.length === 0 && (
        <div className="p-4">
          <EmptyState title="Sin provisionados" description={`No hay glosas PROVISIONADO en ${monthName || "este mes"}.`} />
        </div>
      )}
    </>
  );
}
