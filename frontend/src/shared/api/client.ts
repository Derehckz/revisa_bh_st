import { extractApiErrorMessage } from "@/shared/lib/api-error";

export type ApiError = {
  status: number;
  code: string;
  message: string;
  details: Record<string, unknown>;
};

export function mapApiErrorMessage(error: ApiError | null): string {
  if (!error) return "";

  const validationHint = formatValidationDetails(error.details);
  if (error.status === 422) {
    // Preferir el detalle del backend (p. ej. "Maestro rechazado…") sobre el genérico.
    const msg = (error.message || "").trim();
    if (msg && !isGeneric422Message(msg)) {
      return validationHint ? `${msg}: ${validationHint}` : msg;
    }
    if (validationHint) return validationHint;
    return "Solicitud inválida: revisa filtros o parámetros.";
  }

  const statusMap: Record<number, string> = {
    401: "No autorizado: revisa tu API key.",
    429: `Demasiadas solicitudes: espera ${String(error.details?.retry_after_seconds || "unos segundos")}.`,
    503: "Backend no configurado: faltan variables de seguridad en API.",
  };
  if (statusMap[error.status]) return statusMap[error.status];
  if (error.message) return error.message;
  return `${error.code}: error ${error.status}`;
}

function isGeneric422Message(message: string): boolean {
  const n = message
    .toLowerCase()
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "");
  return (
    n === "parametros de entrada invalidos" ||
    n.startsWith("solicitud invalida: revisa filtros")
  );
}

function formatValidationDetails(details: Record<string, unknown> | undefined): string {
  if (!details) return "";
  const errors = details.errors;
  if (!Array.isArray(errors) || errors.length === 0) return "";
  const parts = errors
    .slice(0, 4)
    .map((item) => {
      if (typeof item === "string") return item;
      if (!item || typeof item !== "object") return "";
      const row = item as { msg?: string; loc?: unknown[]; message?: string };
      const loc = Array.isArray(row.loc)
        ? row.loc.filter((x) => x !== "body" && x !== "query" && x !== "path").join(".")
        : "";
      const msg = row.msg || row.message || "";
      return loc ? `${loc}: ${msg}` : String(msg);
    })
    .filter(Boolean);
  return parts.join("; ");
}

const OPERATOR_KEY = "bh_operator_name";

const requestId = () => `ui-${Date.now()}-${Math.random().toString(16).slice(2, 8)}`;

export function getOperatorName(): string {
  try {
    return (localStorage.getItem(OPERATOR_KEY) || "").trim();
  } catch {
    return "";
  }
}

export function setOperatorName(name: string): void {
  try {
    localStorage.setItem(OPERATOR_KEY, name.trim());
  } catch {
    /* ignore */
  }
}

function authHeaders(apiKey: string): Record<string, string> {
  const headers: Record<string, string> = {
    "x-api-key": apiKey,
    "x-request-id": requestId(),
  };
  const operator = getOperatorName();
  if (operator) headers["x-operator-name"] = operator;
  return headers;
}

function toApiError(response: Response, payload: unknown): ApiError {
  const errorPayload = payload as Partial<ApiError> | null;
  return {
    status: response.status,
    code: errorPayload?.code || `HTTP_${response.status}`,
    message: errorPayload?.message || extractApiErrorMessage(payload, response.status),
    details: (errorPayload?.details || {}) as Record<string, unknown>,
  };
}

async function readJson(response: Response): Promise<unknown> {
  try {
    return await response.json();
  } catch {
    return null;
  }
}

async function handleResponse<T>(response: Response): Promise<T> {
  const payload = await readJson(response);
  if (!response.ok) throw toApiError(response, payload);
  return payload as T;
}

function jsonInit(method: string, apiKey: string, body?: unknown): RequestInit {
  const headers = authHeaders(apiKey);
  const init: RequestInit = { method, headers };
  if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    init.body = JSON.stringify(body);
  }
  return init;
}

export async function apiGet<T>(baseUrl: string, apiKey: string, path: string): Promise<T> {
  return handleResponse<T>(await fetch(`${baseUrl}${path}`, { headers: authHeaders(apiKey) }));
}

export async function apiPost<T>(
  baseUrl: string,
  apiKey: string,
  path: string,
  body?: unknown
): Promise<T> {
  return handleResponse<T>(await fetch(`${baseUrl}${path}`, jsonInit("POST", apiKey, body)));
}

export async function apiRequest<T>(
  baseUrl: string,
  apiKey: string,
  path: string,
  method: "PUT" | "DELETE",
  body?: unknown
): Promise<T> {
  return handleResponse<T>(await fetch(`${baseUrl}${path}`, jsonInit(method, apiKey, body)));
}

/** POST multipart/form-data (no Content-Type manual — el browser pone el boundary). */
export async function apiUpload<T>(
  baseUrl: string,
  apiKey: string,
  path: string,
  form: FormData
): Promise<T> {
  return handleResponse<T>(
    await fetch(`${baseUrl}${path}`, { method: "POST", headers: authHeaders(apiKey), body: form })
  );
}

/** Mensaje legible para un error de la API, de red o cualquier otro. */
export function errorMessage(error: unknown, fallback = "Error inesperado"): string {
  if (error && typeof error === "object" && "status" in error && "code" in error) {
    return mapApiErrorMessage(error as ApiError) || fallback;
  }
  if (error instanceof Error && error.message) return error.message;
  return fallback;
}

function filenameFromDisposition(header: string | null): string | null {
  if (!header) return null;
  const utf8 = /filename\*=UTF-8''([^;]+)/i.exec(header);
  if (utf8) return decodeURIComponent(utf8[1].trim());
  const plain = /filename="?([^";]+)"?/i.exec(header);
  return plain ? plain[1].trim() : null;
}

// La pestaña nueva necesita tiempo para leer el blob antes de liberar la URL.
const OPEN_REVOKE_DELAY_MS = 60_000;

/**
 * Descarga un archivo protegido por API key.
 * `mode: "save"` lo guarda (nombre de `filename` o del Content-Disposition); `"open"` lo abre en otra pestaña.
 */
export async function downloadBlob(
  baseUrl: string,
  apiKey: string,
  path: string,
  { filename, mode = "save" }: { filename?: string; mode?: "save" | "open" } = {}
): Promise<void> {
  const response = await fetch(`${baseUrl}${path}`, { headers: authHeaders(apiKey) });
  if (!response.ok) throw toApiError(response, await readJson(response));
  const url = URL.createObjectURL(await response.blob());
  if (mode === "open") {
    window.open(url, "_blank", "noopener,noreferrer");
    window.setTimeout(() => URL.revokeObjectURL(url), OPEN_REVOKE_DELAY_MS);
    return;
  }
  const a = document.createElement("a");
  a.href = url;
  a.download = filename || filenameFromDisposition(response.headers.get("content-disposition")) || "descarga";
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}
