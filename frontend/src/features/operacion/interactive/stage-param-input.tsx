import type { StageParamField, Step0OptionsResponse } from "@/shared/api/types";
import { Select } from "@/shared/ui/select";

type Props = {
  field: StageParamField;
  params: Record<string, unknown>;
  setField: (name: string, value: unknown) => void;
  options?: Step0OptionsResponse;
  sheetOptions: { value: string; label: string }[];
  disabled: boolean;
  maestroFile?: string;
  setMaestroFile?: (v: string) => void;
  bdFile?: string;
  setBdFile?: (v: string) => void;
};

function Help({ text }: { text?: string }) {
  return text ? <span className="block text-xs text-muted-foreground font-normal">{text}</span> : null;
}

function FileSelect({ label, value, files, onChange, disabled }: { label: string; value: string; files: string[]; onChange: (v: string) => void; disabled: boolean }) {
  return (
    <label className="block text-sm space-y-1">
      <span>{label}</span>
      <Select value={value} onChange={(e) => onChange(e.target.value)} disabled={disabled}>
        <option value="">—</option>
        {files.map((f) => (
          <option key={f} value={f}>
            {f}
          </option>
        ))}
      </Select>
    </label>
  );
}

/** Un campo del formulario de parámetros de una etapa, según el `params_schema` del backend. */
export function StageParamInput({ field, params, setField, options, sheetOptions, disabled, ...files }: Props) {
  if (field.type === "select_maestro" && files.setMaestroFile) {
    const list = options?.maestro_files ?? options?.choices?.maestro_files ?? [];
    return <FileSelect label={field.label} value={files.maestroFile ?? ""} files={list} onChange={files.setMaestroFile} disabled={disabled} />;
  }
  if (field.type === "select_bd" && files.setBdFile) {
    const list = options?.bd_candidates ?? options?.choices?.bd_candidates ?? [];
    return <FileSelect label={field.label} value={files.bdFile ?? ""} files={list} onChange={files.setBdFile} disabled={disabled} />;
  }
  if (field.type === "select_sheet") {
    const val = String(params.sheet ?? options?.choices?.solicitud_sheet_auto ?? "");
    return (
      <label className="block text-sm space-y-1">
        <span>{field.label}</span>
        <Select value={val} onChange={(e) => setField("sheet", e.target.value)} disabled={disabled}>
          {sheetOptions.map((o) => (
            <option key={o.value} value={o.value}>
              {o.label}
            </option>
          ))}
        </Select>
      </label>
    );
  }
  if (field.type === "select_path" || field.type === "select") {
    const opts = field.options ?? [];
    return (
      <label className="block text-sm space-y-1">
        <span>{field.label}</span>
        <Select
          value={String(params[field.name] ?? field.default ?? "")}
          onChange={(e) => setField(field.name, e.target.value)}
          disabled={disabled}
        >
          {opts.length === 0 ? <option value="">—</option> : null}
          {opts.map((o) => (
            <option key={o.value} value={o.value}>
              {o.label}
            </option>
          ))}
        </Select>
        <Help text={field.help} />
      </label>
    );
  }
  if (field.type === "boolean") {
    return (
      <label className="flex items-center gap-2 text-sm">
        <input
          type="checkbox"
          checked={Boolean(params[field.name])}
          onChange={(e) => setField(field.name, e.target.checked)}
          disabled={disabled}
        />
        <span>
          {field.label}
          <Help text={field.help} />
        </span>
      </label>
    );
  }
  return (
    <label className="block text-sm space-y-1">
      <span>{field.label}</span>
      <input
        type="text"
        className="w-full rounded border border-input bg-background px-2 py-1 text-sm"
        value={String(params[field.name] ?? "")}
        onChange={(e) => setField(field.name, e.target.value)}
        disabled={disabled}
        placeholder={field.help}
      />
    </label>
  );
}
