import { Input } from "@/shared/ui/input";
import { emailDpForSede } from "./directores-panel";

export type DocenteFormState = {
  rut: string;
  rut_sin_dv: string;
  nombre_completo: string;
  sede: string;
  email_personal: string;
  email_dp: string;
  telefono: string;
  direccion: string;
  activo: string;
};

export const EMPTY_DOCENTE_FORM: DocenteFormState = {
  rut: "",
  rut_sin_dv: "",
  nombre_completo: "",
  sede: "",
  email_personal: "",
  email_dp: "",
  telefono: "",
  direccion: "",
  activo: "true",
};

export function DocenteForm({
  form,
  onChange,
  sedeEmails = [],
}: {
  form: DocenteFormState;
  onChange: (next: DocenteFormState) => void;
  sedeEmails?: Array<{ email: string; sedes: string[] }>;
}) {
  const knownSedes = Array.from(new Set(sedeEmails.flatMap((d) => d.sedes))).sort();
  return (
    <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
      <Input placeholder="RUT" value={form.rut} onChange={(e) => onChange({ ...form, rut: e.target.value })} />
      <Input
        placeholder="RUT sin DV"
        value={form.rut_sin_dv}
        onChange={(e) => onChange({ ...form, rut_sin_dv: e.target.value })}
      />
      <Input
        placeholder="Nombre completo"
        value={form.nombre_completo}
        onChange={(e) => onChange({ ...form, nombre_completo: e.target.value })}
      />
      <div className="grid gap-1">
        <Input
          placeholder="Sede"
          list="bh-sedes-dp"
          value={form.sede}
          onChange={(e) => {
            const sede = e.target.value;
            const dp = emailDpForSede(sedeEmails, sede);
            onChange({ ...form, sede, email_dp: dp || form.email_dp });
          }}
        />
        <datalist id="bh-sedes-dp">
          {knownSedes.map((s) => (
            <option key={s} value={s} />
          ))}
        </datalist>
      </div>
      <Input
        placeholder="Email personal"
        value={form.email_personal}
        onChange={(e) => onChange({ ...form, email_personal: e.target.value })}
      />
      <Input
        placeholder="Email DP (según sede)"
        value={form.email_dp}
        readOnly={Boolean(emailDpForSede(sedeEmails, form.sede))}
        onChange={(e) => onChange({ ...form, email_dp: e.target.value })}
      />
      <Input
        placeholder="Teléfono"
        value={form.telefono}
        onChange={(e) => onChange({ ...form, telefono: e.target.value })}
      />
      <Input
        placeholder="Dirección"
        value={form.direccion}
        onChange={(e) => onChange({ ...form, direccion: e.target.value })}
      />
    </div>
  );
}
