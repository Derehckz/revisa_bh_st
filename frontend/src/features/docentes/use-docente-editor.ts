import { useEffect, useState } from "react";
import { useCreateDocente, useDeleteDocente, useDisableDocente, useUpdateDocente } from "@/shared/api/queries";
import type { DocenteProfileResponse } from "@/shared/api/types";
import { useToast } from "@/shared/ui/toast";
import { EMPTY_DOCENTE_FORM, type DocenteFormState } from "./docente-form";

type Params = {
  baseUrl: string;
  apiKey: string;
  selectedDocenteId?: number;
  setSelectedDocenteId: (id: number | undefined) => void;
  docente?: DocenteProfileResponse["docente"];
};

/** Formulario de alta/edición de docente y acciones de deshabilitar/eliminar. */
export function useDocenteEditor({ baseUrl, apiKey, selectedDocenteId, setSelectedDocenteId, docente }: Params) {
  const { push } = useToast();
  const [isEditing, setIsEditing] = useState(false);
  const [form, setForm] = useState<DocenteFormState>(EMPTY_DOCENTE_FORM);
  const createDocente = useCreateDocente(baseUrl, apiKey);
  const updateDocente = useUpdateDocente(baseUrl, apiKey);
  const disableDocente = useDisableDocente(baseUrl, apiKey);
  const deleteDocente = useDeleteDocente(baseUrl, apiKey);

  useEffect(() => {
    if (!docente) return;
    setForm((prev) => ({
      ...prev,
      rut: docente.rut || "",
      nombre_completo: docente.nombre_completo || "",
      sede: docente.sede || "",
      email_personal: docente.email_personal || "",
      email_dp: docente.email_dp || "",
      activo: (docente.activo || "true").toLowerCase().includes("false") ? "false" : "true",
    }));
  }, [docente]);

  function startCreate() {
    setSelectedDocenteId(undefined);
    setIsEditing(true);
    setForm(EMPTY_DOCENTE_FORM);
  }

  async function save() {
    if (!form.rut.trim() || !form.nombre_completo.trim()) {
      push("RUT y nombre completo son obligatorios", "error");
      return;
    }
    if (!form.email_personal.trim() || !form.sede.trim()) {
      push("Correo personal y sede son obligatorios. El correo del DP se asigna según la sede.", "error");
      return;
    }
    const payload = {
      rut: form.rut.trim(),
      rut_sin_dv: form.rut_sin_dv.trim() || null,
      nombre_completo: form.nombre_completo.trim(),
      sede: form.sede.trim() || null,
      email_personal: form.email_personal.trim() || null,
      email_dp: form.email_dp.trim() || null,
      telefono: form.telefono.trim() || null,
      direccion: form.direccion.trim() || null,
      activo: form.activo,
    };
    try {
      const res = selectedDocenteId
        ? await updateDocente.mutateAsync({ docenteId: selectedDocenteId, payload })
        : await createDocente.mutateAsync(payload);
      const extra = res.solicitud_actualizada?.length
        ? ` Solicitud del mes actualizada (${res.solicitud_actualizada.join(", ")}).`
        : "";
      push(`Docente ${selectedDocenteId ? "actualizado" : "creado"}: ${res.docente.nombre_completo}.${extra}`, "success");
      if (!selectedDocenteId) setSelectedDocenteId(res.docente.id);
    } catch (err) {
      push(err instanceof Error ? err.message : "No se pudo guardar docente", "error");
    }
  }

  async function disable() {
    if (!selectedDocenteId) return;
    try {
      const res = await disableDocente.mutateAsync(selectedDocenteId);
      push(`Docente deshabilitado: ${res.docente.nombre_completo}`, "success");
    } catch (err) {
      push(err instanceof Error ? err.message : "No se pudo deshabilitar docente", "error");
    }
  }

  async function remove() {
    if (!selectedDocenteId) return;
    if (!window.confirm("¿Eliminar docente seleccionado?")) return;
    try {
      const res = await deleteDocente.mutateAsync(selectedDocenteId);
      push(`Docente eliminado: ${res.docente.nombre_completo}`, "success");
      setSelectedDocenteId(undefined);
      setForm(EMPTY_DOCENTE_FORM);
    } catch (err) {
      push(err instanceof Error ? err.message : "No se pudo eliminar docente", "error");
    }
  }

  return {
    form,
    setForm,
    isEditing,
    setIsEditing,
    startCreate,
    save,
    disable,
    remove,
    saving: createDocente.isPending || updateDocente.isPending,
    creating: createDocente.isPending,
    updating: updateDocente.isPending,
    disabling: disableDocente.isPending,
    deleting: deleteDocente.isPending,
  };
}

export type DocenteEditor = ReturnType<typeof useDocenteEditor>;
