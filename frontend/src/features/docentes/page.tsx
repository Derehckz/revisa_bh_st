import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useAppConfig } from "@/app/app-config";
import { useDocenteProfile, useDocentes, usePeriods } from "@/shared/api/queries";
import { useDebouncedValue } from "@/shared/hooks/use-debounced-value";
import { useSelectedPeriod } from "@/shared/hooks/use-selected-period";
import { Button } from "@/shared/ui/button";
import { PageHeader } from "@/shared/ui/page-header";
import { Select } from "@/shared/ui/select";
import { DirectoresPanel } from "./directores-panel";
import { DocenteDetail, type DetailTab } from "./docente-detail";
import { DocenteList, type ListMode } from "./docente-list";
import { ModeChip } from "./ui-bits";
import { useDocenteEditor } from "./use-docente-editor";

export function DocentesPage() {
  const { baseUrl, apiKey } = useAppConfig();
  const [searchParams] = useSearchParams();

  const [q, setQ] = useState(() => searchParams.get("q") || "");
  const [page, setPage] = useState(1);
  const [listMode, setListMode] = useState<ListMode>("todos");
  const [selectedDocenteId, setSelectedDocenteId] = useState<number | undefined>(() => {
    const id = Number(searchParams.get("id") || "");
    return Number.isFinite(id) && id > 0 ? id : undefined;
  });
  const [gotoEmplid, setGotoEmplid] = useState("");
  const [detailTab, setDetailTab] = useState<DetailTab>("resumen");

  const debouncedQ = useDebouncedValue(q, 300);
  const periods = usePeriods(baseUrl, apiKey);
  const { selectedKey: periodKey, setSelectedKey: setPeriodKey, selectedPeriod } = useSelectedPeriod(periods.data);
  const lookup = useDocentes(baseUrl, apiKey, { q: gotoEmplid, page: 1, pageSize: 1 });
  const profile = useDocenteProfile(baseUrl, apiKey, selectedDocenteId);
  const editor = useDocenteEditor({
    baseUrl,
    apiKey,
    selectedDocenteId,
    setSelectedDocenteId,
    docente: profile.data?.docente,
  });

  // Deep-link desde Informes de pagos: ?id=&year=&month= o ?q=
  useEffect(() => {
    const idRaw = searchParams.get("id");
    const id = Number(idRaw || "");
    if (Number.isFinite(id) && id > 0) {
      setSelectedDocenteId(id);
      setListMode("todos");
      setDetailTab("resumen");
    }
    const qParam = searchParams.get("q");
    if (qParam && !idRaw) {
      setQ(qParam);
      setGotoEmplid(qParam);
      setPage(1);
    }
    const y = searchParams.get("year");
    const m = searchParams.get("month");
    if (y && m) {
      setPeriodKey(`${y}-${m}`);
    }
  }, [searchParams]);

  useEffect(() => {
    if (!gotoEmplid) return;
    const hit = lookup.data?.data?.[0];
    if (!hit) return;
    setSelectedDocenteId(hit.id);
    setGotoEmplid("");
    setDetailTab("resumen");
  }, [lookup.data, gotoEmplid]);

  useEffect(() => {
    setDetailTab("resumen");
  }, [selectedDocenteId]);

  return (
    <div className="flex h-[calc(100vh-4.5rem)] min-h-[520px] flex-col gap-4">
      <PageHeader
        title="Docentes"
        description={
          listMode === "directores"
            ? "Catálogo de directores de programa: nombre, correo y sedes asignadas."
            : "Busca un docente, abre su perfil y edita datos personales."
        }
        actions={
          <div className="flex items-center gap-2">
            <Button size="sm" onClick={editor.startCreate}>
              Nuevo docente
            </Button>
            <Select
              value={periodKey}
              onChange={(e) => setPeriodKey(e.target.value)}
              className="min-w-[160px]"
              aria-label="Período de contexto"
            >
              {(periods.data || []).map((p) => (
                <option key={p.id} value={`${p.year}-${p.month_name}`}>
                  {p.month_name} {p.year}
                </option>
              ))}
            </Select>
          </div>
        }
      />

      <div className="flex w-fit gap-1 rounded-md bg-muted p-0.5">
        <ModeChip active={listMode === "todos"} onClick={() => setListMode("todos")}>
          Todos
        </ModeChip>
        <ModeChip active={listMode === "provisionados"} onClick={() => setListMode("provisionados")}>
          Provisionados
        </ModeChip>
        <ModeChip active={listMode === "directores"} onClick={() => setListMode("directores")}>
          Directores
        </ModeChip>
      </div>

      {listMode === "directores" ? (
        <div className="min-h-0 flex-1 overflow-y-auto rounded-lg border border-border bg-card">
          <DirectoresPanel baseUrl={baseUrl} apiKey={apiKey} />
        </div>
      ) : (
        <div className="grid min-h-0 flex-1 gap-3 lg:grid-cols-[minmax(280px,340px)_1fr]">
          <DocenteList
            baseUrl={baseUrl}
            apiKey={apiKey}
            listMode={listMode}
            setListMode={setListMode}
            q={q}
            debouncedQ={debouncedQ}
            setQ={setQ}
            page={page}
            setPage={setPage}
            selectedPeriod={selectedPeriod}
            selectedDocenteId={selectedDocenteId}
            onSelect={(item, editing) => {
              setSelectedDocenteId(item.id);
              editor.setIsEditing(editing);
            }}
            onSelectProvisionado={setGotoEmplid}
          />
          <DocenteDetail
            baseUrl={baseUrl}
            apiKey={apiKey}
            selectedDocenteId={selectedDocenteId}
            profile={profile}
            editor={editor}
            detailTab={detailTab}
            setDetailTab={setDetailTab}
            periods={periods.data || []}
            periodKey={periodKey}
            setPeriodKey={setPeriodKey}
            selectedPeriod={selectedPeriod}
          />
        </div>
      )}
    </div>
  );
}
